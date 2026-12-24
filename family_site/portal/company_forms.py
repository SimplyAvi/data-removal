"""The forms waiting in one person's letters folder, and recording one as submitted, demanding ID or not working there.

The letters tool's own forms page and its output say to run its sent, noid and formproblem, which look in the tool's
default folder. This reads the person's own folder and runs them there, through the family launcher, as family.py sent does.
"""

from datetime import datetime, timezone as tz
from pathlib import Path

from django.utils import dateformat, timezone
from django.utils.html import conditional_escape, urlize
from django.utils.safestring import mark_safe

from family import report, upstream
from family.errors import HouseholdError

from . import companies, hh, jobs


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
            'ref': request['ref'], 'company': broker.get('name') or key, 'card': companies.for_broker(state, key), 'reminder': bool(request.get('reminded')),
            # A broker's reply can name the form, so only a web address becomes a link.
            'url': url if url.lower().startswith(('https://', 'http://')) else '',
            'needs': telecom.form_needs(key), 'guidance': coverage.instructions(key),
            # A held check's note tells the person to run the tool's checkform; the page says it in its own words.
            'note': '' if hold else note, 'hold': hold,
            'details': [] if hold or regions.private_form(broker, key) else _details(tool_person, profile, phone),
            'text': request.get('body', ''), 'why': _why(request, broker),
        })
    found.sort(key=lambda form: (form['company'].casefold(), form['ref']))
    return found


def _why(request, broker):
    """Why this form waits, as far as the folder shows: 'only_form' for a company with no email address, 'asked' for one
    that answered a letter by asking for its form, and '' when the folder does not say.

    A letter went when the request has a send time and the company an email address: the letters tool's noid uses the
    same test to answer by letter. The no-email test comes first, because a form reminder carries the send time of the
    form it follows. A bounced letter also moves a request to the company's form, so a bounce gets no claim.
    """
    if not broker.get('email'):
        return 'only_form'
    if request.get('sent_at') and not request.get('bounced_to'):
        return 'asked'
    return ''


def _details(tool_person, profile, phone):
    """What the tool's forms page offers to copy: the name, the addresses brokers know, the place and the carrier phone."""
    emails = tool_person.lookup_emails(profile) if profile.get('email') else []
    rows = [('Name', profile.get('name', ''))]
    rows += [('Other email' if number else 'Email', address) for number, address in enumerate(emails)]
    rows += [(label, profile.get(key, '')) for key, label in (('city', 'City'), ('region', 'State or region'), ('country', 'Country'))]
    rows.append(('Phone', phone))
    return [(label, value) for label, value in rows if value]


def _run_on_waiting_form(person, ref, argv):
    """Run one letters-tool command on a form still waiting for this person, in their own folder. Returns the form."""
    first = hh.first_name(person['name'])
    if waits_for_signature(person):
        raise HouseholdError('Nothing was recorded. ' + first + "'s signed form is not recorded yet, and nothing is submitted for "
                             + first + ' before it is.')
    form = next((item for item in waiting(person) if item['ref'] == ref), None)
    if form is None:
        raise HouseholdError('That form is no longer waiting for ' + first + '. Nothing was changed.')
    jobs.now(lambda: upstream.run(Path(person['home']), argv, [], extra_env=upstream.sender_env(person)))
    return form


def record(person, ref):
    """Record one waiting form as submitted, in this person's own folder. Returns the company and the local day its answer is due."""
    form = _run_on_waiting_form(person, ref, ['sent', ref])
    due = _state(person)['requests'][ref].get('due_at')
    if not due:
        raise HouseholdError('The letters tool did not record the ' + form['company'] + ' form for ' + hh.first_name(person['name']) + '.')
    return form['company'], dateformat.format(timezone.localtime(datetime.fromtimestamp(due, tz.utc)), 'Y-m-d')


# What each button runs: the letters tool's noid, or its formproblem with the reason for a form or confirmation link
# that fails. Its other reasons, declining extra details and resuming a form on hold, have no button.
PROBLEMS = {
    'id': (lambda ref: ['noid', ref], 'demands ID', 'declines to send ID'),
    'broken': (lambda ref: ['formproblem', ref, 'broken'], 'does not work', 'says their form does not work'),
}


def mark(person, ref, problem):
    """Mark one waiting form as demanding ID or not working, in this person's own folder. Returns what to tell the person.

    The tool decides what follows from the company's record, so the site reads the outcome back from the folder:
    a refusal to complain about, a request on hold, or a letter written that waits to be sent. A refusal's message
    comes back as HTML, with the regulator's web and email addresses as links.
    """
    if problem not in PROBLEMS:
        raise HouseholdError('Choose It demands ID or It does not work. Nothing was changed.')
    command, what, letter = PROBLEMS[problem]
    form = _run_on_waiting_form(person, ref, command(ref))
    first, company = hh.first_name(person['name']), form['company']
    state = _state(person)
    request = state['requests'][ref]
    from fuck_data_brokers import laws, records, tracker
    if records.form_waiting(request):
        raise HouseholdError('The letters tool did not record the ' + company + ' form for ' + first + '.')
    said = 'Recorded that the ' + company + ' form ' + what + ' for ' + first + '. '
    if request['state'] == 'id_wall':
        regulator, how = laws.REGULATOR[request['law']]
        complaint = 'A complaint can go to ' + regulator + '. ' + how if regulator else how
        # The letters tool's noid counts it a refusal by the same bounce test.
        why = (first + "'s letter to " + company + ' bounced, so no letter can go to them and this counts as a refusal. '
               if tracker.address_bounced(request, state['brokers'][request['broker']]) else
               company + ' takes requests only through that form, so this counts as a refusal. ')
        # Only the complaint is linked, so a company named like a web address stays text. urlize escapes all it
        # does not link, which is what makes marking its result safe.
        return conditional_escape(said + why) + mark_safe(urlize(complaint, autoescape=True))
    if request['state'] == 'form_blocked':
        return (said + 'The request is on hold, because there is no email thread with ' + company + ' to follow up on. '
                'Look on ' + company + "'s privacy page for another way to ask.")
    if any(item['ref'] == ref for item in records.unsent(state)):
        return said + 'A letter to ' + company + ' that ' + letter + ' is written and waits to be sent.'
    return said
