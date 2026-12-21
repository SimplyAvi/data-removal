"""Run the letters tool in one person’s folder. Passwords stay on stdin, never on the command line."""

import os
import subprocess
import sys
from pathlib import Path

from . import ROOT
from .errors import HouseholdError


def script():
    override = os.environ.get('FAMILY_UPSTREAM_SCRIPT')
    return override if override else str(ROOT / 'fuck_data_brokers.py')


def place_number(place):
    _source_on_path()
    from fuck_data_brokers import laws
    keys = list(laws.PLACES)
    if place not in keys:
        raise HouseholdError('No letters-tool location for ' + place + '.')
    return str(keys.index(place) + 1)


def profile_lines(person):
    """Answers for upstream setup, in the order that command asks."""
    return [
        person['name'],
        person['mailbox'],
        ', '.join(person['emails']),
        'y',
        '',
        'United States',
        person['city'],
        person['state'],
        place_number(person['place']),
    ]


def mail_lines(password):
    """Empty answers keep Gmail’s servers. The password is the last prompt, then Enter reuses it for IMAP."""
    return ['', '', '', '', '', '', '', password, '']


def optout_lines(home):
    """S sends the first batch when there are letters. y prepares form sheets when there are no letters.

    A stand-in tool (FAMILY_UPSTREAM_SCRIPT) cannot be planned against, so the
    demo and the tests send S and the stand-in must not deliver mail.
    """
    if os.environ.get('FAMILY_UPSTREAM_SCRIPT'):
        return ['S']
    _source_on_path()
    previous = os.environ.get('FDB_HOME')
    os.environ['FDB_HOME'] = str(home)
    try:
        from fuck_data_brokers import batch, storage
        review = batch.plan(storage.load())
    except Exception as problem:
        raise HouseholdError('Could not review the first opt-out batch: ' + _short(problem)) from problem
    finally:
        if previous is None:
            os.environ.pop('FDB_HOME', None)
        else:
            os.environ['FDB_HOME'] = previous
    if review['letters']:
        return ['S']
    if any(not item.get('ref') for item in review['forms']):
        return ['y']
    return ['']


def run(home, argv, lines, secret=''):
    """Run one upstream command. `secret` is removed from anything this function prints."""
    env = os.environ.copy()
    env['FDB_HOME'] = str(home)
    env.pop('FAMILY_UPSTREAM_SCRIPT', None)
    command = [sys.executable, script(), *argv]
    try:
        completed = subprocess.run(
            command, input='\n'.join(lines) + '\n', text=True, capture_output=True,
            cwd=str(ROOT), env=env, check=False)
    except OSError as problem:
        raise HouseholdError('Could not start the letters tool: ' + _short(problem)) from problem
    shown = _redact(completed.stdout, secret)
    if shown.strip():
        print(shown, end='' if shown.endswith('\n') else '\n')
    if completed.returncode != 0:
        detail = _redact((completed.stderr or completed.stdout or 'the letters tool stopped').strip(), secret)
        raise HouseholdError('The letters tool failed (' + ' '.join(argv) + '): ' + _short(detail))
    return completed


def setup_person(person, password):
    """Upstream setup, then Keychain via --remember, then optout-all once."""
    if not password:
        raise HouseholdError('No app password entered. Nothing was saved for this mailbox.')
    home = Path(person['home'])
    run(home, ['setup'], profile_lines(person), secret=password)
    run(home, ['setup', '--mail', 'smtp', '--remember'], mail_lines(password), secret=password)
    run(home, ['optout-all'], optout_lines(home), secret=password)


def auto(person):
    return run(Path(person['home']), ['auto', '--send', '--inbox'], [])


def _source_on_path():
    source = str(ROOT / 'src')
    if source not in sys.path:
        sys.path.insert(0, source)


def _redact(text, secret):
    if secret:
        text = text.replace(secret, '[redacted]')
    return text


def _short(problem):
    return (str(problem) or type(problem).__name__)[:400]
