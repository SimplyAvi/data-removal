"""A launchd job every Monday at 9:00 AM local time.

If the Mac is asleep at that minute, launchd starts the job at the next wake.
That is StartCalendarInterval’s own rule, so this plist adds no second catch-up key.
`family.py schedule install` writes it, and so does the operator's Turn on button on the family site;
`family.py schedule uninstall` and the Turn off button beside it remove it.
"""

import os
import plistlib
import subprocess
import sys
from pathlib import Path

from . import ROOT, job_logs, paths
from .errors import HouseholdError

LABEL = 'com.familydataremoval.weekly'
# launchd counts Sunday as 0 and as 7, so Monday is 1.
WHEN = {'Weekday': 1, 'Hour': 9, 'Minute': 0}


def agents_dir():
    override = os.environ.get('FAMILY_LAUNCH_AGENTS')
    folder = Path(override).expanduser() if override else Path.home() / 'Library' / 'LaunchAgents'
    if not folder.is_absolute():
        raise HouseholdError('Give FAMILY_LAUNCH_AGENTS a full path.')
    return paths.private_dir(folder) if override else folder


def plist_path(label=LABEL):
    return agents_dir() / (label + '.plist')


def domain():
    return 'gui/' + str(os.getuid())


def launchctl():
    return os.environ.get('FAMILY_LAUNCHCTL') or 'launchctl'


def job():
    root = paths.data_root()
    logs = paths.private_dir(job_logs.folder())
    printed, problems = job_logs.WEEKLY
    plan = {
        'Label': LABEL,
        'ProgramArguments': [sys.executable, str(ROOT / 'family.py'), 'run'],
        'WorkingDirectory': str(ROOT),
        'StartCalendarInterval': dict(WHEN),
        'StandardOutPath': str(logs / printed),
        'StandardErrorPath': str(logs / problems),
        'RunAtLoad': False,
    }
    # launchd starts the run without the environment of whoever turned it on. Without FAMILY_DATA_HOME it would
    # read the default household folder, not the one its logs and the family site use; without FAMILY_SITE_PORT
    # the site addresses it prints would name the default port, not the one the site is served on.
    carried = {'FAMILY_SITE_PORT': os.environ['FAMILY_SITE_PORT']} if os.environ.get('FAMILY_SITE_PORT') else {}
    if os.environ.get('FAMILY_DATA_HOME'):
        carried['FAMILY_DATA_HOME'] = str(root)
    if carried:
        plan['EnvironmentVariables'] = carried
    return plan


def install(plan=None):
    """Write the plist for a job and load it. The weekly job is the default; other jobs pass their own plan."""
    plan = plan or job()
    path = plist_path(plan['Label'])
    agents_dir().mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open('wb') as handle:
        plistlib.dump(plan, handle, fmt=plistlib.FMT_XML)
    path.chmod(0o600)
    _launch('bootout', domain() + '/' + plan['Label'], ignore=True)
    _launch('bootstrap', domain(), str(path), ignore=False)
    return path


def uninstall(label=LABEL):
    path = plist_path(label)
    _launch('bootout', domain() + '/' + label, ignore=True)
    if path.exists() and not path.is_symlink():
        path.unlink()
    return path


def loaded(label=LABEL):
    return _launch('print', domain() + '/' + label, ignore=True).returncode == 0


def status_lines():
    path = plist_path()
    if not path.is_file():
        return ['Schedule: not installed. Run: python3 family.py schedule install']
    state = 'loaded' if loaded() else 'plist saved, not loaded'
    return [
        'Schedule: ' + state + '.',
        'Mondays at 9:00 AM local. If the Mac is asleep, it runs at the next wake.',
        'Plist: ' + str(path),
        'Command: ' + ' '.join(job()['ProgramArguments']),
    ]


def _launch(*args, ignore):
    try:
        completed = subprocess.run([launchctl(), *args], text=True, capture_output=True, check=False)
    except OSError as problem:
        if ignore:
            return subprocess.CompletedProcess(args, 1, '', str(problem))
        raise HouseholdError('Could not run launchctl: ' + str(problem)) from problem
    if completed.returncode != 0 and not ignore:
        detail = (completed.stderr or completed.stdout or 'launchctl failed').strip()
        raise HouseholdError('launchctl ' + args[0] + ' failed: ' + detail[:400])
    return completed
