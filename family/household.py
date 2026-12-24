"""The household record: who may be written for, and where their folder is."""

import contextlib
import fcntl
import json
import re
import secrets
import shutil
from datetime import date
from pathlib import Path

from . import paths
from .errors import HouseholdError

EMAIL = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


def today():
    return date.today().isoformat()


def load():
    root = paths.data_root()
    file = root / 'household.json'
    if not file.exists():
        return {'version': 1, 'people': []}, file
    try:
        data = json.loads(file.read_text(encoding='utf-8'))
    except ValueError as problem:
        raise HouseholdError('household.json cannot be read. Nothing was changed.') from problem
    if not isinstance(data, dict) or not isinstance(data.get('people'), list):
        raise HouseholdError('household.json is not a household record. Nothing was changed.')
    data.setdefault('version', 1)
    return data, file


def save(data, file):
    paths.private_file(file, json.dumps(data, indent=1, ensure_ascii=False) + '\n')


@contextlib.contextmanager
def edit():
    """Load the record under one lock, let the caller change it, and save only if it changed.

    The command line and the website both write this file. Loading again under the lock is what keeps a
    signature or relative saved by one from being overwritten by the other, which loaded before it.
    """
    with open(str(paths.private_dir(paths.data_root()) / 'household.lock'), 'a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            data, file = load()
            before = json.dumps(data, sort_keys=True)
            yield data
            if json.dumps(data, sort_keys=True) != before:
                save(data, file)
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def captain(data):
    return next((person for person in data['people'] if person.get('role') == 'captain'), None)


def same_name(first, second):
    return ' '.join(str(first).split()).casefold() == ' '.join(str(second).split()).casefold()


def keep_former_name(person, name):
    """Keep a full name this person no longer has, so Stop and delete can find what was printed or filed under it.

    The Monday run and the people-search pass print the name a person has on the day of each run, and launchd keeps
    every run in the same log files (family/job_logs.py). The passes from before each person had a people-search folder
    keyed records and audit reports by it in the folder they shared (family/ps_state.py). No page shows a former name,
    and it goes with the person.
    """
    if name and not any(same_name(name, other) for other in [person.get('name', '')] + list(person.get('former_names') or [])):
        person.setdefault('former_names', []).append(name)


def names_of(person):
    """Every full name the record knows this person by: today's, then each one a rename replaced."""
    found = []
    # A rename saved before former names were kept left the signed name only in `renamed`.
    for name in [person.get('name')] + list(person.get('former_names') or []) + [(person.get('renamed') or {}).get('was')]:
        if name and str(name).split() and not any(same_name(name, other) for other in found):
            found.append(name)
    return found


def runs_alone(person):
    """The operator and a member on their own mailbox ask for themselves, so each heads a household of their own."""
    return person.get('role') == 'captain' or bool(person.get('self'))


def head_slug(data, person):
    """The slug of the person whose household this person belongs to: themselves when they run alone, else whoever added
    them, and the operator for a relative added from the command line (or whose adder is gone)."""
    if runs_alone(person):
        return person['slug']
    owner = person.get('added_by')
    if owner and any(other['slug'] == owner for other in data['people']):
        return owner
    operator = captain(data)
    return operator['slug'] if operator else ''


def in_household(data, head, name):
    """The person of this household with this full name, or None. A full name is unique within one household only."""
    return next((person for person in data['people'] if head_slug(data, person) == head and same_name(person['name'], name)), None)


def sender_slug(data, person):
    """The slug of the member whose mailbox sends this person's letters.

    Two members may share a full name, so `mailbox_owner` is only the name a relative's letters show, and the sender is
    found by slug. A record saved before `mailbox_owner_slug` existed has its sender in `added_by` when the website added
    it, and the operator otherwise, because the command line adds relatives only to the operator's mailbox.
    """
    if not person.get('mailbox_owner'):
        return person['slug']
    slugs = {other['slug'] for other in data['people']}
    for owner in (person.get('mailbox_owner_slug'), person.get('added_by')):
        if owner and owner in slugs:
            return owner
    operator = captain(data)
    return operator['slug'] if operator else person['slug']


def relatives_sent_by(data, person):
    """The relatives whose letters go from this person's mailbox."""
    return [other for other in data['people']
            if other is not person and other.get('mailbox_owner') and sender_slug(data, other) == person['slug']]


def find(data, name):
    """A person by full name or folder name, for the command line, which acts for every household on this Mac."""
    want = ' '.join(str(name).split()).casefold()
    matches = [person for person in data['people'] if person['name'].casefold() == want or person['slug'] == want]
    if not matches:
        raise HouseholdError('No household member named ' + str(name) + '. "status" lists them.')
    if len(matches) > 1:
        by_folder = [person for person in matches if person['slug'] == want]
        if len(by_folder) == 1:
            return by_folder[0]
        raise HouseholdError('More than one person is named ' + ' '.join(str(name).split()) + '. Use their folder name instead: '
                             + ', '.join(person['slug'] for person in matches) + '.')
    return matches[0]


def may_act(person):
    """Whether anything may run for this person: they asked for themselves or signed, and have not withdrawn."""
    # A paused person's household lost its only account holder. Unlike a withdrawal, signing again does not lift it.
    if person.get('withdrawn') or person.get('paused'):
        return False
    # A permission names the person, so a changed name holds their letters until they sign it again.
    if person.get('renamed'):
        return False
    return bool(person.get('role') == 'captain' or person.get('self') or person.get('signed_on'))


def skip_reason(person):
    """Why nothing runs for this person, in the words the weekly run and send print."""
    if person.get('paused'):
        return 'paused on ' + str(person['paused']) + ' because their member\'s account was removed'
    if person.get('renamed'):
        return 'their name changed on ' + str(person['renamed']['on']) + ' and they have not signed again'
    if person.get('withdrawn'):
        return 'withdrew on ' + str(person['withdrawn'])
    return 'no signed form'


def eligible(data):
    """The operator and a member who set themselves up on their own mailbox run for themselves.
    Everyone else needs a recorded signature. A person who withdrew their permission is skipped until they sign again.

    policy.md section 8 allows use for yourself or a person who asked you to act
    for them. A missing signature means that ask is not on record, so run skips them.
    """
    chosen = []
    operator = captain(data)
    if operator and may_act(operator):
        chosen.append(operator)
    for person in data['people']:
        if person.get('role') != 'captain' and may_act(person):
            chosen.append(person)
    return chosen


def _slug_base(name):
    chars = []
    for character in name.casefold():
        if character.isascii() and character.isalnum():
            chars.append(character)
        elif chars and chars[-1] != '-':
            chars.append('-')
    return ''.join(chars).strip('-')[:40] or 'person'


def slug_for(name, taken):
    base = _slug_base(name)
    slug, number = base, 2
    while slug in taken:
        suffix = '-' + str(number)
        slug = base[:40 - len(suffix)] + suffix
        number += 1
    return slug


# No 0, 1, l or o, so a folder name read aloud or typed from a page is not mistaken.
TAIL_LETTERS = 'abcdefghijkmnpqrstuvwxyz23456789'
TAIL_LENGTH = 4


def slug_with_tail(name, taken):
    """A folder name for someone added on the website: their name and a random ending, always.

    The website shows the folder name in each page's address. slug_for's -2 would appear only when someone else already
    has the name, which would tell a member that another household holds it; an ending every new person gets tells nothing.
    """
    base = _slug_base(name)[:40 - TAIL_LENGTH - 1]
    while True:
        slug = base + '-' + ''.join(secrets.choice(TAIL_LETTERS) for _ in range(TAIL_LENGTH))
        if slug not in taken:
            return slug


def person_home(slug):
    return paths.private_dir(paths.private_dir(paths.data_root() / 'people') / slug)


def check_emails(emails, mailbox, allow_same=False):
    """`allow_same`: the member's own mailbox may also be an address brokers know."""
    cleaned = []
    for raw in emails:
        address = raw.strip()
        if not address:
            continue
        if not EMAIL.fullmatch(address):
            raise HouseholdError('That does not look like an email address: ' + address)
        if address.casefold() in (item.casefold() for item in cleaned):
            continue
        cleaned.append(address)
    if not cleaned:
        raise HouseholdError('Enter at least one email brokers may already know.')
    if not EMAIL.fullmatch(mailbox):
        raise HouseholdError('The mailbox does not look like an email address.')
    if not allow_same and mailbox.casefold() in (item.casefold() for item in cleaned):
        raise HouseholdError('The mailbox has to be different from the emails brokers may know.')
    return cleaned


def add_or_edit(data, *, name, emails, city, state, mailbox, you, child, guardian, smtp_server='', graph_client_id='', private=False, zip_code='', phone='', aliases=None, sender=None, own=False, slug=None, tail=False):
    """`sender` is the member whose mailbox sends for a relative (the operator when left out).
    `own` is a member entering themselves on their own mailbox: nobody signs for them, and they start a household.
    `slug` edits exactly that person. Without it, a relative's name is looked up only in the household they join, so
    another household may hold the same full name. `tail` gives a new person a folder name from slug_with_tail."""
    name = ' '.join(name.split())
    city = ' '.join(city.split())
    state = ' '.join(state.split())
    mailbox = mailbox.strip()
    guardian = ' '.join(guardian.split())
    if not any(character.isalpha() for character in name):
        raise HouseholdError('Enter the full legal name.')
    if not city or not state:
        raise HouseholdError('Enter the city and the state.')
    operator = captain(data)
    owner, owner_slug = '', ''
    if not you:
        if not operator:
            raise HouseholdError('Set yourself up first, then add family members.')
    if not you and not own:
        # The member who adds a relative sends for them, so a relative never has a mailbox of their own.
        private = True
        sender = sender or operator
        mailbox = sender['mailbox']
        owner, owner_slug = sender['name'], sender['slug']
        smtp_server = sender.get('smtp_server', '')
        graph_client_id = sender.get('graph_client_id', '')
    emails = check_emails(emails, mailbox, allow_same=bool(you or own) and not private)
    if child and not guardian:
        raise HouseholdError('A parent or guardian signs for a child. Enter the guardian’s name.')
    if child and you:
        raise HouseholdError('The person running the tool is not entered as a child.')
    if slug is not None:
        existing = next((person for person in data['people'] if person['slug'] == slug), None)
        if existing is None:
            raise HouseholdError('No such person.')
    elif you:
        existing = operator if operator and same_name(operator['name'], name) else None
    elif own:
        existing = None
    else:
        existing = in_household(data, head_slug(data, sender), name)
        if existing is not None and runs_alone(existing):
            raise HouseholdError(existing['name'] + ' runs this household. Enter the relative’s own full legal name.')
    if you and operator and existing is not operator:
        raise HouseholdError('A captain is already set up: ' + operator['name'] + '.')
    if not you and not operator and not existing:
        raise HouseholdError('Set yourself up first, then add family members.')
    place = place_for_state(state)
    if existing:
        person = existing
        person.update(name=name, emails=emails, city=city, state=state, place=place, mailbox=mailbox,
                      mailbox_owner=owner, mailbox_owner_slug=owner_slug, mailbox_private=bool(private), smtp_server=smtp_server,
                      graph_client_id=graph_client_id, child=bool(child), guardian=guardian if child else '')
        person['self'] = bool(own)
        _set_people_search(person, zip_code, phone, aliases)
        if you:
            person['role'] = 'captain'
    else:
        taken = {person['slug'] for person in data['people']}
        slug = slug_with_tail(name, taken) if tail else slug_for(name, taken)
        person = {
            'slug': slug, 'name': name, 'emails': emails, 'city': city, 'state': state, 'place': place,
            'mailbox': mailbox, 'mailbox_owner': owner, 'mailbox_owner_slug': owner_slug, 'mailbox_private': bool(private), 'smtp_server': smtp_server,
            'graph_client_id': graph_client_id, 'role': 'captain' if you else 'member', 'child': bool(child),
            'guardian': guardian if child else '', 'self': bool(own), 'signed_on': None, 'signed_file': None,
            'checklist': {}, 'added': today(),
        }
        data['people'].append(person)
        _set_people_search(person, zip_code, phone, aliases)
    person['home'] = str(person_home(person['slug']))
    person['updated'] = today()
    return person


def _set_people_search(person, zip_code, phone, aliases):
    """Details only the people-search tool uses. An empty value keeps what is already saved."""
    if zip_code:
        person['zip'] = zip_code
    if phone:
        person['phone'] = phone
    if aliases is not None:
        person['aliases'] = [' '.join(item.split()) for item in aliases if item.strip()]


def place_for_state(state_name):
    from fuck_data_brokers import coverage, laws
    code = coverage.state_code(state_name)
    if not code:
        raise HouseholdError('Enter a US state or DC, such as California or CA.')
    key = coverage.STATES[code]
    if key in laws.US_PLACES:
        return key
    return 'us_other'


def record_signature(person, source, when=None, wording=1):
    """`wording` is the permission number the signed paper shows; the default is the earlier, brokers-only one."""
    source = Path(source)
    if not source.is_file() or source.is_symlink():
        raise HouseholdError('Give the path of the signed scan, a real file.')
    when = when or today()
    folder = paths.private_dir(Path(person['home']) / 'authorization')
    suffix = source.suffix.lower() if source.suffix else '.bin'
    if not re.fullmatch(r'\.[a-z0-9]{1,8}', suffix):
        suffix = '.bin'
    target = folder / ('signed-' + when + suffix)
    number = 2
    while target.exists():
        target = folder / ('signed-' + when + '-' + str(number) + suffix)
        number += 1
    shutil.copyfile(source, target)
    target.chmod(0o600)
    person.pop('withdrawn', None)
    # A rename saved before former names were kept has its earlier name only here.
    keep_former_name(person, (person.pop('renamed', None) or {}).get('was'))
    person['signed_on'] = when
    person['signed_file'] = str(target)
    person['signed_scope'] = wording
    return target


def mailbox_line(data):
    operator = captain(data)
    whose = operator['mailbox'] if operator else 'the member who runs the tool'
    return ('Mailbox: ' + whose + ' sends for the people the operator added, at any provider. A member who adds relatives sends for them from their own mailbox. '
            'Each relative’s letter says so, with their signed permission.')


def status_lines(data):
    if not data['people']:
        return ['No one is set up yet. Run: python3 family.py setup']
    rows = [mailbox_line(data), '']
    for person in data['people']:
        signed = 'signed ' + person['signed_on'] if person.get('signed_on') else ('runs for themselves' if person.get('self') else 'form waiting')
        role = 'you' if person.get('role') == 'captain' else ('child' if person.get('child') else 'family')
        rows.append(person['name'] + ' (' + role + ', ' + signed + ')')
        rows.append('  ' + person.get('city', '') + ', ' + person.get('state', ''))
        sent_by = person.get('mailbox_owner')
        rows.append('  mailbox ' + person.get('mailbox', '') + (' (sent by ' + sent_by + ')' if sent_by else ''))
        rows.append('  emails brokers may know: ' + ', '.join(person.get('emails') or []))
        if person.get('child'):
            rows.append('  guardian ' + person.get('guardian', ''))
    return rows
