"""Each person's own people-search record, and the one-time split of the record people used to share.

The tool keys a record in its state file by the site's name, and when its config holds more than one person, by
"Site|First Last" (lib/config.js stateKey in 2.2.0). Middle names are not in that key, so Ana Cole and Ana B Cole, or
two Ana Coles in different households, shared one record. Each person now runs with a config that holds only them,
in a folder of their own (ps_install.person_home), so nobody's record is keyed by a name at all.

Before that, everyone ran from one shared folder. split() hands that record out once: a "Site|First Last" record to
the one person with that first and last name, or, where two share them, to the one whose identity fingerprint the
record carries; a bare "Site" record to the first person in the config, as the tool does. A record that fits nobody
for certain is left behind, and the tool then treats that site as never asked for them.
"""

import hashlib
import json
import re
import shutil
from datetime import datetime

from . import household, paths, ps_config, ps_install
from .errors import HouseholdError

TABLES = ('optOuts', 'scans')
# When the tool last touched a record of each kind, the stamps its own readers compare to choose between a bare and
# a "Site|First Last" record (lib/config.js _touchedMs for opt-outs, lib/scan.js _atMs for scans).
TOUCHED = {'optOuts': ('lastAttempt', 'lastSuccess', 'knowRequestedAt'), 'scans': ('at',)}


def read_json(path):
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def shared_file():
    """The state file everyone shared before each person had a folder. Read without creating any folder."""
    return paths.data_root() / 'people-search' / 'home' / 'state.json'


def set_aside_file():
    """Where split() keeps the shared file once each share is handed out, with any record it could not place."""
    return shared_file().with_name('state.before-split.json')


def shared_config():
    """The encrypted config of everyone who could run, written in the shared folder by each pass before the split."""
    return shared_file().with_name('config.json.enc')


def shared_backup():
    """The copy of the shared state the tool keeps beside it, from before its last save."""
    return shared_file().with_name('state.json.bak')


def shared_checkpoint():
    """The resume checkpoint the tool keeps beside the shared state: a pass's phase, person index, broker key and the
    rows it finished. It names no one."""
    return shared_file().with_name('state.json.checkpoint')


def shared_logs():
    return shared_file().parent / 'logs'


def shared_journals():
    """The run journals the tool wrote in the shared folder before the split, one logs/run-<time>.jsonl per pass."""
    folder = shared_logs()
    return sorted(folder.glob('run-*.jsonl')) if folder.is_dir() else []


def shared_summaries():
    """The run summary the tool wrote beside each journal, logs/run-<time>.json, with the same result entries."""
    folder = shared_logs()
    return sorted(folder.glob('run-*.json')) if folder.is_dir() else []


def shared_audits():
    """The opt-out audit reports the tool wrote in the shared folder, logs/audit-<time>.md."""
    folder = shared_logs()
    return sorted(folder.glob('audit-*.md')) if folder.is_dir() else []


def shared_snapshots():
    """The pre-submit page pictures of the tool's submissions, logs/snapshots. Named by site and time, not by person."""
    return shared_logs() / 'snapshots'


def browser_folder():
    """The profileDir every pass gives the tool (ps_config.build), where it keeps a Chromium profile for each person."""
    return shared_file().with_name('browser')


def state_file(slug):
    return ps_install.person_home_path(slug) / 'state.json'


def site_of(key):
    return str(key).split('|', 1)[0]


def label(person):
    first, last = ps_config.split_name(person['name'])
    return first + ' ' + last


def fingerprint(person):
    """The tool's identity fingerprint (lib/identity.js personFingerprint): sha256 of first name, last name, the ZIP's
    first five characters and the email the config gives, each trimmed, lower-cased and with spaces collapsed."""
    entry = ps_config.person_entry(person)
    fields = [re.sub(r'\s+', ' ', str(entry.get(name) or '').strip().lower()) for name in ('firstName', 'lastName', 'zip', 'email')]
    fields[2] = fields[2][:5]
    return hashlib.sha256('\n'.join(fields).encode('utf-8')).hexdigest()[:16]


def profile_hash(person):
    """The hash in the name of the tool's Chromium profile for this person (lib/browser.js identityHash): sha256 of the
    first and last name, the ZIP with its spaces dropped and the email the config gives, each trimmed, lower-cased and
    with spaces collapsed, then the phone's digits; its first 10 hex characters."""
    entry = ps_config.person_entry(person)

    def norm(value):
        return re.sub(r'\s+', ' ', str(value or '').strip().lower())
    fields = [norm(entry['firstName'] + ' ' + entry['lastName']), norm(entry['zip']).replace(' ', ''), norm(entry['email']),
              re.sub(r'[^0-9]', '', str(entry.get('phone') or entry.get('phoneFormatted') or ''))]
    return hashlib.sha256('\n'.join(fields).encode('utf-8')).hexdigest()[:10]


