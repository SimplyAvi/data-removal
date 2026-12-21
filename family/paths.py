"""Where household files live: one private folder, never inside the repository."""

import os
import stat
from pathlib import Path

from . import ROOT
from .errors import HouseholdError


def data_root():
    """The household folder. FAMILY_DATA_HOME overrides it for a test or a demo."""
    chosen = os.environ.get('FAMILY_DATA_HOME')
    path = Path(chosen).expanduser() if chosen else Path.home() / 'FamilyDataRemoval'
    if not path.is_absolute():
        raise HouseholdError('Give FAMILY_DATA_HOME a full path.')
    path = path.resolve()
    repo = ROOT.resolve()
    if path == repo or repo in path.parents:
        raise HouseholdError('Household files stay out of the project folder. Use ~/FamilyDataRemoval.')
    return private_dir(path)


def private_dir(path):
    """A real directory, mode 0700, owned by this account. A link is refused."""
    path = Path(path)
    if path.is_symlink():
        raise HouseholdError('Refusing a link at ' + str(path) + '.')
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or path.is_symlink():
        raise HouseholdError('Use a real folder, not a link, at ' + str(path) + '.')
    if hasattr(os, 'geteuid') and info.st_uid != os.geteuid():
        raise HouseholdError('Use a folder you own at ' + str(path) + '.')
    if stat.S_IMODE(info.st_mode) != 0o700:
        path.chmod(0o700)
    return path


def private_file(path, data):
    """Write a new private file. Never follow a link at the destination."""
    path = Path(path)
    if path.is_symlink():
        raise HouseholdError('Refusing a link at ' + str(path) + '.')
    private_dir(path.parent)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_bytes(data if isinstance(data, bytes) else data.encode('utf-8'))
    temporary.chmod(0o600)
    os.replace(temporary, path)
    path.chmod(0o600)
    return path
