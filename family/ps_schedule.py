"""A launchd job on the 1st of each month at 10:00 AM local time for the people-search pass.

If the Mac is asleep then, launchd runs it at the next wake. The job needs a
visible browser for CAPTCHAs, so it runs in the signed-in user's own session.
"""

import sys
from pathlib import Path

from . import ROOT, job_logs, paths, ps_install, schedule
from .errors import HouseholdError

LABEL = 'com.familydataremoval.people-search'


def job():
    logs = paths.private_dir(job_logs.folder())
    printed, problems = job_logs.PEOPLE_SEARCH
    info = ps_install.require()
    return {
        'Label': LABEL,
        'ProgramArguments': [sys.executable, str(ROOT / 'family.py'), 'people-search', 'run'],
        'WorkingDirectory': str(ROOT),
        'StartCalendarInterval': {'Day': 1, 'Hour': 10, 'Minute': 0},
        'StandardOutPath': str(logs / printed),
        'StandardErrorPath': str(logs / problems),
        'RunAtLoad': False,
        'EnvironmentVariables': {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin:' + str(Path(info['node']).parent)},
    }


def install():
    from . import ps_run
    if not ps_run.load_results().get('first_run_on'):
        raise HouseholdError('Run the first pass yourself before scheduling: python3 family.py people-search run --first')
    return schedule.install(job())


def uninstall():
    schedule.uninstall(LABEL)


def status_lines():
    path = schedule.plist_path(LABEL)
    if not path.is_file():
        return ['People-search schedule: not installed. Run: python3 family.py people-search schedule install']
    state = 'loaded' if schedule.loaded(LABEL) else 'plist saved, not loaded'
    return ['People-search schedule: ' + state + '.',
            'The 1st of each month at 10:00 AM local. If the Mac is asleep, it runs at the next wake.',
            'Plist: ' + str(path)]
