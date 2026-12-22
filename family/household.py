"""The household record: who may be written for, and where their folder is."""

import json
import re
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


def captain(data):
    return next((person for person in data['people'] if person.get('role') == 'captain'), None)


def find(data, name):
    want = ' '.join(str(name).split()).casefold()
    matches = [person for person in data['people'] if person['name'].casefold() == want or person['slug'] == want]
    if not matches:
        raise HouseholdError('No household member named ' + str(name) + '. "status" lists them.')
    if len(matches) > 1:
        raise HouseholdError('More than one person matches ' + str(name) + '. Use the full name.')
    return matches[0]


def eligible(data):
    """The operator runs for themselves. Everyone else needs a recorded signature.

    policy.md section 8 allows use for yourself or a person who asked you to act
    for them. A missing signature means that ask is not on record, so run skips them.
    """
    chosen = []
    operator = captain(data)
    if operator:
        chosen.append(operator)
    for person in data['people']:
        if person.get('role') == 'captain':
            continue
        if person.get('signed_on'):
            chosen.append(person)
    return chosen


def slug_for(name, taken):
    chars = []
    for character in name.casefold():
        if character.isascii() and character.isalnum():
            chars.append(character)
        elif chars and chars[-1] != '-':
            chars.append('-')
    base = ''.join(chars).strip('-')[:40] or 'person'
    slug, number = base, 2
    while slug in taken:
        suffix = '-' + str(number)
        slug = base[:40 - len(suffix)] + suffix
        number += 1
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


def add_or_edit(data, *, name, emails, city, state, mailbox, you, child, guardian, smtp_server='', graph_client_id='', private=False, zip_code='', phone='', aliases=None):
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
    owner = ''
    if not you:
        private = True
        if not operator:
            raise HouseholdError('Set yourself up first, then add family members.')
        # The member who runs the tool sends for every relative, so a relative never has a mailbox of their own.
        mailbox = operator['mailbox']
        owner = operator['name']
        smtp_server = operator.get('smtp_server', '')
        graph_client_id = operator.get('graph_client_id', '')
    emails = check_emails(emails, mailbox, allow_same=bool(you) and not private)
    if child and not guardian:
        raise HouseholdError('A parent or guardian signs for a child. Enter the guardian’s name.')
    if child and you:
        raise HouseholdError('The person running the tool is not entered as a child.')
    existing = next((person for person in data['people'] if person['name'].casefold() == name.casefold()), None)
    if you and operator and (not existing or existing.get('role') != 'captain'):
        raise HouseholdError('A captain is already set up: ' + operator['name'] + '.')
    if not you and not operator and not existing:
        raise HouseholdError('Set yourself up first, then add family members.')
    place = place_for_state(state)
    if existing:
        person = existing
        person.update(name=name, emails=emails, city=city, state=state, place=place, mailbox=mailbox,
                      mailbox_owner=owner, mailbox_private=bool(private), smtp_server=smtp_server, graph_client_id=graph_client_id,
                      child=bool(child), guardian=guardian if child else '')
        _set_people_search(person, zip_code, phone, aliases)
        if you:
            person['role'] = 'captain'
    else:
        slug = slug_for(name, {person['slug'] for person in data['people']})
        person = {
            'slug': slug, 'name': name, 'emails': emails, 'city': city, 'state': state, 'place': place,
            'mailbox': mailbox, 'mailbox_owner': owner, 'mailbox_private': bool(private), 'smtp_server': smtp_server,
            'graph_client_id': graph_client_id, 'role': 'captain' if you else 'member', 'child': bool(child),
            'guardian': guardian if child else '', 'signed_on': None, 'signed_file': None,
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


def record_signature(person, source, when=None):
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
    person['signed_on'] = when
    person['signed_file'] = str(target)
    return target


def mailbox_line(data):
    operator = captain(data)
    whose = operator['mailbox'] if operator else 'the member who runs the tool'
    return 'Mailbox: ' + whose + ' sends for everyone, at any provider. Each relative’s letter says so, with their signed permission.'


def status_lines(data):
    if not data['people']:
        return ['No one is set up yet. Run: python3 family.py setup']
    rows = [mailbox_line(data), '']
    for person in data['people']:
        signed = 'signed ' + person['signed_on'] if person.get('signed_on') else 'form waiting'
        role = 'you' if person.get('role') == 'captain' else ('child' if person.get('child') else 'family')
        rows.append(person['name'] + ' (' + role + ', ' + signed + ')')
        rows.append('  ' + person.get('city', '') + ', ' + person.get('state', ''))
        sent_by = person.get('mailbox_owner')
        rows.append('  mailbox ' + person.get('mailbox', '') + (' (sent by ' + sent_by + ')' if sent_by else ''))
        rows.append('  emails brokers may know: ' + ', '.join(person.get('emails') or []))
        if person.get('child'):
            rows.append('  guardian ' + person.get('guardian', ''))
    return rows
