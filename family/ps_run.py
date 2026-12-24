"""One people-search pass: fill the tool's form sites for each person, re-verify every 90 days.

The tool is driven only through its own command line, once for each person, in that person's own folder
(ps_state). What a person reads in the report is counted from their state file and their latest run journal.
"""

import contextlib
import fcntl
import json
import os
import subprocess
from datetime import date, timedelta

from . import holds, household, paths, ps_config, ps_install, ps_state
from .errors import HouseholdError

VERIFY_EVERY_DAYS = 90
NEEDS_YOU_STATUSES = {'captcha_failed', 'manual', 'unverified'}
NOTE_TITLE = 'Family data removal'
NOTE_NEEDS_YOU = 'The people-search pass needs you. Run: python3 family.py report'
NOTE_FAILED = 'The people-search pass stopped before it finished. Run: python3 family.py people-search run'


def results_file():
    # Not ps_install.root(): reading results for the report must not create the folder.
    return paths.data_root() / 'people-search' / 'results.json'


def load_results():
    try:
        value = json.loads(results_file().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def save_results(results):
    paths.private_file(results_file(), json.dumps(results, indent=1) + '\n')


@contextlib.contextmanager
def edit_results(say_waiting=False):
    """The saved results, read again under a lock of their own, changed by the caller and saved only if they changed.

    The pass's final save and Stop and delete both rewrite this file. Reading it again under the lock keeps either from
    writing back what it read before the other saved: a stop for a household the pass skipped would otherwise put the
    previous pass's counts back for every household that stays. Taken last, and nothing is taken while it is held, so a
    wait for it ends once the other has written the file. `say_waiting` prints that wait, for the pass's log.
    """
    with open(str(paths.private_dir(results_file().parent) / 'results.lock'), 'a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if say_waiting:
                print(holds.WAITING, flush=True)
            fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            results = load_results()
            before = json.dumps(results, sort_keys=True)
            yield results
            if json.dumps(results, sort_keys=True) != before:
                save_results(results)
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def forget_counts(slugs):
    """Take these people's counts out of the saved results, for Stop and delete."""
    # Without the people-search folder there are no results, and taking the lock would create the folder.
    if not results_file().parent.is_dir():
        return
    with edit_results() as results:
        if isinstance(results.get('people'), dict):
            results['people'] = {slug: value for slug, value in results['people'].items() if slug not in slugs}


def aidr_script():
    override = os.environ.get('FAMILY_AIDR_SCRIPT')
    return override if override else str(ps_install.app_dir() / 'bin' / 'aidr.js')


def verify_due(results, today):
    """Ninety days after the first submission, then ninety days after each check."""
    anchor = results.get('last_verify_on') or results.get('first_submit_on')
    if not anchor:
        return False
    return date.fromisoformat(anchor) + timedelta(days=VERIFY_EVERY_DAYS) <= today


def aidr(node, env, argv):
    try:
        return subprocess.run([node, aidr_script(), *argv], cwd=str(ps_install.app_dir()), env=env, check=False).returncode
    except OSError as problem:
        raise HouseholdError('Could not start the people-search tool: ' + str(problem)[:200]) from problem


def latest_journal(slug):
    folder = ps_install.person_home_path(slug) / 'logs'
    if not folder.is_dir():
        return []
    files = sorted(folder.glob('run-*.jsonl'))
    if not files:
        return []
    entries = []
    for line in files[-1].read_text(encoding='utf-8').splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and 'status' in entry:
            entries.append(entry)
    return entries


def count(state, journal):
    """found, submitted, confirmed and needs_you (with the site names) for one person, from their own state and journal."""
    scans = ps_state.by_site('scans', state.get('scans'))
    opt_outs = ps_state.by_site('optOuts', state.get('optOuts'))
    needs = {site for site, record in opt_outs.items() if record.get('pendingConfirm')}
    needs |= {str(entry.get('broker')) for entry in journal if entry.get('status') in NEEDS_YOU_STATUSES}
    return {
        'found': sum(1 for record in scans.values() if record.get('outcome') == 'found'),
        'submitted': sum(1 for record in opt_outs.values() if record.get('lastSuccess')),
        'confirmed': sum(1 for record in opt_outs.values() if str(record.get('lastDetail', '')).startswith('email-confirm:')),
        'needs_you': len(needs),
        'needs_sites': sorted(needs),
    }


def each(node, passphrase, people, argv, turn):
    """Run one step of the tool for each person, in their own folder. Everyone gets the step even when one person's
    run stops, as they did when one run held everyone. `turn` gives the person's record as it is now, or None to
    leave them out. True when every run finished."""
    finished = True
    for planned in people:
        person = turn(planned)
        if person is None:
            continue
        print('  ' + person['name'] + '.')
        if aidr(node, ps_config.run_env(passphrase, ps_install.person_home(person['slug'])), argv) != 0:
            finished = False
    return finished


def notify(message):
    command = os.environ.get('FAMILY_NOTIFIER')
    argv = [command, NOTE_TITLE, message] if command else [
        'osascript', '-e', 'display notification ' + json.dumps(message) + ' with title ' + json.dumps(NOTE_TITLE)]
    try:
        subprocess.run(argv, check=False, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        print('Could not show a notification. ' + message)


def run(first=False, today=None):
    """A pass that stops before its steps still tells the person: the monthly job has no terminal."""
    try:
        return _run(first, today)
    except HouseholdError:
        notify(NOTE_FAILED)
        raise


def _run(first, today):
    info = ps_install.require()
    today = today or date.today()
    data, _file = household.load()
    results = load_results()
    if not first and not results.get('first_run_on'):
        raise HouseholdError('Run the first pass yourself, at the terminal, so you can solve any CAPTCHA: '
                             'python3 family.py people-search run --first')
    sites = ps_config.form_brokers()
    # Under the household record's lock, as Stop and delete hands the shared record out, so a share never lands in the
    # folder of someone a stop has just removed.
    with household.edit() as fresh:
        ps_state.split(fresh)
    people, _built = ps_config.configs(data)
    passphrase = ps_config.passphrase()
    # No names before a household is held (holds.Runs): a household stopped before the pass reaches it is taken out of
    # the pass's log by the stop, and a line naming it from the record read above could land there after that.
    print('People-search pass for ' + str(len(people)) + (' person.' if len(people) == 1 else ' people.'))
    # Each household is held from the pass's first step for it until the results are saved, since every step and the
    # results cover it: Stop and delete is refused meanwhile. A household stopped before the pass reached it is gone
    # from the record the pass then reads, and gets no config, run or count.
    with holds.Runs() as held:
        written = set()

        def turn(planned):
            person, _data = held.current(planned['slug'])
            if person is None or not household.may_act(person):
                return None
            if person['slug'] not in written:
                ps_config.write_for(person, passphrase)
                written.add(person['slug'])
            return person

        # --only keeps the pass to the form sites. 2.2.0 can search only 6 of its 48 sites, so a
        # scan-first pass would never ask the others, the caller-ID sites among them.
        plan = [('submit', ['run', '--only', ','.join(sites), '--no-capsolver'])]
        failures, verified = [], False
        for name, argv in plan:
            print('Step: ' + name + '.')
            if not each(info['node'], passphrase, people, argv, turn):
                failures.append(name)
                break
        if not failures and verify_due(results, today):
            print('Step: verify (every ' + str(VERIFY_EVERY_DAYS) + ' days).')
            if not each(info['node'], passphrase, people, ['verify'], turn):
                failures.append('verify')
            else:
                verified = True
        ran, counts = [], {}
        for planned in people:
            if planned['slug'] not in written:
                continue
            person, fresh = held.current(planned['slug'])
            if person is not None:
                ran.append(person)
                counts[person['slug']] = count(ps_state.state_of(person, fresh), latest_journal(person['slug']))
        # Not onto `results`, read as the pass began: Stop and delete may have rewritten the file since.
        with edit_results(say_waiting=True) as saved:
            saved.setdefault('first_run_on', today.isoformat())
            saved['last_run_on'] = today.isoformat()
            saved['people'] = counts
            saved['failed_steps'] = failures
            if verified:
                saved['last_verify_on'] = today.isoformat()
            if not failures:
                saved.setdefault('first_submit_on', today.isoformat())
        for person in ran:
            item = counts[person['slug']]
            print(person['name'] + ': found ' + str(item['found']) + ', submitted ' + str(item['submitted'])
                  + ', confirmed ' + str(item['confirmed']) + ', needs you ' + str(item['needs_you']) + '.')
    needs = sum(item['needs_you'] for item in counts.values())
    if failures:
        notify(NOTE_FAILED)
        print('Stopped at: ' + ', '.join(failures) + '.')
        return 1
    if needs:
        notify(NOTE_NEEDS_YOU)
    return 0
