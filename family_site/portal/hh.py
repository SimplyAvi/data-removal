"""The only way the site touches household.json: through family/household.py, under one lock."""

from family import checklist, form as family_form, household, ps_config, stop, upstream
from family.errors import HouseholdError

__all__ = ['HouseholdError', 'Taken', 'TAKEN', 'session', 'add_relative', 'add_self', 'agent_for', 'runs_alone', 'sender_of', 'form_body', 'first_name', 'person_by_slug']


session = household.edit

# One wording for every refusal that would tell a stranger a name or address exists elsewhere (see refusals.py).
TAKEN = 'That could not be used. Check the spelling, or add a middle initial or a different address, then try again.'


class Taken(HouseholdError):
    """A name or address that is already held by someone else. Its text never says which."""

    def __init__(self):
        super().__init__(TAKEN)


def first_name(name):
    parts = str(name).split()
    return parts[0] if parts else 'there'


def person_by_slug(data, slug):
    return next((person for person in data['people'] if person['slug'] == slug), None)


def runs_alone(person):
    """The operator and a member on their own mailbox ask for themselves, so nobody signs for them."""
    return person.get('role') == 'captain' or bool(person.get('self'))


def agent_for(data, person):
    """The member named as the agent on the form. A relative added from the command line has the operator."""
    agent = person_by_slug(data, person.get('added_by', '')) if person.get('added_by') else None
    return agent or household.captain(data)


def sender_of(data, person):
    """Whose mailbox sends this person's letters: the member who added them, or the person themselves."""
    if not person.get('mailbox_owner'):
        return person
    return next((other for other in data['people'] if other['name'] == person['mailbox_owner']), None) or household.captain(data)


def add_relative(data, added_by, *, name, emails, city, state, approval_email, zip_code='', phone='', aliases=None, child=False, guardian=''):
    """Add or update a relative through household.add_or_edit. They stay unsigned, so nothing runs for them."""
    zip_code = ps_config.clean_zip(zip_code) if zip_code.strip() else ''
    phone = ps_config.clean_phone(phone) if phone.strip() else ''
    if not household.EMAIL.fullmatch(approval_email.strip()):
        raise HouseholdError('Enter the email address that gets the approval link.')
    operator = household.captain(data)
    if not operator:
        raise HouseholdError('The operator has not been set up yet. Run: python3 family.py setup --you')
    existing = next((p for p in data['people'] if p['name'].casefold() == ' '.join(name.split()).casefold()), None)
    if existing and existing.get('role') == 'captain':
        raise Taken()
    if existing and added_by['role'] != 'captain' and existing.get('added_by') != added_by['slug']:
        raise Taken()
    person = household.add_or_edit(
        data, name=name, emails=emails, city=city, state=state, mailbox='', you=False, child=child, guardian=guardian,
        zip_code=zip_code, phone=phone, aliases=aliases, sender=added_by)
    person['added_by'] = added_by['slug']
    person['approval_email'] = approval_email.strip()
    return person


def add_self(data, invited_by, *, name, emails, city, state, mailbox, smtp_server='', private=False, **extra):
    """A member's own details and mailbox. They are a new record: a name already in the household is never taken over."""
    wanted = ' '.join(name.split()).casefold()
    if any(person['name'].casefold() == wanted or person['slug'] == household.slug_for(name, set()) for person in data['people']):
        raise Taken()
    if upstream.provider(mailbox) == 'other' and not smtp_server.strip():
        raise HouseholdError('Enter the sending server for ' + mailbox + ', such as smtp.example.com.')
    if upstream.provider(mailbox) == 'graph':
        raise HouseholdError('Outlook.com, Hotmail and Live cannot send for a member yet. Use another mailbox, such as Gmail, Yahoo, iCloud or AOL.')
    person = household.add_or_edit(data, name=name, emails=emails, city=city, state=state, mailbox=mailbox, you=False,
                                   child=False, guardian='', smtp_server=smtp_server, private=private, own=True, **extra)
    person['added_by'] = (invited_by or household.captain(data))['slug']
    return person


def form_body(data, person):
    """The text of family/form.py with the member named as agent, without the page wrapper."""
    page = family_form.render(person, agent_for(data, person))
    return page.split('<body>', 1)[1].rsplit('</body>', 1)[0]


