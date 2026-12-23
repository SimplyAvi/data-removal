"""Run the letters tool in one person’s folder. Passwords stay on stdin, never on the command line."""

import contextlib
import os
import subprocess
import sys
import threading
from pathlib import Path

from . import ROOT, lookup
from .errors import HouseholdError


# The letters tool already knows these providers' sending servers, so setup answers its server prompts with Enter.
KNOWN = {'gmail.com', 'googlemail.com', 'yahoo.com', 'icloud.com', 'me.com'}
# Microsoft's consumer mail has no app-password route the tool relies on, so it signs in through setup --mail graph.
MICROSOFT = {'outlook.com', 'hotmail.com', 'live.com'}
AOL_SERVER = 'smtp.aol.com'


def script():
    override = os.environ.get('FAMILY_UPSTREAM_SCRIPT')
    # The launcher runs the letters tool unchanged after adding the family layer's hook (see launch.py).
    return override if override else str(ROOT / 'family' / 'launch.py')


def provider(address):
    domain = address.rsplit('@', 1)[-1].strip().casefold()
    if domain in MICROSOFT:
        return 'graph'
    if domain in KNOWN:
        return 'known'
    if domain == 'aol.com':
        return 'aol'
    return 'other'


def place_number(place):
    _source_on_path()
    from fuck_data_brokers import laws
    keys = list(laws.PLACES)
    if place not in keys:
        raise HouseholdError('No letters-tool location for ' + place + '.')
    return str(keys.index(place) + 1)


def profile_lines(person):
    """Answers for upstream setup, in the order that command asks.

    A mailbox that is private (new, used only for these requests, or a member's mailbox sending for a relative)
    is reply-only, so brokers are given only the person's own addresses. Any other mailbox is one brokers may
    find the person by. Setup skips the reply-only question when there is no second address, and so must these answers.
    """
    mailbox = person['mailbox'].casefold()
    private = person.get('mailbox_private', bool(person.get('mailbox_owner')))
    others = [address for address in person['emails'] if private or address.casefold() != mailbox]
    reply_only = ['y' if private else 'n'] if others else []
    return [
        person['name'],
        person['mailbox'],
        ', '.join(others),
        *reply_only,
        '',
        'United States',
        person['city'],
        person['state'],
        place_number(person['place']),
    ]


def mail_lines(password, address='', server=''):
    """Answers for `setup --mail smtp --remember`: six server prompts, the certificate prompt, then the password.

    Gmail, Yahoo and iCloud keep the letters tool's own servers. AOL is not in its list, so its sending
    server is typed; the reading server then follows as imap.aol.com. Any other provider needs the sending
    server the person gives. The password is the last prompt, then Enter reuses it for IMAP.
    """
    kind = provider(address) if address else 'known'
    if kind == 'graph':
        raise HouseholdError('Outlook.com, Hotmail and Live sign in through Microsoft. There is no app password for them.')
    first = ''
    if kind == 'aol':
        first = server or AOL_SERVER
    elif kind == 'other':
        if not server:
            raise HouseholdError('Enter the sending (SMTP) server for ' + address + ', such as smtp.example.com.')
        first = server
    elif server:
        first = server
    return [first, '', '', '', '', '', '', password, '']


def graph_lines(client_id, tenant=''):
    """Answers for `setup --mail graph --remember`: the person's own app registration, then its tenant."""
    if not client_id:
        raise HouseholdError('Enter the client ID of your own Microsoft app registration.')
    return [client_id, tenant]


def optout_lines(home, send=True):
    """S sends the first batch when there are letters, and D with `send` False drafts it without sending.
    y prepares form sheets when there are no letters.

    A stand-in tool (FAMILY_UPSTREAM_SCRIPT) cannot be planned against, so the
    demo and the tests send S or D and the stand-in must not deliver mail.
    """
    letters = 'S' if send else 'D'
    if os.environ.get('FAMILY_UPSTREAM_SCRIPT'):
        return [letters]
    with _in_folder(home):
        try:
            from fuck_data_brokers import batch, storage
            review = batch.plan(storage.load())
        except Exception as problem:
            raise HouseholdError('Could not review the first opt-out batch: ' + _short(problem)) from problem
    if review['letters']:
        return [letters]
    if any(not item.get('ref') for item in review['forms']):
        return ['y']
    return ['']


