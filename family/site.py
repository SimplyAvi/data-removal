"""The family website: install its own virtualenv, then run it under launchd on 127.0.0.1 only.

Django and its friends live in ~/FamilyDataRemoval/site-venv, never in the interpreter that runs the
rest of the family layer, so the letters tool and family.py stay free of third-party packages.
Nothing here publishes the site to the internet.
"""

import hashlib
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import ROOT, job_logs, paths, schedule
from .errors import HouseholdError

LABEL = 'com.familydataremoval.site'
HOST = '127.0.0.1'
DEFAULT_PORT = 8765
# Django 5.2 needs Python 3.10; the rest of the family layer keeps working on older versions.
MINIMUM_PYTHON = (3, 10)
REQUIREMENTS = ROOT / 'family_site' / 'requirements.txt'


def port():
    chosen = os.environ.get('FAMILY_SITE_PORT', '')
    if not chosen:
        return DEFAULT_PORT
    if not chosen.isdigit() or not 1024 <= int(chosen) <= 65535:
        raise HouseholdError('Give FAMILY_SITE_PORT a number from 1024 to 65535.')
    return int(chosen)


def url():
    return 'http://' + HOST + ':' + str(port()) + '/'


def person_page(slug, rest=''):
    """A person's page on the site, or a page under it, at the path family_site/portal/urls.py serves."""
    return url() + 'people/' + slug + '/' + rest


def venv_dir():
    return paths.data_root() / 'site-venv'


def venv_python():
    return venv_dir() / 'bin' / 'python'


def installed():
    return venv_python().is_file()


def requirements_stamp():
    return venv_dir() / 'requirements.sha256'


def requirements_digest():
    return hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()


def current():
    """True when the virtualenv holds what requirements.txt pins now. A venv made before the stamp existed reads as out of date, so the first open after an update installs what is new."""
    try:
        return installed() and requirements_stamp().read_text().strip() == requirements_digest()
    except OSError:
        return False


def install(python=None):
    """Create the virtualenv and install the pinned requirements, then prepare the database."""
    python = python or sys.executable
    check = subprocess.run([python, '-c', 'import sys; print(sys.version_info[0], sys.version_info[1])'],
                           capture_output=True, text=True, check=False)
    try:
        major, minor = [int(part) for part in check.stdout.split()]
    except ValueError:
        raise HouseholdError('Could not read the version of ' + python + '.')
    if (major, minor) < MINIMUM_PYTHON:
        raise HouseholdError('The family site needs Python ' + '.'.join(map(str, MINIMUM_PYTHON)) + ' or newer. '
                             'Run: python3.12 family.py site install (or any newer python3).')
    target = venv_dir()
    if not installed():
        _run([python, '-m', 'venv', str(target)], 'Could not create the site virtualenv')
    _run([str(venv_python()), '-m', 'pip', 'install', '--disable-pip-version-check', '-r', str(REQUIREMENTS)],
         'Could not install the site requirements')
    requirements_stamp().write_text(requirements_digest() + '\n')
    _run([str(venv_python()), '-m', 'family_site.serve', '--prepare'], 'Could not prepare the site database')


