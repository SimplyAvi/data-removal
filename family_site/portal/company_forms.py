"""The forms waiting in one person's letters folder, and recording one as submitted there.

The letters tool's own forms page and its output say to run its sent, which looks in the tool's default folder.
This reads the person's own folder and runs sent there, through the family launcher, as family.py sent does.
"""

from datetime import datetime, timezone as tz
from pathlib import Path

from django.utils import dateformat, timezone

from family import report, upstream
from family.errors import HouseholdError

from . import hh, jobs


def _state(person):
    """The person's state file, read by its path: FDB_HOME is process-wide, and the site serves several people at once."""
    state = report.load_state(person)
    for key, empty in (('profile', None), ('brokers', {}), ('requests', {})):
        state.setdefault(key, empty)
    return state


def waits_for_signature(person):
    """A relative's requests go with their signed permission, so none is submitted before it is recorded.

    This is run's rule (household.eligible, policy.md section 8). A relative set up from Terminal before signing
    already has form requests drafted in their folder, which setup and run keep back until then.
    """
    return not hh.runs_alone(person) and not person.get('signed_on')


def count(person):
    if waits_for_signature(person):
        return 0
    from fuck_data_brokers import records
    state = _state(person)
    return len(records.forms_waiting(state)) if state['requests'] else 0


def waiting(person):
    """Each form waiting in this person's folder, with what the letters tool's own forms page shows for it."""
    if waits_for_signature(person):
        return []
    state = _state(person)
    if not state['requests']:
        return []
    from fuck_data_brokers import coverage, formcheck, person as tool_person, records, regions, telecom
    profile = state['profile'] or {}
    found = []
    for request in records.forms_waiting(state):
        key = request['broker']
        broker = state['brokers'][key]
        note, hold = formcheck.saved_check(state, request)
        url = formcheck.request_form(state, request)
        phone = (state.get('telecom') or {}).get(key, {}).get('phone', '')
        found.append({
            'ref': request['ref'], 'company': broker.get('name') or key, 'reminder': bool(request.get('reminded')),
            # A broker's reply can name the form, so only a web address becomes a link.
            'url': url if url.lower().startswith(('https://', 'http://')) else '',
            'needs': telecom.form_needs(key), 'guidance': coverage.instructions(key),
            # A held check's note tells the person to run the tool's checkform; the page says it in its own words.
            'note': '' if hold else note, 'hold': hold,
            'details': [] if hold or regions.private_form(broker, key) else _details(tool_person, profile, phone),
            'text': request.get('body', ''),
        })
    found.sort(key=lambda form: (form['company'].casefold(), form['ref']))
    return found


def _details(tool_person, profile, phone):
    """What the tool's forms page offers to copy: the name, the addresses brokers know, the place and the carrier phone."""
    emails = tool_person.lookup_emails(profile) if profile.get('email') else []
    rows = [('Name', profile.get('name', ''))]
    rows += [('Other email' if number else 'Email', address) for number, address in enumerate(emails)]
    rows += [(label, profile.get(key, '')) for key, label in (('city', 'City'), ('region', 'State or region'), ('country', 'Country'))]
    rows.append(('Phone', phone))
    return [(label, value) for label, value in rows if value]


def record(person, ref):
    """Record one waiting form as submitted, in this person's own folder. Returns the company and the local day its answer is due."""
    first = hh.first_name(person['name'])
    if waits_for_signature(person):
        raise HouseholdError('Nothing was recorded. ' + first + "'s signed form is not recorded yet, and nothing is submitted for "
                             + first + ' before it is.')
    form = next((item for item in waiting(person) if item['ref'] == ref), None)
    if form is None:
        raise HouseholdError('That form is no longer waiting for ' + first + '. Nothing was changed.')
    jobs.now(lambda: upstream.run(Path(person['home']), ['sent', ref], [], extra_env=upstream.sender_env(person)))
    due = _state(person)['requests'][ref].get('due_at')
    if not due:
        raise HouseholdError('The letters tool did not record the ' + form['company'] + ' form for ' + first + '.')
    return form['company'], dateformat.format(timezone.localtime(datetime.fromtimestamp(due, tz.utc)), 'Y-m-d')
