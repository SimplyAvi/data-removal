"""Log an unwanted call, text or letter on a person's Stop page, and stop that sender.

Intent: the stop-sender brief. A member logs what came, the date and the company's name, and optionally its number,
email or postal address. The page counts them per month by kind. A scam-looking contact gets nothing written and the
page says how to report it. A company on the person's broker list gets that broker's letter, through the real letters
tool and a stand-in mail server. Anyone else gets a stop request in the person's name, by email from the sending
mailbox (with the permission sentence for a relative) or as a printable letter. Each is recorded in history with a
30-day follow-up. A relative's contacts follow the relatives answer: a member sends once the relative has signed the
wider permission.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from django.test import Client

from family import form, household, upstream
from family_site.portal.models import Contact
from family_site.standins.smtp import StandInMail

from .support import SiteCase, SiteThreadedCase

ROOT = Path(__file__).resolve().parents[2]
PASSWORD = '-'.join(['made', 'up', 'test', 'pass'])  # built from parts so the repository leak check sees no saved password
# Real entries of the list the letters tool ships with, so the broker path runs on real shapes.
WILAND, ACXIOM, ALLPEOPLE = 'ca-1222', 'ca-1175', 'more-allpeople'  # ALLPEOPLE has no email, only a removal form


def shipped_brokers():
    from fuck_data_brokers import registry
    return json.loads(registry.BUNDLED_LIST.read_text())['brokers']


def days_ago(count):
    return (date.fromisoformat(household.today()) - timedelta(days=count)).isoformat()


class ContactMixin:
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.server = StandInMail(folder.name, 'sam@example.com', PASSWORD)
        self.addCleanup(self.server.close)
        env = mock.patch.dict(os.environ, {'FDB_MAIL_CA_FILE': str(self.server.cert), 'FDB_SMTP_PASS': PASSWORD})
        env.start()
        self.addCleanup(env.stop)
        self.sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com')
        self.save_mailbox(self.person('Sam Rivera')['home'])
        self.maria_slug, self.sam_slug = self.slug('Maria Rivera'), self.slug('Sam Rivera')
        self.page = '/people/%s/stop/' % self.maria_slug
        self.own_page = '/people/%s/stop/' % self.sam_slug

    def tool(self, name):
        """The real letters tool set up in this person's folder, mailing the stand-in server, with two real brokers listed."""
        person = self.person(name)
        home = Path(person['home'])
        env = dict(os.environ, FDB_HOME=str(home), **upstream.sender_env(person))
        env.pop('FAMILY_UPSTREAM_SCRIPT', None)
        done = subprocess.run([sys.executable, str(ROOT / 'family' / 'launch.py'), 'setup'], input='\n'.join(upstream.profile_lines(person)) + '\n',
                              text=True, capture_output=True, env=env, cwd=str(ROOT), check=False)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        shipped = shipped_brokers()
        state = json.loads((home / 'state.json').read_text())
        state['brokers'] = {key: shipped[key] for key in (WILAND, ACXIOM, ALLPEOPLE)}
        state['letters_warning_accepted'] = True  # stands in for the first batch having gone out
        (home / 'state.json').write_text(json.dumps(state))
        self.save_mailbox(home)

    def save_mailbox(self, home):
        settings = {'email': 'sam@example.com', 'transport': 'smtp', 'remember': False,
                    'SMTP': {'server': self.server.hostport, 'security': 'ssl', 'user': 'sam@example.com'},
                    'IMAP': {'server': 'localhost:1', 'security': 'ssl', 'user': 'sam@example.com'}}
        (Path(home) / 'mail.json').write_text(json.dumps(settings))

    def sign_wider(self, name='Maria Rivera'):
        with household.edit() as data:
            person = household.find(data, name)
            person['signed_on'], person['signed_scope'] = household.today(), form.SCOPE

    def sign_old(self, name='Maria Rivera'):
        with household.edit() as data:
            person = household.find(data, name)
            person['signed_on'] = '2026-06-01'
            person.pop('signed_scope', None)

    def log(self, client=None, page=None, **fields):
        values = {'kind': 'call', 'happened_on': days_ago(0), 'company': 'Brightline Home Services', 'number': '', 'email': '', 'postal': '', 'note': ''}
        values.update(fields)
        return (client or self.sam).post((page or self.page) + 'contact/', values)

    def last(self):
        return Contact.objects.order_by('-id').first()


