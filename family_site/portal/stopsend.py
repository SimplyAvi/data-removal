"""What the site does about one logged unwanted contact.

In this order: a scam-looking contact gets nothing written; a company on the person's broker list gets that broker's
letter now; anyone else gets a stop request by email from the sending mailbox or as a printable letter. Whatever
happens, the contact itself is kept, so the monthly counts include it.
"""

import re
import threading
from datetime import date, timedelta

from family import contacts, report, sender, stop
from family.errors import HouseholdError

from . import hh, mail
from .models import Contact
from .plain import day_words

EMAIL = re.compile(r'^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$')
# A form that mails any address is a way to send mail to strangers, so each person's mailbox is held to a few a day.
REQUESTS_PER_DAY = 5
TAKEN = {'broker_letter', 'email', 'letter', 'broker_form'}
# The 30-day repeat and the daily cap read rows that another post may be writing; one at a time keeps two posts from both passing them.
_ONE_AT_A_TIME = threading.Lock()


def _today():
    from family import household
    return date.fromisoformat(household.today())


def _broker_names(person):
    state = report.load_state(person)
    return state.get('brokers') or {}


def _sender_slug(person):
    with hh.session() as data:
        return hh.sender_of(data, person)['slug']


def _permission_sentence(person):
    owner = person.get('mailbox_owner')
    return sender.sentence(owner, person['mailbox'], bool(person.get('child'))) if owner else ''


def handle(user, person, fields):
    """Keep the contact and do what it calls for. `fields` are the cleaned form values. Returns the saved Contact."""
    with _ONE_AT_A_TIME:
        return _handle(user, person, fields)


def _handle(user, person, fields):
    today = _today()
    contact = Contact(person_slug=person['slug'], kind=fields['kind'], happened_on=fields['happened_on'], company=contacts.clean_line(fields['company']),
                      number=fields['number'], email=fields['email'], postal=fields['postal'], note=fields['note'], created_by=user)
    reasons = contacts.scam_reasons(fields['scam'], contact.company, contact.note)
    contact.scam_reasons = ','.join(reasons)
    if reasons:
        contact.outcome, contact.detail = 'scam', 'Looks like a scam, so nothing was written.'
        contact.save()
        return contact
    try:
        _act(contact, person, today)
    except (HouseholdError, mail.MailError) as problem:
        contact.outcome, contact.detail = 'nothing', 'Nothing went out: ' + str(problem)
    contact.save()
    return contact


def _act(contact, person, today):
    if not (person.get('alone') or person.get('signed_on')):
        raise HouseholdError(person['name'] + ' has not signed the permission yet, so nothing is written for them.')
    broker = contacts.broker_key(contact.company, _broker_names(person))
    if broker and _broker_route(contact, person, broker, today):
        return
    if not stop.permission_current(person):
        contact.outcome = 'waiting'
        contact.detail = 'Waits until ' + person['name'] + ' signs the wider permission, which covers asking companies to stop marketing.'
        return
    earlier = Contact.objects.filter(person_slug=person['slug'], company__iexact=contact.company, outcome__in=TAKEN,
                                     sent_on__gte=today - timedelta(days=contacts.FOLLOW_UP_DAYS)).first()
    if earlier:
        contact.outcome = 'repeat'
        contact.detail = ('They were already asked on ' + day_words(earlier.sent_on) + ', and have until ' + day_words(earlier.follow_up_on)
                          + ' to act. A call after the 10 business days can be reported at donotcall.gov.')
        return
    if contact.email:
        _by_email(contact, person, today)
    elif contact.postal:
        _letter(contact, person, today)
    else:
        contact.outcome = 'nothing'
        contact.detail = 'There is no email or postal address for ' + contact.company + ', so there is nowhere to write. Add one from the next call, text or envelope.'


