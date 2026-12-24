"""First-run setup, first letters, history, fixing details and name suggestions on the site.

Intent: the captain's follow-ups. People do not need Terminal after installing: they enter their details,
connect their mailbox and send the first letters in the browser, with progress shown, while the stored
data and the Keychain handling stay the letters tool's own; they can fix a wrong place, get name
variants to tick, and read what was sent to each broker and when.
"""

import datetime
import json
import os
from unittest import mock

from django.test import Client

from family import household
from family_site.portal import accounts, setup
from family_site.portal.models import Job, Profile

from .support import OPERATOR_MAILBOX, PASSWORD, SiteCase

APP_PASSWORD = 'abcd efgh ijkl mnop'
DETAILS = {
    'name': 'Avery Example', 'emails': 'avery@example.com, avery.old@example.com', 'city': 'Sampleville', 'state': 'California',
    'mailbox': OPERATOR_MAILBOX, 'app_password': APP_PASSWORD, 'smtp_server': 'smtp.example.com',
    'password1': PASSWORD, 'password2': PASSWORD,
}


class FirstRunTests(SiteCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ, {'FAMILY_DATA_HOME': str(self.root / 'fresh')})
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_setup_link_works_once_and_only_while_no_operator_exists(self):
        link = '/start/' + setup.token() + '/'
        self.assertEqual(Client().get('/start/wrong-token/').status_code, 404)
        self.assertEqual(Client().get(link).status_code, 200)
        self.assertEqual(Client().post(link, DETAILS).status_code, 302)
        self.assertEqual(Client().get(link).status_code, 404)
        self.assertIsNone(setup.token())

    def test_setup_writes_the_operator_signs_them_in_and_shows_the_first_letters_going_out(self):
        client = Client()
        reply = client.post('/start/' + setup.token() + '/', DETAILS)
        person = household.captain(household.load()[0])
        self.assertEqual((person['name'], person['mailbox'], person['emails']), ('Avery Example', OPERATOR_MAILBOX, ['avery@example.com', 'avery.old@example.com']))
        page = client.get(reply['Location'])
        self.assertEqual(Job.objects.get().state, 'done')
        for words in ('Step 1 of 3', 'Step 2 of 3', 'Step 3 of 3', 'Sent 2 letters.', 'Finished.'):
            self.assertContains(page, words)
        self.assertEqual(client.get('/').status_code, 200)

    def test_the_app_password_reaches_the_letters_tool_and_is_kept_nowhere_else(self):
        Client().post('/start/' + setup.token() + '/', DETAILS)
        seen = json.loads((self.root / 'fresh' / 'people' / 'avery-example' / 'mail-seen.json').read_text())
        self.assertEqual(seen, {'password_length': len(APP_PASSWORD), 'transport': 'smtp', 'sender_name': '', 'sender_address': ''})
        everything = ''
        for folder, _dirs, files in os.walk(str(self.root / 'fresh')):
            for name in files:
                with open(os.path.join(folder, name), errors='replace') as handle:
                    everything += handle.read()
        self.assertNotIn(APP_PASSWORD, everything)
        self.assertEqual(Job.objects.filter(log__contains=APP_PASSWORD).count(), 0)

    def test_the_password_for_the_site_signs_the_operator_in_later_and_is_kept_only_scrambled(self):
        Client().post('/start/' + setup.token() + '/', DETAILS)
        user = accounts.find(OPERATOR_MAILBOX)
        self.assertTrue(user.password.startswith('argon2$argon2id$'), user.password[:20])
        self.assertNotIn(PASSWORD, user.password)
        again = Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': PASSWORD})
        self.assertEqual(again.status_code, 302)
        self.assertEqual(Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': APP_PASSWORD}).status_code, 200)

    def test_the_site_password_is_refused_when_short_or_not_typed_twice_and_nothing_is_set_up(self):
        link = '/start/' + setup.token() + '/'
        for fields in ({'password1': 'too short', 'password2': 'too short'}, {'password1': PASSWORD, 'password2': PASSWORD + 'x'}):
            reply = Client().post(link, dict(DETAILS, **fields))
            self.assertEqual(reply.status_code, 200)
        self.assertIsNone(household.captain(household.load()[0]))

    def test_an_outlook_mailbox_is_sent_to_terminal_because_it_signs_in_through_microsoft(self):
        reply = Client().post('/start/' + setup.token() + '/', dict(DETAILS, mailbox='avery.mail@' + 'outlook.com'))
        self.assertContains(reply, 'Terminal')
        self.assertIsNone(household.captain(household.load()[0]))

    def test_an_unknown_provider_needs_its_sending_server(self):
        reply = Client().post('/start/' + setup.token() + '/', dict(DETAILS, smtp_server=''))
        self.assertContains(reply, 'sending server')
        self.assertEqual(Job.objects.count(), 0)


class HistoryAndDetailsTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.write_mail_settings()
        self.operator_client = self.sign_in(OPERATOR_MAILBOX)
        self.operator_client.post('/people/avery-example/letters/')
        self.sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.add_relative(self.sam, 'James Robert Smith', 'james@example.com')
        self.james, self.sam_slug = self.slug('James Robert Smith'), self.slug('Sam Rivera')

    def test_the_history_shows_each_broker_what_was_sent_when_and_the_letter(self):
        page = self.operator_client.get('/people/avery-example/history/').content.decode()
        for words in ('Acme People Finder', 'Example Data Co', 'sent, waiting for an answer', 'Sent ' + datetime.date.today().strftime('%B '), 'acme-people@example.com',
                      'Please delete the personal information of Avery Example.'):
            self.assertIn(words, page)

    def test_the_history_of_someone_not_yet_sent_for_is_empty(self):
        page = self.sam.get('/people/%s/history/' % self.james).content.decode()
        self.assertIn('Nothing was sent yet.', page)

    def test_a_relative_cannot_send_letters_before_they_sign(self):
        self.sam.post('/people/%s/letters/' % self.james)
        self.assertEqual(Job.objects.filter(person_slug=self.james).count(), 0)

    def test_a_signed_relatives_first_letters_go_from_the_mailbox_of_the_member_who_added_them(self):
        self.write_mail_settings(self.sam_slug, 'sam@example.com')
        with household_edit() as data:
            household.find(data, 'James Robert Smith')['signed_on'] = '2026-12-21'
        self.sam.post('/people/%s/letters/' % self.james)
        job = Job.objects.get(person_slug=self.james)
        self.assertEqual(job.state, 'done')
        seen = json.loads((self.root / 'home' / 'people' / self.james / 'mail-seen.json').read_text())
        self.assertEqual((seen['password_length'], seen['sender_name'], seen['sender_address']),
                         (len('made-up-test-pass'), 'Sam Rivera', 'sam@example.com'))

    def test_a_relatives_letters_wait_when_the_members_mailbox_was_never_saved(self):
        with household_edit() as data:
            household.find(data, 'James Robert Smith')['signed_on'] = '2026-12-21'
        reply = self.sam.post('/people/%s/letters/' % self.james, follow=True)
        self.assertEqual(Job.objects.filter(person_slug=self.james).count(), 0)
        self.assertContains(reply, 'Open Your mailbox on the site')

    def test_a_member_saves_their_mailbox_password_again(self):
        self.sam.post('/me/mailbox/', {'app_password': 'stand-in-app-password-2'})
        job = Job.objects.latest('pk')
        self.assertEqual((job.kind, job.state, job.person_slug), ('mailbox', 'done', self.sam_slug))
        seen = json.loads((self.root / 'home' / 'people' / self.sam_slug / 'mail-seen.json').read_text())
        self.assertEqual(seen['password_length'], len('stand-in-app-password-2'))

    def test_only_a_member_or_the_operator_has_a_mailbox_page_and_a_viewer_does_not(self):
        self.assertEqual(self.sam.get('/me/mailbox/').status_code, 200)
        self.assertEqual(self.operator_client.get('/me/mailbox/').status_code, 200)
        accounts.create_account('guest@example.com', Profile.VIEWER, invited_by=self.operator)
        self.assertEqual(self.sign_in('guest@example.com').get('/me/mailbox/').status_code, 404)

    def test_the_new_password_is_saved_in_each_relatives_folder_holding_mail_settings(self):
        self.write_mail_settings(self.sam_slug, 'sam@example.com')
        with household_edit() as data:
            household.find(data, 'James Robert Smith')['signed_on'] = '2026-12-21'
        self.sam.post('/people/%s/letters/' % self.james)
        folder = self.root / 'home' / 'people' / self.james / 'mail-seen.json'
        self.assertEqual(json.loads(folder.read_text())['password_length'], len('made-up-test-pass'))
        (folder.parent / 'mail.json').write_text('{}')
        self.sam.post('/me/mailbox/', {'smtp_server': 'smtp.new.example.com', 'app_password': 'stand-in-app-password-2'})
        self.assertEqual(json.loads(folder.read_text())['password_length'], len('stand-in-app-password-2'))
        self.assertEqual(self.person('James Robert Smith')['smtp_server'], 'smtp.new.example.com')

    def test_a_relative_set_up_in_the_terminal_is_saved_again_and_one_not_yet_started_only_gets_the_server(self):
        self.add_relative(self.sam, 'Ada Smith', 'ada@example.com')
        terminal = self.root / 'home' / 'people' / self.james
        (terminal / 'mail.json').write_text('{}')
        self.sam.post('/me/mailbox/', {'smtp_server': 'smtp.new.example.com', 'app_password': 'stand-in-app-password-2'})
        self.assertEqual(json.loads((terminal / 'mail-seen.json').read_text())['password_length'], len('stand-in-app-password-2'))
        self.assertFalse((self.root / 'home' / 'people' / self.slug('Ada Smith') / 'mail-seen.json').exists())
        self.assertEqual(self.person('Ada Smith')['smtp_server'], 'smtp.new.example.com')

    def test_a_member_runs_for_themselves_and_sends_from_their_own_mailbox(self):
        self.write_mail_settings(self.sam_slug, 'sam@example.com')
        self.sam.post('/people/%s/letters/' % self.sam_slug)
        seen = json.loads((self.root / 'home' / 'people' / self.sam_slug / 'mail-seen.json').read_text())
        self.assertEqual((seen['sender_name'], seen['sender_address']), ('', ''))
        self.assertEqual(Job.objects.filter(person_slug=self.sam_slug, kind='first_letters', state='done').count(), 1)

    def test_a_wrong_place_can_be_fixed_and_the_record_changes(self):
        reply = self.sam.post('/people/%s/edit/' % self.james, {
            'name': 'James Robert Smith', 'city': 'Riverton', 'state': 'Texas', 'zip_code': '', 'phone': '', 'aliases': '', 'emails': 'james.known@example.com',
            'approval_email': 'james@example.com'})
        self.assertEqual(reply.status_code, 302)
        person = self.person('James Robert Smith')
        self.assertEqual((person['city'], person['state'], person['emails']), ('Riverton', 'Texas', ['james.known@example.com']))
        self.assertEqual(person['added_by'], self.sam_slug)

    def test_a_bad_state_is_refused_when_fixing(self):
        reply = self.sam.post('/people/%s/edit/' % self.james, {
            'name': 'James Robert Smith', 'city': 'Riverton', 'state': 'Atlantis', 'emails': 'james.known@example.com', 'approval_email': 'james@example.com'})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(self.person('James Robert Smith')['city'], 'Sampleville')

    def test_fixing_the_operators_own_place_after_their_letters_went_out_updates_the_letters_tool(self):
        self.operator_client.post('/people/avery-example/edit/', {'name': 'Avery Example', 'city': 'Riverton', 'state': 'Texas', 'emails': 'avery@example.com'})
        job = Job.objects.latest('pk')
        self.assertEqual((job.kind, job.state), ('update_details', 'done'))
        self.assertEqual(self.person('Avery Example')['city'], 'Riverton')

    def test_name_suggestions_offer_short_forms_and_a_ticked_one_is_saved_as_another_name(self):
        page = self.sam.get('/people/%s/names/' % self.james).content.decode()
        for variant in ('James Smith', 'James R. Smith', 'Jim Smith', 'Jimmy Smith'):
            self.assertIn('value="' + variant + '"', page)
        self.sam.post('/people/%s/names/add/' % self.james, {'variant': ['Jim Smith'], 'other': 'J Smith'})
        self.assertEqual(self.person('James Robert Smith')['aliases'], ['Jim Smith', 'J Smith'])
        self.assertNotIn('value="Jim Smith"', self.sam.get('/people/%s/names/' % self.james).content.decode())


class household_edit:
    def __enter__(self):
        self.data, self.file = household.load()
        return self.data

    def __exit__(self, *problem):
        household.save(self.data, self.file)