def sender_env(person):
    """Tell the hooks who sends for this person, and which past addresses their letters list.

    Only a relative on a shared mailbox has a sender; anyone with saved past addresses has those.
    """
    env = lookup.to_env(person)
    owner = person.get('mailbox_owner')
    if owner:
        env.update({'FAMILY_SENDER_NAME': owner, 'FAMILY_SENDER_ADDRESS': person['mailbox'],
                    'FAMILY_SENDER_FOR': 'guardian' if person.get('child') else 'person'})
    return env


def run(home, argv, lines, secret='', extra_env=None, stream=False, program=''):
    """Run one upstream command. `secret` is removed from anything this function prints.

    `stream` leaves the tool's output on the terminal: Microsoft's sign-in prints a code to type
    into a web page, and that must be seen while the tool waits. `lines` None also leaves the
    keyboard to the person, for a command whose questions they answer themselves. `program` runs another
    script in the person's folder in place of the letters tool.
    """
    env = os.environ.copy()
    env['FDB_HOME'] = str(home)
    for name in ('FAMILY_UPSTREAM_SCRIPT', 'FAMILY_SENDER_NAME', 'FAMILY_SENDER_ADDRESS', 'FAMILY_SENDER_FOR', 'FAMILY_PAST_ADDRESSES'):
        env.pop(name, None)
    env.update(extra_env or {})
    command = [sys.executable, program or script(), *argv]
    what = ' '.join(argv) or Path(program).stem.replace('_', ' ')
    stream = stream or lines is None
    try:
        completed = subprocess.run(
            command, input=None if lines is None else '\n'.join(lines) + '\n', text=True, capture_output=not stream,
            cwd=str(ROOT), env=env, check=False)
    except OSError as problem:
        raise HouseholdError('Could not start the letters tool: ' + _short(problem)) from problem
    if stream:
        if completed.returncode != 0:
            raise HouseholdError('The letters tool failed (' + what + ').')
        return completed
    shown = _redact(completed.stdout, secret)
    if shown.strip():
        print(shown, end='' if shown.endswith('\n') else '\n')
    if completed.returncode != 0:
        detail = _redact((completed.stderr or completed.stdout or 'the letters tool stopped').strip(), secret)
        raise HouseholdError('The letters tool failed (' + what + '): ' + _short(detail))
    return completed


def setup_person(person, password, send=True):
    """Upstream setup, then the mailbox (Keychain via --remember), then optout-all once.

    With `send` False the first batch is drafted and nothing is sent: a relative's letters say they are sent
    with their signed permission, so they wait until that form is recorded and send_first_batch sends them.
    """
    home = Path(person['home'])
    extra = sender_env(person)
    if provider(person['mailbox']) == 'graph':
        lines = graph_lines(person.get('graph_client_id', ''))
        argv, secret, stream = ['setup', '--mail', 'graph', '--remember'], '', True
    else:
        if not password:
            raise HouseholdError('No app password entered. Nothing was saved for this mailbox.')
        lines = mail_lines(password, person['mailbox'], person.get('smtp_server', ''))
        argv, secret, stream = ['setup', '--mail', 'smtp', '--remember'], password, False
    run(home, ['setup'], profile_lines(person), secret=secret, extra_env=extra)
    run(home, argv, lines, secret=secret, extra_env=extra, stream=stream)
    run(home, ['optout-all'], optout_lines(home, send), secret=secret, extra_env=extra)


def send_first_batch(person):
    """Send the first batch setup drafted, with the password the letters tool saved.

    A scheduled auto --send leaves a batch's first letters unsent, so only optout-all sends them. It reuses
    the drafts and never writes to a company twice.
    """
    home = Path(person['home'])
    return run(home, ['optout-all'], optout_lines(home), extra_env=sender_env(person))


def keeps_mailbox(person):
    """Whether the person's folder already holds the letters tool's mail settings, so it needs the new password too."""
    return provider(person['mailbox']) != 'graph' and (Path(person['home']) / 'mail.json').exists()


def save_mailbox(person, password):
    """Save the details and then the mailbox again in the person's folder, with the password the sender just gave.

    The letters tool takes the mailbox address for the mail settings from the folder's saved details, so a changed
    address needs the details step first.
    """
    home, extra = Path(person['home']), sender_env(person)
    run(home, ['setup'], profile_lines(person), secret=password, extra_env=extra)
    run(home, ['setup', '--mail', 'smtp', '--remember'], mail_lines(password, person['mailbox'], person.get('smtp_server', '')),
        secret=password, extra_env=extra)


