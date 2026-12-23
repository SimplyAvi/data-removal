"""Install a pinned release of stephenlthorn/auto-identity-remove beside the family layer.

None of its code is copied into this repository. The release archive is checked
against a pinned SHA-256 before anything is unpacked, and unpacks into a
staging folder that replaces the live copy only after the install worked.
"""

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import urllib.request
from datetime import date
from pathlib import Path

from . import paths
from .errors import HouseholdError

VERSION = '2.2.0'
ARCHIVE_URL = 'https://github.com/stephenlthorn/auto-identity-remove/releases/download/v2.2.0/auto-identity-remove.tar.gz'
# The digest published beside the release asset, checked again here before unpacking.
ARCHIVE_SHA256 = '3864762edb7bdf71c2583eb7f846717f92bc69d9f92581808086bbb2a29d8a61'
MAX_BYTES = 50 * 1024 * 1024
MIN_NODE = 20


def root():
    return paths.private_dir(paths.data_root() / 'people-search')


def app_dir():
    return root() / 'app'


def home_dir():
    """The folder every person's pass shares: the browser profile, and the state file from before each person had a
    folder of their own (ps_state.split)."""
    return paths.private_dir(root() / 'home')


def person_home_path(slug):
    """Where person_home is, without creating it, so reading someone's results adds nothing on disk."""
    return paths.data_root() / 'people-search' / 'people' / slug


def person_home(slug):
    """AIDR_HOME for one person's pass: their own state, logs and encrypted config."""
    paths.private_dir(root() / 'people')
    return paths.private_dir(person_home_path(slug))


def marker():
    # Does not create the people-search folder, so asking whether it is installed adds nothing there.
    return paths.data_root() / 'people-search' / 'installed.json'


def installed():
    try:
        info = json.loads(marker().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return info if isinstance(info, dict) and info.get('version') and (paths.data_root() / 'people-search' / 'app' / 'bin' / 'aidr.js').is_file() else None


def is_installed():
    return installed() is not None


def require():
    info = installed()
    if not info:
        raise HouseholdError('The people-search tool is not installed. Run: python3 family.py people-search install')
    return info


def download(url=ARCHIVE_URL):
    if not url.startswith('https://'):
        raise HouseholdError('Only https downloads are used.')
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(MAX_BYTES + 1)
    except OSError as problem:
        raise HouseholdError('Could not download the release: ' + str(problem)[:200]) from problem
    if len(data) > MAX_BYTES:
        raise HouseholdError('The release archive is larger than expected. Nothing was installed.')
    return data


def unpack(data, target, expected=ARCHIVE_SHA256):
    """Verify the digest, then write regular files only, each inside target."""
    if hashlib.sha256(data).hexdigest() != expected:
        raise HouseholdError('The release archive does not match the pinned checksum. Nothing was installed.')
    target = Path(target)
    target.mkdir(mode=0o700, parents=True)
    import io
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as archive:
        for member in archive.getmembers():
            parts = Path(member.name).parts[1:]
            if not parts:
                continue
            destination = target.joinpath(*parts)
            if '..' in parts or target.resolve() not in destination.resolve().parents:
                raise HouseholdError('The release archive names a file outside its folder. Nothing was installed.')
            if member.isdir():
                destination.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(archive.extractfile(member).read())
                destination.chmod(0o755 if member.mode & 0o100 else 0o644)
            else:
                raise HouseholdError('The release archive holds a link or special file. Nothing was installed.')
    for needed in ('LICENSE', 'package.json', 'bin/aidr.js'):
        if not (target / needed).is_file():
            raise HouseholdError('The release archive is missing ' + needed + '. Nothing was installed.')
    version = json.loads((target / 'package.json').read_text(encoding='utf-8')).get('version')
    if version != VERSION:
        raise HouseholdError('The archive is version ' + str(version) + ', not ' + VERSION + '. Nothing was installed.')


def node_path():
    found = shutil.which('node')
    if not found:
        raise HouseholdError('Node.js ' + str(MIN_NODE) + ' or newer is needed. Install it from nodejs.org, then run this again.')
    try:
        text = subprocess.run([found, '--version'], capture_output=True, text=True, check=True).stdout.strip()
        major = int(text.lstrip('v').split('.')[0])
    except (OSError, ValueError, subprocess.SubprocessError) as problem:
        raise HouseholdError('Could not read the Node.js version.') from problem
    if major < MIN_NODE:
        raise HouseholdError('Node.js ' + text + ' is too old. Version ' + str(MIN_NODE) + ' or newer is needed.')
    return found


def command_env(node):
    env = os.environ.copy()
    env['PATH'] = str(Path(node).parent) + os.pathsep + env.get('PATH', '')
    return env


def _step(argv, cwd, env, what):
    try:
        done = subprocess.run(argv, cwd=str(cwd), env=env, check=False)
    except OSError as problem:
        raise HouseholdError('Could not ' + what + ': ' + str(problem)[:200]) from problem
    if done.returncode != 0:
        raise HouseholdError('Could not ' + what + ' (exit ' + str(done.returncode) + '). The earlier install, if any, is unchanged.')


def install(*, fetch=download, browser=True, force=False):
    current = installed()
    if current and current['version'] == VERSION and not force:
        print('The people-search tool ' + VERSION + ' is already installed.')
        return current
    node = node_path()
    npm = shutil.which('npm', path=str(Path(node).parent) + os.pathsep + os.environ.get('PATH', ''))
    if not npm:
        raise HouseholdError('npm was not found beside Node.js.')
    base = root()
    staging = base / 'staging'
    if staging.exists():
        shutil.rmtree(staging)
    try:
        print('Downloading auto-identity-remove ' + VERSION + ' (MIT license).')
        unpack(fetch(), staging / 'app')
        env = command_env(node)
        print('Installing its packages.')
        _step([npm, 'ci', '--no-audit', '--no-fund'], staging / 'app', env, 'install its packages')
        if browser:
            print('Downloading the browser it drives.')
            _step([node, 'node_modules/playwright/cli.js', 'install', 'chromium'], staging / 'app', env, 'download the browser')
        live, old = app_dir(), base / 'app.previous'
        if old.exists():
            shutil.rmtree(old)
        if live.exists():
            live.rename(old)
        (staging / 'app').rename(live)
        if old.exists():
            shutil.rmtree(old)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    home_dir()
    info = {'version': VERSION, 'archive_sha256': ARCHIVE_SHA256, 'node': node, 'installed_on': date.today().isoformat(),
            'browser': bool(browser)}
    paths.private_file(marker(), json.dumps(info, indent=1) + '\n')
    return info
