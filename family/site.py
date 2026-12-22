"""The family website: install its own virtualenv, then run it under launchd on 127.0.0.1 only.

Django and its friends live in ~/FamilyDataRemoval/site-venv, never in the interpreter that runs the
rest of the family layer, so the letters tool and family.py stay free of third-party packages.
Nothing here publishes the site to the internet.
"""

import os
import subprocess
import sys
import urllib.error
import urllib.request

from . import ROOT, paths, schedule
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
    _run([str(venv_python()), '-m', 'family_site.serve', '--prepare'], 'Could not prepare the site database')


def job():
    if not installed():
        raise HouseholdError('Install the site first: python3 family.py site install')
    logs = paths.private_dir(paths.data_root() / 'logs')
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
        'StandardOutPath': str(logs / 'site.log'),
        'StandardErrorPath': str(logs / 'site.err'),
    }


def start():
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
