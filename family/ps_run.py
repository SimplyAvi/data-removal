"""One people-search pass: fill the tool's form sites for each person, re-verify every 90 days.

The tool is driven only through its own command line. What a person reads in
the report is counted from the tool's state file and its latest run journal.
"""

import json
import os
import subprocess
from datetime import date, timedelta

from . import household, paths, ps_config, ps_install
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


def label(person):
    first, last = ps_config.split_name(person['name'])
    return first + ' ' + last


def owner(key, people):
    """The person a state key belongs to: Broker|First Last, or the bare broker name for the first person."""
    if '|' in key:
        wanted = key.split('|', 1)[1]
        return next((person['slug'] for person in people if label(person) == wanted), None)
    return people[0]['slug']


def read_json(path):
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def latest_journal():
    folder = ps_install.home_dir() / 'logs'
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


def count(people, state, journal):
    """found, submitted, confirmed and needs_you (with the site names) for each person, by slug."""
    totals = {person['slug']: {'found': 0, 'submitted': 0, 'confirmed': 0, 'needs_you': 0, 'needs_sites': []}
              for person in people}
    needs = {person['slug']: set() for person in people}
    for key, record in (state.get('scans') or {}).items():
        slug = owner(key, people)
        if slug and isinstance(record, dict) and record.get('outcome') == 'found':
            totals[slug]['found'] += 1
    for key, record in (state.get('optOuts') or {}).items():
        slug = owner(key, people)
        if not slug or not isinstance(record, dict):
            continue
        if record.get('lastSuccess'):
            totals[slug]['submitted'] += 1
        if str(record.get('lastDetail', '')).startswith('email-confirm:'):
            totals[slug]['confirmed'] += 1
        if record.get('pendingConfirm'):
            needs[slug].add(key.split('|', 1)[0])
    by_label = {label(person): person['slug'] for person in people}
    for entry in journal:
        slug = by_label.get(entry.get('person')) or (people[0]['slug'] if not entry.get('person') else None)
        if slug and entry.get('status') in NEEDS_YOU_STATUSES:
            needs[slug].add(str(entry.get('broker')))
    for slug, brokers in needs.items():
        totals[slug]['needs_you'] = len(brokers)
        totals[slug]['needs_sites'] = sorted(brokers)
    return totals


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
    passphrase, people = ps_config.prepare(data)
    env = ps_config.run_env(passphrase)
    print('People-search pass for ' + ', '.join(person['name'] for person in people) + '.')
    # --only keeps the pass to the form sites. 2.2.0 can search only 6 of its 48 sites, so a
    # scan-first pass would never ask the others, the caller-ID sites among them.
    plan = [('submit', ['run', '--only', ','.join(sites), '--no-capsolver'])]
    failures = []
    for name, argv in plan:
        print('Step: ' + name + '.')
        if aidr(info['node'], env, argv) != 0:
            failures.append(name)
            break
    if not failures and verify_due(results, today):
        print('Step: verify (every ' + str(VERIFY_EVERY_DAYS) + ' days).')
        if aidr(info['node'], env, ['verify']) != 0:
            failures.append('verify')
        else:
            results['last_verify_on'] = today.isoformat()
    counts = count(people, read_json(ps_install.home_dir() / 'state.json'), latest_journal())
    results.setdefault('first_run_on', today.isoformat())
    results['last_run_on'] = today.isoformat()
    results['people'] = counts
    results['failed_steps'] = failures
    if not failures:
        results.setdefault('first_submit_on', today.isoformat())
    save_results(results)
    needs = sum(item['needs_you'] for item in counts.values())
    for person in people:
        item = counts[person['slug']]
        print(person['name'] + ': found ' + str(item['found']) + ', submitted ' + str(item['submitted'])
              + ', confirmed ' + str(item['confirmed']) + ', needs you ' + str(item['needs_you']) + '.')
    if failures:
        notify(NOTE_FAILED)
        print('Stopped at: ' + ', '.join(failures) + '.')
        return 1
    if needs:
        notify(NOTE_NEEDS_YOU)
    return 0
