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


def forget(people, nobody_left):
    """Take every record that may be one of these people's out of the copy split() set aside: a "Site|First Last" record
    under their first and last name, a bare "Site" record, which the tool gave whoever its config listed first, and any
    record stamped with their fingerprint, unless the stamp names someone else. No pass reads that copy, so a namesake
    or first person whose copy goes too loses nothing in use. With nobody left, the file goes."""
    source = set_aside_file()
    if not source.is_file():
        return
    if nobody_left:
        source.unlink()
        return
    labels, prints = set(), set()
    for person in people:
        try:
            labels.add(label(person))
            prints.add(fingerprint(person))
        except HouseholdError:
            continue

    def theirs(key, record):
        stamp = record.get('fp') if isinstance(record, dict) else None
        if stamp:
            return stamp in prints
        return '|' not in key or key.split('|', 1)[1] in labels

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