def _touched(table, record):
    stamps = []
    for name in TOUCHED[table]:
        try:
            stamps.append(datetime.fromisoformat(str(record.get(name)).replace('Z', '+00:00')).timestamp())
        except ValueError:
            continue
    return max(stamps, default=float('-inf'))


def by_site(table, records):
    """One record per site: of a bare and a "Site|First Last" record, the one touched last, as the tool reads them."""
    chosen = {}
    for key, record in (records or {}).items():
        if not isinstance(record, dict):
            continue
        site = site_of(key)
        if site not in chosen or _touched(table, record) > _touched(table, chosen[site]):
            chosen[site] = record
    return chosen


def _fingerprints(people):
    prints = {}
    for person in people:
        try:
            prints[person['slug']] = fingerprint(person)
        except HouseholdError:
            continue
    return prints


def _owner(key, record, data, prints, first):
    """The slug a record in the shared file belongs to, or None when that cannot be told for certain. first is the
    slug of the person the shared config listed first, who owns its bare "Site" records."""
    stamp = record.get('fp')
    if '|' not in key:
        if not stamp or prints.get(first) == stamp:
            return first
        matches = [slug for slug, value in prints.items() if value == stamp]
        return matches[0] if len(matches) == 1 else None
    name = key.split('|', 1)[1]
    same = []
    for person in data['people']:
        try:
            if label(person) == name:
                same.append(person['slug'])
        except HouseholdError:
            continue
    if len(same) > 1:
        same = [slug for slug in same if stamp and prints.get(slug) == stamp]
    return same[0] if len(same) == 1 else None


def share_of(person, data, shared):
    """This person's records from the shared state, keyed by site alone as the tool writes them for one person."""
    prints = _fingerprints(data['people'])
    runners = household.eligible(data)
    first = runners[0]['slug'] if runners else None
    share = {}
    for table in TABLES:
        mine = {key: record for key, record in (shared.get(table) or {}).items()
                if isinstance(record, dict) and _owner(key, record, data, prints, first) == person['slug']}
        share[table] = by_site(table, mine)
    return share


def state_of(person, data=None):
    """The tool's state for this person: from their own folder, or their share of the shared file not yet split."""
    own = state_file(person['slug'])
    if own.is_file() or not shared_file().is_file():
        return read_json(own)
    return share_of(person, data or household.load()[0], read_json(shared_file()))


def split(data):
    """Hand the shared state out to each person's folder once, then set the shared file aside. Returns the slugs given
    a share. A person who already has a state file of their own keeps it."""
    source = shared_file()
    if not source.is_file():
        return []
    shared = read_json(source)
    given = []
    for person in data['people']:
        share = share_of(person, data, shared)
        target = ps_install.person_home(person['slug']) / 'state.json' if any(share.values()) else None
        if target and not target.exists():
            paths.private_file(target, json.dumps(share, indent=2) + '\n')
            given.append(person['slug'])
    try:
        source.rename(set_aside_file())
    except FileNotFoundError:
        pass
    return given


def forget(people, staying):
    """Take every record that may be one of these people's out of the copy split() set aside: any record stamped with
    their fingerprint; a "Site|First Last" record under their first and last name, unless its stamp is the fingerprint
    of someone in `staying` under their details today, as a namesake's is; and an unstamped bare "Site" record, which
    the tool gave whoever its config listed first. Each name the household record knows them by counts (_every_name).
    The household record keeps no earlier ZIP or mailbox, so a stamp from before a person's ZIP or mailbox changed is
    nobody's fingerprint today, and the name the record is filed under is what marks it as theirs. No pass reads that
    copy, so a namesake or first person whose copy goes too loses nothing in use. With nobody in `staying`, the file
    goes."""
    _forget_records(set_aside_file(), people, staying)


def _forget_records(source, people, staying):
    """forget() for one copy of the shared state: its records that may be these people's are taken out, or the copy goes."""
    if not source.is_file() or source.is_symlink():
        return
    if not staying:
        source.unlink()
        return
    labels, prints = set(), set()
    for person in _every_name(people):
        try:
            labels.add(label(person))
            prints.add(fingerprint(person))
        except HouseholdError:
            continue
    keep = set(_fingerprints(staying).values())

    def theirs(key, record):
        stamp = record.get('fp') if isinstance(record, dict) else None
        if stamp in prints:
            return True
        if '|' not in key:
            return not stamp
        return key.split('|', 1)[1] in labels and stamp not in keep

    shared = read_json(source)
    changed = False
    for table in TABLES:
        records = shared.get(table)
        if isinstance(records, dict):
            kept = {key: record for key, record in records.items() if not theirs(key, record)}
            changed = changed or len(kept) != len(records)
            shared[table] = kept
    if changed:
        paths.private_file(source, json.dumps(shared, indent=2) + '\n')


def _every_name(people):
    """Each of these people once under each full name the household record knows them by (household.names_of). The
    tool keyed, stamped and reported each record under the name the person had the day it wrote it, so what a pass left
    before a rename carries an earlier name."""
    return [dict(person, name=name) for person in people for name in household.names_of(person)]