def auto(person, limit=20):
    """The weekly routine for one person: up to `limit` new first letters (the household's pace), then send."""
    return run(Path(person['home']), ['auto', '--send', '--inbox', '--limit', str(limit)], [], extra_env=sender_env(person))


def at_terminal(person, argv):
    """One letters-tool command in this person's folder, with the person answering its questions.

    The tool picks its folder from FDB_HOME, not the working folder, so running it by hand in a
    person's folder would use the default one and, for a relative, skip the launcher's letter hook.
    The keyboard stays the person's, so a question the tool asks only at a terminal is asked.
    """
    return run(Path(person['home']), argv, None, extra_env=sender_env(person))


def answer_warning(person):
    """Save the person's yes to the letters tool's warning before new first letters, in their own folder.

    The tool asks it only in its own send, at a terminal. The family site asks it on the person's page instead.
    """
    return run(Path(person['home']), [], [], program=str(ROOT / 'family' / 'answer_warning.py'))


def new_letters_held(state):
    """The companies whose new first letters the letters tool's scheduled send leaves unsent until the person's
    warning is answered, by the test its routine makes (tracker.routine). A one-time regional batch is not among
    them: the scheduled send never sends one."""
    _source_on_path()
    from fuck_data_brokers import records, tracker
    if not tracker.needs_letters_warning(state):
        return []
    queue = tracker.send_queue(state, len(records.unsent(state)), scheduled=True)
    return [item['broker'] for item in queue if item['label'] == 'request']


def waiting(person):
    """What waits in this person's folder for the family layer to point at: letters `run` sends, the
    references of forms the person submits themselves and then records with `family.py sent`, whether the
    letters tool's warning before new first letters is still unanswered there, and whether new letters wait
    for that answer, which `family.py send` gives."""
    home = Path(person['home'])
    if not (home / 'state.json').exists():
        return {'letters': 0, 'forms': [], 'warning': True, 'held_new': False}
    with _in_folder(home):
        try:
            from fuck_data_brokers import records, storage, tracker
            state = storage.load()
            return {'letters': len(records.unsent(state)), 'forms': sorted(r['ref'] for r in records.forms_waiting(state)),
                    'warning': tracker.needs_letters_warning(state), 'held_new': bool(new_letters_held(state))}
        except Exception as problem:
            raise HouseholdError('Could not read what waits in ' + person['name'] + '’s folder: ' + _short(problem)) from problem


# FDB_HOME is one value for the whole process, so only one thread at a time may point it at a person's folder.
_FOLDER_LOCK = threading.RLock()


@contextlib.contextmanager
def in_folder(home):
    """The letters tool's own modules in this process, reading this person's folder.

    The tool reads FDB_HOME each time it opens a file, so it is set only for the reading and put back after.
    """
    with _FOLDER_LOCK:
        _source_on_path()
        previous = os.environ.get('FDB_HOME')
        os.environ['FDB_HOME'] = str(home)
        try:
            yield
        finally:
            if previous is None:
                os.environ.pop('FDB_HOME', None)
            else:
                os.environ['FDB_HOME'] = previous


_in_folder = in_folder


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


def stop_letter(person, command, key, password=''):
    """Ask family/stop_letter.py about one broker, or to write and send that broker's first letter, in the person's folder.

    Runs the real tool's code even when FAMILY_UPSTREAM_SCRIPT names a stand-in, because the stand-in has no one-broker
    command. The password goes on standard input and is removed from anything printed.
    """
    import json
    env = os.environ.copy()
    env['FDB_HOME'] = str(person['home'])
    for name in ('FAMILY_UPSTREAM_SCRIPT', 'FAMILY_SENDER_NAME', 'FAMILY_SENDER_ADDRESS', 'FAMILY_SENDER_FOR', 'FAMILY_PAST_ADDRESSES'):
        env.pop(name, None)
    env.update(sender_env(person))
    try:
        done = subprocess.run([sys.executable, str(ROOT / 'family' / 'stop_letter.py'), command, key], input=password + '\n', text=True,
                              capture_output=True, cwd=str(ROOT), env=env, check=False, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as problem:
        raise HouseholdError('Could not run the letters tool: ' + _short(problem)) from problem
    try:
        return json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise HouseholdError('The letters tool gave no answer: ' + _short(_redact(done.stderr or done.stdout, password))) from None