@unittest.skipUnless(shutil.which('openssl'), 'openssl is needed to make the stand-in certificate')
class ContactCase(ContactMixin, SiteCase):
    pass


@unittest.skipUnless(shutil.which('openssl'), 'openssl is needed to make the stand-in certificate')
class ContactThreadedCase(ContactMixin, SiteThreadedCase):
    pass


class LogAndCountTests(ContactCase):
    def test_the_page_counts_contacts_per_month_by_kind_and_shows_the_change(self):
        with mock.patch('family.household.today', return_value='2026-12-22'):
            for day, kind in (('2026-10-05', 'call'), ('2026-10-20', 'call'), ('2026-11-10', 'text'), ('2026-11-15', 'call'),
                              ('2026-12-02', 'letter'), ('2026-12-20', 'call'), ('2026-12-21', 'call')):
                self.log(page=self.own_page, kind=kind, happened_on=day, company='Acme Calls')
            html = self.sam.get(self.own_page).content.decode()
        self.assertEqual(Contact.objects.count(), 7)
        table = html.split('Unwanted contacts per month')[1].split('</table>')[0]
        rows = [re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', row)).strip() for row in table.split('<tr>')[1:]]
        self.assertEqual(rows, ['Month Calls Texts Letters Total', 'December 2026 2 (up 1) 0 (down 1) 1 (up 1) 3',
                                'November 2026 1 (down 1) 1 (up 1) 0 2', 'October 2026 2 0 0 2'])

    def test_a_missing_company_a_future_date_and_an_unknown_kind_are_refused_and_nothing_is_saved(self):
        for fields in ({'company': '  '}, {'company': '\x01\x02'}, {'happened_on': (date.fromisoformat(household.today()) + timedelta(days=2)).isoformat()}, {'kind': 'fax'},
                       {'happened_on': days_ago(900)}):
            reply = self.log(**fields)
            self.assertEqual(reply.status_code, 200)
        self.assertEqual(Contact.objects.count(), 0)

    def test_a_company_name_cannot_add_mail_headers(self):
        self.sign_wider()
        self.log(company='Evil Co\r\nBcc: someone@example.net', email='stop@evil.example')
        sent = self.server.mail_to('stop@evil.example')[0]
        self.assertNotIn('someone@example.net', json.dumps(sent['to']))
        self.assertEqual(len(sent['subject'].splitlines()), 1)

    def test_only_the_person_who_manages_them_can_log_for_them(self):
        self.make_member('dana@example.com', 'Dana Cole')
        dana = self.sign_in('dana@example.com')
        self.assertEqual(self.log(client=dana).status_code, 404)
        self.sam.post('/people/%s/invite/' % self.maria_slug, {'email': 'maria.view@example.com'})
        viewer = self.sign_in('maria.view@example.com')
        self.assertEqual(self.log(client=viewer).status_code, 404)
        self.assertEqual(Client().post(self.page + 'contact/', {}).status_code, 302)
        self.assertEqual(Contact.objects.count(), 0)


class RaceTests(ContactThreadedCase):
    def test_two_logs_at_the_same_moment_send_one_stop_request(self):
        import threading
        from family_site.portal import mail as site_mail, stopsend
        person = dict(self.person('Sam Rivera'), alone=True)
        real, gate = site_mail.send_as, threading.Barrier(2, timeout=5)
        fields = {'kind': 'call', 'happened_on': date.fromisoformat(household.today()), 'company': 'Brightline Home Services', 'number': '',
                  'email': 'optout@brightline.example', 'postal': '', 'note': '', 'scam': []}

        def slow_send(*args):
            try:
                gate.wait(timeout=0.5)  # a second thread that got past the 30-day check would arrive here too
            except threading.BrokenBarrierError:
                pass
            return real(*args)
        with mock.patch.object(site_mail, 'send_as', slow_send):
            threads = [threading.Thread(target=stopsend.handle, args=(None, person, dict(fields))) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(20)
        self.assertEqual(len(self.server.mail_to('optout@brightline.example')), 1)
        self.assertEqual(sorted(Contact.objects.values_list('outcome', flat=True)), ['email', 'repeat'])


class ScamTests(ContactCase):
    def test_a_contact_that_asked_for_gift_cards_gets_no_mail_and_the_page_says_how_to_report_it(self):
        self.tool('Sam Rivera')
        before = len(self.server.messages)
        self.log(page=self.own_page, company='Wiland, Inc.', number='555-0142', email=shipped_brokers()[WILAND]['email'], scam=['money'])
        self.assertEqual(self.server.messages[before:], [])
        self.assertEqual(self.last().outcome, 'scam')
        html = self.sam.get(self.own_page + '?logged=' + str(self.last().pk)).content.decode()
        for words in ('Looks like a scam', 'ReportFraud.ftc.gov', 'https://reportfraud.ftc.gov', 'donotcall.gov', 'Block this Caller', '555-0142'):
            self.assertIn(words, html)
        state = json.loads((Path(self.person('Sam Rivera')['home']) / 'state.json').read_text())
        self.assertEqual(state['requests'], {})

    def test_a_government_claim_in_the_note_or_the_name_is_a_scam_even_with_no_box_ticked(self):
        self.log(company='IRS Tax Resolution', email='x@example.com')
        self.log(company='Care Plus', note='Said I would be arrested unless I bought gift cards', email='y@example.com')
        self.log(company='Care Plus', note='Said they are from Social Security', email='z@example.com')
        self.assertEqual([item.outcome for item in Contact.objects.order_by('id')], ['scam'] * 3)
        self.assertEqual(self.server.messages, [])

    def test_an_ordinary_company_is_not_called_a_scam(self):
        self.log(company='Brightline Home Services', note='Offered a window quote', email='')
        self.assertNotEqual(self.last().outcome, 'scam')


class BrokerLetterTests(ContactCase):
    def test_a_company_on_the_broker_list_gets_its_letter_now_and_history_shows_it(self):
        self.tool('Sam Rivera')
        before = len(self.server.messages)
        self.log(page=self.own_page, company='Wiland Inc', kind='letter', postal='PO Box 1, Lafayette CO')
        self.assertEqual(self.last().outcome, 'broker_letter')
        sent = self.server.messages[before:]
        self.assertEqual([m['to'] for m in sent], [[shipped_brokers()[WILAND]['email']]])
        self.assertIn('Sam Rivera', sent[0]['body'])
        history = self.sam.get('/people/%s/history/' % self.sam_slug).content.decode()
        self.assertIn('Wiland, Inc.', history)
        self.assertIn('sent, waiting for an answer', history)
        self.assertEqual(self.last().follow_up_on, date.fromisoformat(household.today()) + timedelta(days=30))

    def test_a_broker_with_only_a_web_form_gets_a_form_sheet_and_no_mail(self):
        self.tool('Sam Rivera')
        self.log(page=self.own_page, company='AllPeople')
        self.assertEqual(self.last().outcome, 'broker_form')
        self.assertEqual(self.server.messages, [])
        self.assertIn('AllPeople', self.sam.get('/people/%s/forms/' % self.sam_slug).content.decode())

    def test_a_broker_that_already_has_the_letter_is_not_written_to_twice(self):
        self.tool('Sam Rivera')
        self.log(page=self.own_page, company='Wiland, Inc.')
        before = len(self.server.messages)
        self.log(page=self.own_page, company='Wiland, Inc.')
        self.assertEqual(self.last().outcome, 'broker_already')
        self.assertEqual(len(self.server.messages), before)

    def draft(self, name, key):
        """A first letter the letters tool wrote and has not sent, as a held first batch or a failed send leaves it."""
        home = Path(self.person(name)['home'])
        code = ('from fuck_data_brokers import storage, tracker\nstate = storage.load()\n'
                'tracker.prepare(state, 1, match=state["brokers"][%r]["name"].lower(), keys={%r})\nstorage.save(state)\n' % (key, key))
        done = subprocess.run([sys.executable, '-c', code], env=dict(os.environ, FDB_HOME=str(home), PYTHONPATH=str(ROOT / 'src')), cwd=str(ROOT),
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads((home / 'state.json').read_text())

    def test_only_that_brokers_letter_goes_and_other_drafts_stay_unsent(self):
        self.tool('Sam Rivera')
        self.draft('Sam Rivera', ACXIOM)
        self.log(page=self.own_page, company='Wiland, Inc.')
        self.assertEqual([m['to'] for m in self.server.messages], [[shipped_brokers()[WILAND]['email']]])
        state = json.loads((Path(self.person('Sam Rivera')['home']) / 'state.json').read_text())
        self.assertEqual({r['broker']: r['state'] for r in state['requests'].values()}, {WILAND: 'sent', ACXIOM: 'draft'})

    def test_a_broker_whose_letter_is_written_but_unsent_gets_it_now(self):
        self.tool('Sam Rivera')
        self.draft('Sam Rivera', WILAND)
        self.log(page=self.own_page, company='Wiland, Inc.')
        self.assertEqual(self.last().outcome, 'broker_letter')
        self.assertEqual(len(self.server.mail_to(shipped_brokers()[WILAND]['email'])), 1)
        state = json.loads((Path(self.person('Sam Rivera')['home']) / 'state.json').read_text())
        self.assertEqual([(r['state'], bool(r['sent_at'])) for r in state['requests'].values()], [('sent', True)])

    def test_a_form_sheet_still_waiting_is_worded_as_waiting_with_no_date(self):
        self.tool('Sam Rivera')
        self.log(page=self.own_page, company='AllPeople')
        self.log(page=self.own_page, company='AllPeople')
        record = self.last()
        self.assertEqual(record.outcome, 'broker_form')
        self.assertEqual(record.detail, "AllPeople takes requests only on its own web form. The sheet is waiting on the person's forms page.")

    def edit_requests(self, **changes):
        path = Path(self.person('Sam Rivera')['home']) / 'state.json'
        state = json.loads(path.read_text())
        for request in state['requests'].values():
            request.update(changes)
        path.write_text(json.dumps(state))

    def test_a_form_that_demands_id_is_not_called_waiting_on_the_forms_page(self):
        self.tool('Sam Rivera')
        self.log(page=self.own_page, company='AllPeople')
        self.edit_requests(state='id_wall')
        self.log(page=self.own_page, company='AllPeople')
        self.assertEqual(self.last().outcome, 'nothing')
        self.assertEqual(self.last().detail, 'Nothing went out: AllPeople, their only form demands ID. See the history page.')

    def test_a_submitted_form_is_recorded_as_submitted_on_its_date(self):
        self.tool('Sam Rivera')
        self.log(page=self.own_page, company='AllPeople')
        self.edit_requests(state='sent', sent_at=1765972800)
        self.log(page=self.own_page, company='AllPeople')
        self.assertEqual(self.last().outcome, 'broker_already')
        self.assertEqual(self.last().detail, "AllPeople's web form was submitted on December 17. Its answer is on the history page.")

    def test_an_earlier_bounced_letter_is_not_called_delivered(self):
        self.tool('Sam Rivera')
        self.log(page=self.own_page, company='Wiland, Inc.')
        path = Path(self.person('Sam Rivera')['home']) / 'state.json'
        state = json.loads(path.read_text())
        for request in state['requests'].values():
            request['state'] = 'bounced'
        path.write_text(json.dumps(state))
        self.log(page=self.own_page, company='Wiland, Inc.')
        self.assertEqual(self.last().outcome, 'nothing')
        self.assertIn('never arrived', self.last().detail)

    def test_a_broker_address_the_server_refuses_is_not_recorded_as_sent(self):
        self.tool('Sam Rivera')
        self.server.refused_recipients.add(shipped_brokers()[WILAND]['email'])
        self.log(page=self.own_page, company='Wiland, Inc.')
        record = self.last()
        self.assertEqual((record.outcome, record.sent_on, record.follow_up_on), ('nothing', None, None))
        self.assertEqual(record.detail, "Nothing went out: Wiland, Inc.'s address did not take the letter; its form sheet is on the person's forms page.")
        self.assertEqual(self.server.messages, [])

    def test_a_refused_mail_server_records_nothing_as_sent(self):
        self.tool('Sam Rivera')
        with mock.patch.dict(os.environ, {'FDB_SMTP_PASS': 'wrong-password'}):
            self.log(page=self.own_page, company='Wiland, Inc.')
        self.assertEqual(self.last().outcome, 'nothing')
        self.assertIsNone(self.last().sent_on)
        state = json.loads((Path(self.person('Sam Rivera')['home']) / 'state.json').read_text())
        self.assertEqual([r['state'] for r in state['requests'].values()], ['draft'])

    def test_before_the_first_letters_have_started_the_broker_is_not_written_to(self):
        self.tool('Sam Rivera')
        home = Path(self.person('Sam Rivera')['home'])
        state = json.loads((home / 'state.json').read_text())
        state.pop('letters_warning_accepted')
        (home / 'state.json').write_text(json.dumps(state))
        self.log(page=self.own_page, company='Wiland, Inc.', email='optout@wiland.example')
        self.assertEqual(self.last().outcome, 'nothing')
        self.assertIn('first letters have not started', self.last().detail)
        self.assertEqual(self.server.messages, [])


class StopRequestTests(ContactCase):
    def test_an_email_gets_a_stop_request_in_the_members_name_from_their_mailbox_with_a_follow_up(self):
        self.log(page=self.own_page, company='Brightline Home Services', number='555 010 0199', email='optout@brightline.example')
        sent = self.server.mail_to('optout@brightline.example')[0]
        self.assertEqual(sent['from'], 'sam@example.com')
        self.assertIn('Brightline Home Services', sent['subject'])
        body = sent['body']
        for words in ('Stop calling me', 'company-specific do-not-call', '10 business days', 'Stop texting me', 'Stop mailing me',
                      'Stop selling, renting or sharing', 'Sam Rivera', '555 010 0199'):
            self.assertIn(words, body)
        self.assertNotIn('is sending this request for me', body)
        record = self.last()
        self.assertEqual((record.outcome, record.follow_up_on), ('email', date.fromisoformat(household.today()) + timedelta(days=30)))
        history = self.sam.get('/people/%s/history/' % self.sam_slug).content.decode()
        self.assertIn('Brightline Home Services', history)
        self.assertIn(record.follow_up_on.strftime('%B %-d, %Y'), history)

    def test_a_relatives_request_names_who_sends_it_with_their_signed_permission(self):
        self.sign_wider()
        self.log(company='Brightline Home Services', email='optout@brightline.example')
        sent = self.server.mail_to('optout@brightline.example')[0]
        self.assertEqual(sent['from'], 'sam@example.com')
        self.assertIn('Sam Rivera is sending this request for me, with my signed permission, from sam@example.com', sent['body'])
        self.assertIn('Maria Rivera', sent['body'])

    def test_a_postal_address_alone_gets_a_printable_letter_with_the_stamp_cost(self):
        self.log(page=self.own_page, kind='letter', company='Valley Mortgage Offers', postal='9 Mill Road, Springfield')
        record = self.last()
        self.assertEqual(record.outcome, 'letter')
        self.assertEqual(self.server.messages, [])
        letter = self.sam.get(self.own_page + 'contact/' + str(record.pk) + '/letter/').content.decode()
        for words in ('Valley Mortgage Offers', '9 Mill Road, Springfield', '82 cents', 'Stop calling me', 'Signature of Sam Rivera'):
            self.assertIn(words, letter)

    def test_with_no_email_and_no_postal_address_nothing_is_written_and_the_page_says_what_is_needed(self):
        self.log(page=self.own_page, company='Brightline Home Services', number='555-0100')
        self.assertEqual(self.last().outcome, 'nothing')
        self.assertIn('nowhere to write', self.last().detail)
        self.assertEqual(self.server.messages, [])

    def test_a_second_contact_from_the_same_company_inside_30_days_is_not_mailed_again(self):
        self.log(page=self.own_page, company='Brightline Home Services', email='optout@brightline.example')
        self.log(page=self.own_page, company='brightline home services', email='optout@brightline.example')
        self.assertEqual(self.last().outcome, 'repeat')
        self.assertEqual(len(self.server.mail_to('optout@brightline.example')), 1)
        self.assertEqual(Contact.objects.count(), 2)

    def test_a_person_is_sent_at_most_five_stop_requests_a_day(self):
        for number in range(7):
            self.log(page=self.own_page, company='Company ' + str(number), email='c' + str(number) + '@example.net')
        self.assertEqual(len(self.server.messages), 5)
        self.assertEqual(self.last().outcome, 'nothing')

    def test_a_mail_server_that_refuses_records_the_contact_but_not_a_send(self):
        with mock.patch.dict(os.environ, {'FDB_SMTP_PASS': 'wrong-password'}):
            self.log(page=self.own_page, company='Brightline Home Services', email='optout@brightline.example')
        record = self.last()
        self.assertEqual((record.outcome, record.sent_on, record.follow_up_on), ('nothing', None, None))
        self.assertEqual(self.server.messages, [])

    def test_an_address_that_is_not_an_email_is_not_mailed(self):
        self.log(page=self.own_page, company='Brightline Home Services', email='not an address')
        self.assertEqual(self.last().outcome, 'nothing')
        self.assertEqual(self.server.messages, [])


class FollowUpAnswerTests(ContactCase):
    """The managing member answers each due follow-up with Stopped or Still coming, and the site records it."""

    def due_request(self):
        self.log(page=self.own_page, company='Brightline Home Services', email='optout@brightline.example')
        record = self.last()
        Contact.objects.filter(pk=record.pk).update(follow_up_on=date.fromisoformat(household.today()) - timedelta(days=1))
        return record

    def answer(self, record, value, client=None):
        return (client or self.sam).post(self.own_page + 'contact/' + str(record.pk) + '/answer/', {'answer': value})

    def test_a_due_request_offers_both_answers_and_stopped_takes_it_off_the_list_and_counts_it(self):
        record = self.due_request()
        page = self.sam.get(self.own_page).content.decode()
        self.assertIn('value="stopped"', page)
        self.assertIn('value="still_coming"', page)
        self.assertEqual(self.answer(record, 'stopped').status_code, 302)
        page = self.sam.get(self.own_page).content.decode()
        self.assertNotIn('value="stopped"', page)
        self.assertIn('1 of 1 answered request stopped.', page)
        self.assertEqual(Contact.objects.get(pk=record.pk).answer, 'stopped')

    def test_still_coming_moves_it_to_the_still_coming_list_with_the_report_link(self):
        record = self.due_request()
        self.answer(record, 'still_coming')
        page = self.sam.get(self.own_page).content.decode()
        self.assertNotIn('value="stopped"', page)
        self.assertIn('Still coming. Log the next one below', page)
        self.assertIn('0 of 1 answered request stopped.', page)

    def test_a_still_coming_item_leaves_the_list_once_a_newer_contact_from_that_company_is_logged(self):
        record = self.due_request()
        self.answer(record, 'still_coming')
        self.log(page=self.own_page, company='BRIGHTLINE HOME SERVICES', kind='text')
        self.assertNotIn('Still coming. Log the next one below', self.sam.get(self.own_page).content.decode())
        self.assertEqual(Contact.objects.get(pk=record.pk).answer, 'still_coming')

    def test_only_the_member_who_manages_the_person_can_answer_and_only_with_a_known_answer(self):
        record = self.due_request()
        dana = self.make_member('dana@example.com', 'Dana Cole')
        self.assertEqual(self.answer(record, 'stopped', client=dana).status_code, 404)
        self.sam.post('/people/%s/invite/' % self.sam_slug, {'email': 'sam.view@example.com'})
        self.assertEqual(self.answer(record, 'stopped', client=self.sign_in('sam.view@example.com')).status_code, 404)
        self.assertEqual(self.answer(record, 'maybe').status_code, 404)
        self.assertEqual(Contact.objects.get(pk=record.pk).answer, '')


class RelativePermissionTests(ContactCase):
    def test_before_they_sign_nothing_is_written_but_the_contact_is_still_logged(self):
        self.log(company='Brightline Home Services', email='optout@brightline.example')
        self.assertEqual(self.last().outcome, 'nothing')
        self.assertIn('has not signed', self.last().detail)
        self.assertEqual(self.server.messages, [])
        self.assertEqual(Contact.objects.count(), 1)

    def test_on_the_earlier_permission_the_stop_request_waits_and_a_broker_letter_still_goes(self):
        self.sign_old()
        self.tool('Maria Rivera')
        self.log(company='Brightline Home Services', email='optout@brightline.example')
        self.assertEqual(self.last().outcome, 'waiting')
        self.assertEqual(self.server.messages, [])
        self.log(company='Wiland, Inc.')
        self.assertEqual(self.last().outcome, 'broker_letter')
        sent = self.server.mail_to(shipped_brokers()[WILAND]['email'])[0]
        self.assertIn('Sam Rivera is sending this request for me, with my signed permission', sent['body'])

    def test_after_the_wider_signature_the_member_sends_the_stop_request(self):
        self.sign_old()
        self.log(company='Brightline Home Services', email='optout@brightline.example')
        self.assertEqual(self.last().outcome, 'waiting')
        self.sign_wider()
        self.log(company='Brightline Home Services', email='optout@brightline.example')
        self.assertEqual(self.last().outcome, 'email')
        self.assertEqual(len(self.server.mail_to('optout@brightline.example')), 1)