def _broker_route(contact, person, key, today):
    """True when the broker's own letter settled this contact. False to fall back to the general stop request."""
    sender_slug = _sender_slug(person)
    seen = hh_run(person, 'look', key)
    result = seen.get('result')
    if result == 'already':
        when = day_words(date.fromtimestamp(seen['sent_at'])) if seen.get('sent_at') else ''
        contact.ref = seen.get('ref', '')
        if seen.get('form') == 'waiting':
            contact.outcome = 'broker_form'
            contact.detail = seen['broker'] + ' takes requests only on its own web form. The sheet is waiting on the person\'s forms page.'
        elif seen.get('form') == 'submitted':
            contact.outcome = 'broker_already'
            contact.detail = seen['broker'] + '\'s web form was submitted on ' + (when or 'an earlier day') + '. Its answer is on the history page.'
        elif seen.get('state') == 'bounced':
            contact.outcome = 'nothing'
            contact.detail = 'Nothing went out: the earlier letter to ' + seen['broker'] + ' was refused by its address, so it never arrived. See the history page.'
        elif seen.get('state') in ('id_wall', 'form_blocked'):
            contact.outcome = 'nothing'
            contact.detail = 'Nothing went out: ' + seen['broker'] + ', ' + seen.get('state_words', seen['state']) + '. See the history page.'
        else:
            contact.outcome = 'broker_already'
            contact.detail = seen['broker'] + ' already has this person\'s letter, from ' + (when or 'an earlier day') + '. Its answer is on the history page.'
        return True
    if result == 'not_started':
        raise HouseholdError('The first letters have not started for ' + person['name'] + ', so ' + seen['broker'] + ' is not written to yet.')
    if result == 'busy':
        raise HouseholdError(seen.get('why', 'The letters tool is busy. Try again in a minute.'))
    if result == 'ready_form':
        form = hh_run(person, 'form', key)
        if form.get('result') != 'form':
            return False
        contact.outcome, contact.ref = 'broker_form', form['ref']
        contact.detail = seen['broker'] + ' takes requests only on its own web form. The sheet is on the person\'s forms page.'
        return True
    if result not in ('ready', 'draft'):
        return False
    password = mail.connection_for(sender_slug)[2]
    done = hh_run(person, 'send', key, password)
    if done.get('result') == 'sent':
        contact.outcome, contact.ref, contact.sent_to = 'broker_letter', done['ref'], seen['email']
        contact.sent_on, contact.follow_up_on = today, contacts.follow_up_on(today)
        contact.detail = 'Sent ' + seen['broker'] + '\'s letter to ' + seen['email'] + '.'
        return True
    if done.get('result') == 'bounced':
        raise HouseholdError(seen['broker'] + '\'s address does not exist, so the letter did not go.')
    if done.get('result') == 'form':
        raise HouseholdError(seen['broker'] + '\'s address did not take the letter; its form sheet is on the person\'s forms page.')
    if done.get('result') == 'not_eligible':
        return False
    raise HouseholdError(done.get('why') or 'The letter was written but not sent. Run the weekly send, or try again.')


def hh_run(person, command, key, password=''):
    from family import upstream
    return upstream.stop_letter(person, command, key, password)


def _by_email(contact, person, today):
    if not EMAIL.match(contact.email):
        raise HouseholdError('That does not look like an email address: ' + contacts.clean_line(contact.email, 60))
    sent_today = Contact.objects.filter(person_slug=person['slug'], sent_on=today, outcome='email').count()
    if sent_today >= REQUESTS_PER_DAY:
        raise HouseholdError('Already ' + str(REQUESTS_PER_DAY) + ' stop requests went out today for ' + person['name'] + '. Try again tomorrow.')
    subject = contacts.subject(contact.company)
    body = contacts.request_body(person, contact.company, contact.kind, contact.happened_on.isoformat(), contact.number,
                                 _permission_sentence(person))
    mail.send_as(_sender_slug(person), contact.email, subject, body)
    contact.outcome, contact.sent_to, contact.sent_on, contact.follow_up_on = 'email', contact.email, today, contacts.follow_up_on(today)
    contact.subject, contact.body = subject, body
    contact.detail = 'Emailed ' + contact.email + ' from ' + person['mailbox'] + '.'


def _letter(contact, person, today):
    contact.body = contacts.request_body(person, contact.company, contact.kind, contact.happened_on.isoformat(), contact.number, letter=True)
    contact.subject = contacts.subject(contact.company)
    contact.outcome, contact.sent_on, contact.follow_up_on = 'letter', today, contacts.follow_up_on(today)
    contact.detail = 'A printable letter is ready. Print it, sign it and mail it with an ' + contacts.STAMP + ' stamp.'