def _labels(people):
    found = set()
    for person in people:
        try:
            name = label(person).strip()
        except HouseholdError:
            continue
        # A blank name would match every line of an audit report, so it never counts as anyone's.
        if name:
            found.add(name)
    return found


def _mentions(text, name):
    return re.search(r'(?<!\w)' + re.escape(name) + r'(?!\w)', text, re.IGNORECASE) is not None


def _unlink(file):
    if file.is_file() and not file.is_symlink():
        file.unlink()


def forget_shared_leftovers(people, staying):
    """Take these people out of what the passes left in the shared folder before the split. No pass reads any of it
    any more: each person runs with a config, journals and state of their own, in their own folder.

    The encrypted config goes whole, since it cannot be cut down to the people in `staying`. Each run journal and its
    run summary keep their header and end lines, and each result line whose "person" (lib/logger.js personLabel: first
    and last name) names someone in `staying` and none of these people. Every other line goes: one naming a deleted
    person or their namesake, someone no longer in the household record or nobody, and a line a crash cut short. A
    journal or summary left with no result line goes. An audit report naming any of these people goes whole. The
    pre-submit snapshots go whole, as their names carry no person and a page may show one. The resume checkpoint names
    no one and goes with them. The copy of the state the tool kept before its last save takes the same cut as the set-
    aside copy. These people are matched by each name the household record knows them by (_every_name), and the people
    in `staying` by their name today. A stop that deletes nobody leaves every file as it is."""
    if not people:
        return
    deleted = _labels(_every_name(people))
    names = _labels(staying) - deleted
    _unlink(shared_config())
    _unlink(shared_checkpoint())
    _forget_records(shared_backup(), people, staying)
    for file in shared_journals() + shared_summaries():
        if file.is_symlink() or not file.is_file():
            continue
        if file.suffix == '.json':
            _cut_summary(file, names)
        else:
            _cut_journal(file, names)
    for file in shared_audits():
        if file.is_file() and not file.is_symlink():
            text = file.read_text(encoding='utf-8', errors='replace')
            if any(_mentions(text, name) for name in deleted):
                file.unlink()
    folder = shared_snapshots()
    if folder.is_dir() and not folder.is_symlink():
        shutil.rmtree(folder)


def _result_kept(entry, names):
    return isinstance(entry, dict) and isinstance(entry.get('person'), str) and entry['person'] in names


def _cut_journal(file, names):
    lines = file.read_text(encoding='utf-8', errors='replace').splitlines()
    kept, results = [], 0
    for text in lines:
        try:
            entry = json.loads(text)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        if entry.get('type') in ('run', 'end'):
            kept.append(text)
        elif _result_kept(entry, names):
            kept.append(text)
            results += 1
    if not results:
        file.unlink()
    elif len(kept) != len(lines):
        paths.private_file(file, '\n'.join(kept) + '\n')


def _cut_summary(file, names):
    """A run summary is one JSON object: its result buckets are lists of entries, the other fields hold no person."""
    try:
        summary = json.loads(file.read_text(encoding='utf-8', errors='replace'))
    except ValueError:
        summary = None
    if not isinstance(summary, dict):
        file.unlink()
        return
    results, kept = 0, {}
    for bucket, value in summary.items():
        if isinstance(value, list):
            entries = [entry for entry in value if _result_kept(entry, names)]
            results += len(entries)
            kept[bucket] = entries
        else:
            kept[bucket] = value
    if not results:
        file.unlink()
    elif kept != summary:
        paths.private_file(file, json.dumps(kept, indent=2) + '\n')


# The folder lib/browser.js profileDirFor gives persons[index] of a pass's config. Every pass since each person got a
# folder holds one person, at index 0; a pass before that numbered everyone who could run.
PROFILE = re.compile(r'person-\d+-([0-9a-f]{10})')


def _profile_hashes(people):
    found = set()
    for person in people:
        try:
            found.add(profile_hash(person))
        except HouseholdError:
            continue
    return found


def profiles_to_forget(people, staying):
    """The Chromium profiles in browser_folder() to remove with these people. Each holds the history of the
    people-search pages visited for one person, whose addresses often carry their name, and those sites' cookies.

    A profile is named by a hash of the details its pass gave, not by a folder name, so one made before a person's ZIP,
    phone or mailbox changed carries a hash nobody has today, and no pass opens it again. A profile is therefore kept
    only when its hash is that of someone in `staying` and of none of these people; every other person-<index>-<hash>
    folder goes, a deleted person's profile under their older details included. The tool's utility profile, for the
    pages it renders itself, belongs to no person and stays. A stop that deletes nobody removes nothing."""
    folder = browser_folder()
    if not people or folder.is_symlink() or not folder.is_dir():
        return []
    keep = _profile_hashes(staying) - _profile_hashes(people)
    found = []
    for entry in sorted(folder.iterdir()):
        match = PROFILE.fullmatch(entry.name)
        if match and match.group(1) not in keep and entry.is_dir() and not entry.is_symlink():
            found.append(entry)
    return found