def refresh_running_venv(say=print):
    """Called by the site as it starts: when it runs from the site virtualenv and requirements.txt changed since that was installed, install the new pins first.

    The launchd job restarts the site after a reboot without going through `site start`, so this is the one place every start passes.
    A failure is logged and the site still starts; only the pages that need the new package then fail.
    """
    if Path(sys.prefix).resolve() != venv_dir().resolve() or current():
        return
    say('Updating the site software to match requirements.txt.')
    try:
        _run([sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check', '-r', str(REQUIREMENTS)], 'Could not install the site requirements')
    except HouseholdError as problem:
        say('The site software could not be updated: ' + str(problem) + ' Run: python3 family.py site install')
        return
    requirements_stamp().write_text(requirements_digest() + '\n')


def find_python():
    """A Python 3.10 or newer to build the site virtualenv with: the one running this, else the newest on the usual paths.

    A double-clicked app starts with a short search path, so Homebrew's and python.org's folders are named too.
    """
    def usable(path):
        try:
            done = subprocess.run([path, '-c', 'import sys; print(sys.version_info[0], sys.version_info[1])'],
                                  capture_output=True, text=True, check=False, timeout=20)
            major, minor = [int(part) for part in done.stdout.split()]
        except (OSError, ValueError, subprocess.SubprocessError):
            return False
        return (major, minor) >= MINIMUM_PYTHON

    if sys.version_info[:2] >= MINIMUM_PYTHON:
        return sys.executable
    search = os.pathsep.join([os.environ.get('PATH', ''), '/opt/homebrew/bin', '/usr/local/bin', '/Library/Frameworks/Python.framework/Versions/Current/bin'])
    for minor in range(20, MINIMUM_PYTHON[1] - 1, -1):
        found = shutil.which('python3.' + str(minor), path=search)
        if found and usable(found):
            return found
    found = shutil.which('python3', path=search)
    if found and usable(found):
        return found
    raise HouseholdError('The family site needs Python ' + '.'.join(map(str, MINIMUM_PYTHON)) + ' or newer, and none was found on this Mac. '
                         'Install it from https://www.python.org/downloads/ and open Family Removal again.')


def open_setup(say=print, wait=60):
    """What the Family Removal app does: install the site software if it is missing, start the site, and open its page.

    The page is the one-time setup link until someone is set up, and the site's own address after. Each step says
    what it is doing, because the first install takes a few minutes and a double-click shows no terminal.
    """
    if not installed():
        say('Installing the site software. This takes a few minutes the first time.')
        install(find_python())
    elif not current():
        say('Updating the site software. This takes a minute.')
        install(find_python())
    say('Starting the site on this Mac.')
    start()
    deadline = time.monotonic() + wait
    while not answering():
        if time.monotonic() > deadline:
            raise HouseholdError('The site did not start within ' + str(wait) + ' seconds. Its log is ' + str(job_logs.folder() / job_logs.SITE[1]) + '.')
        time.sleep(1)
    link = setup_link() or url()
    opener = os.environ.get('FAMILY_OPEN') or 'open'
    try:
        subprocess.run([opener, link], check=True, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as problem:
        raise HouseholdError('The site is running, but the browser did not open. Open ' + link + ' yourself.') from problem
    say('Opened ' + link)
    return link


def job():
    if not installed():
        raise HouseholdError('Install the site first: python3 family.py site install')
    logs = paths.private_dir(job_logs.folder())
    printed, problems = job_logs.SITE
    environment = {'FAMILY_SITE_PORT': str(port())}
    if os.environ.get('FAMILY_DATA_HOME'):
        environment['FAMILY_DATA_HOME'] = os.environ['FAMILY_DATA_HOME']
    return {
        'Label': LABEL,
        'ProgramArguments': [str(venv_python()), '-m', 'family_site.serve'],
        'WorkingDirectory': str(ROOT),
        'EnvironmentVariables': environment,
        'RunAtLoad': True,
        'KeepAlive': True,
        'StandardOutPath': str(logs / printed),
        'StandardErrorPath': str(logs / problems),
    }


def start():
    if installed() and not current():
        install(find_python())
    return schedule.install(job())


def stop():
    return schedule.uninstall(LABEL)


def answering():
    try:
        with urllib.request.urlopen(url() + 'health/', timeout=3) as reply:
            return reply.status == 200
    except (OSError, urllib.error.URLError):
        return False


def setup_link():
    """The one-time link for setting up the operator in the browser, or nothing once someone is set up."""
    file = paths.data_root() / 'site' / 'setup-token'
    try:
        return url() + 'start/' + file.read_text(encoding='utf-8').strip() + '/'
    except OSError:
        return ''


def status_lines():
    lines = []
    lines.append('Site software: ' + ('installed in ' + str(venv_dir()) if installed() else 'not installed. Run: python3 family.py site install'))
    path = schedule.plist_path(LABEL)
    if not path.is_file():
        lines.append('Site job: not running. Run: python3 family.py site start')
        return lines
    lines.append('Site job: ' + ('loaded' if schedule.loaded(LABEL) else 'plist saved, not loaded'))
    lines.append('Answering at ' + url() + ': ' + ('yes' if answering() else 'no'))
    lines.append('Served on this Mac only. Nothing is published to the internet.')
    return lines


def _run(command, problem):
    completed = subprocess.run(command, text=True, capture_output=True, check=False)
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or 'failed').strip()
        raise HouseholdError(problem + ': ' + detail[-400:])
    return completed