def _rename(data, person, new_name):
    """Give a person a new full legal name. Their slug and folder stay, so everything saved for them stays with them.

    A relative who had signed is held until they sign again, because the permission they signed names them.
    """
    new_name = ' '.join(new_name.split())
    if not any(character.isalpha() for character in new_name):
        raise HouseholdError('Enter the full legal name.')
    if new_name == person['name']:
        return
    if any(other is not person and other['name'].casefold() == new_name.casefold() for other in data['people']):
        raise HouseholdError('Someone with that name is already in the household.')
    old_name = person['name']
    person['name'] = new_name
    # A relative's letters are sent from a member's mailbox, found by that member's name.
    for other in data['people']:
        if other.get('mailbox_owner') == old_name:
            other['mailbox_owner'] = new_name
    if person.get('signed_on') and not runs_alone(person):
        person['renamed'] = {'was': (person.get('renamed') or {}).get('was', old_name), 'on': household.today()}


def edit_person(data, slug, *, city, state, emails, zip_code='', phone='', aliases=None, approval_email=None, guardian=None, name=None):
    """Fix a person's name, place, emails or other names. Returns the person."""
    person = person_by_slug(data, slug)
    if person is None:
        raise HouseholdError('No such person.')
    if name is not None:
        _rename(data, person, name)
    captain = person.get('role') == 'captain'
    keep = dict(zip_code=ps_config.clean_zip(zip_code) if zip_code.strip() else '',
                phone=ps_config.clean_phone(phone) if phone.strip() else '', aliases=aliases)
    own = bool(person.get('self'))
    sender = None if captain or own else sender_of(data, person)
    # An empty value keeps what is saved, so a cleared ZIP or phone is written straight to the record afterwards.
    updated = household.add_or_edit(
        data, name=person['name'], emails=emails, city=city, state=state, mailbox=person['mailbox'], you=captain,
        child=bool(person.get('child')), guardian=person.get('guardian', '') if guardian is None else guardian,
        smtp_server=person.get('smtp_server', ''), graph_client_id=person.get('graph_client_id', ''),
        private=bool(person.get('mailbox_private')), sender=sender, own=own, **keep)
    if not zip_code.strip():
        updated.pop('zip', None)
    if not phone.strip():
        updated.pop('phone', None)
    if not captain and not own and approval_email is not None and household.EMAIL.fullmatch(approval_email.strip()):
        updated['approval_email'] = approval_email.strip()
    return updated


def set_phone_profile(data, slug, *, carrier, phone_os, landline, mail_for):
    """What decides which stop steps apply. An unknown phone shows both the iPhone and Android steps; an unknown carrier shows no carrier-specific step."""
    person = person_by_slug(data, slug)
    if person is None:
        raise HouseholdError('No such person.')
    if carrier and carrier not in stop.CARRIERS:
        raise HouseholdError('Choose a carrier from the list.')
    if phone_os and phone_os not in stop.OSES:
        raise HouseholdError('Choose iPhone or Android.')
    if mail_for not in stop.MAIL_FOR:
        raise HouseholdError('Choose who the mail is for.')
    person.update(carrier=carrier, phone_os=phone_os, landline=bool(landline), mail_for=mail_for)
    return person


def mark_step(data, slug, step_id, done):
    """Record a step done today, or clear it, in the same checklist the terminal command writes."""
    person = person_by_slug(data, slug)
    if person is None:
        raise HouseholdError('No such person.')
    checklist.mark(person, step_id, done, household.today())
    return person


def add_aliases(data, slug, names):
    """Add other names the person was listed under, keeping the saved ones and never their own name."""
    person = person_by_slug(data, slug)
    if person is None:
        raise HouseholdError('No such person.')
    merged = list(person.get('aliases') or [])
    for item in names:
        if item.casefold() not in (existing.casefold() for existing in merged) and item.casefold() != person['name'].casefold():
            merged.append(item)
    return edit_person(data, slug, city=person['city'], state=person['state'], emails=list(person['emails']),
                       zip_code=person.get('zip', ''), phone=person.get('phone', ''), aliases=merged)


PAST_ADDRESSES = 30


def set_past_addresses(data, slug, addresses):
    """Addresses the person lived at, as the brokers list them. Removal requests can name every one."""
    person = person_by_slug(data, slug)
    if person is None:
        raise HouseholdError('No such person.')
    kept = []
    for item in addresses:
        item = ' '.join(item.split())[:200]
        if item and item.casefold() not in (existing.casefold() for existing in kept):
            kept.append(item)
    if len(kept) > PAST_ADDRESSES:
        raise HouseholdError('Keep at most ' + str(PAST_ADDRESSES) + ' past addresses.')
    if kept:
        person['past_addresses'] = kept
    else:
        person.pop('past_addresses', None)
    return person
