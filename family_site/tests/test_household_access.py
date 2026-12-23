"""Adding relatives, scope and the approval flow.

Intent: the captain's brief. A member adds relatives by full name, city and state (ZIP, phone, aliases)
through family/household.py so household.json stays the one record; each adult relative approves once
by a mailed link, a code to that address, the form text naming the member as agent, a typed full name
and a tick; paper scans still upload; a guardian approves for a child; nothing runs for a relative until
signed; a relative sees only their own results, a member their household, the operator everyone.
Shared names (DAR-68): two households may each hold a person with the same full name, so a name is looked up only in
the member's own household and the answer never tells them about another.
"""

import json
import re
from pathlib import Path
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.utils import timezone

from family import household
from family_site.portal import accounts, approvals
from family_site.portal.models import Approval, Profile

from .support import SiteCase, code_in


class RelativeTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.sam = self.make_member('sam@example.com', 'Sam Rivera')

    def test_a_member_adds_a_relative_through_household_json_and_nothing_runs_for_them(self):
        reply = self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com', zip_code='94105', phone='2025550143', aliases='Mari Rivera, M. Rivera')
        self.assertEqual(reply.status_code, 302)
        person = self.person('Maria Rivera')
        self.assertEqual((person['city'], person['state'], person['zip'], person['phone']), ('Sampleville', 'California', '94105', '2025550143'))
        self.assertEqual(person['aliases'], ['Mari Rivera', 'M. Rivera'])
        self.assertIsNone(person['signed_on'])
        self.assertEqual(person['added_by'], self.slug('Sam Rivera'))
        eligible = [p['name'] for p in household.eligible(self.household())]
        self.assertEqual(eligible, ['Avery Example', 'Sam Rivera'])

    def test_a_relative_needs_a_city_and_a_state_a_real_zip_and_a_guardian_for_a_child(self):
        for fields in ({'city': ''}, {'state': 'Atlantis'}, {'zip_code': '123'}, {'phone': '12'}, {'child': 'on'}):
            reply = self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com', **fields)
            self.assertEqual(reply.status_code, 200, fields)
        self.assertEqual([p['name'] for p in self.household()['people']], ['Avery Example', 'Sam Rivera'])

    def test_a_name_another_household_holds_is_added_as_this_households_own_and_reads_like_any_new_name(self):
        self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com')
        sams_maria = self.person('Maria Rivera')
        dana = self.make_member('dana@example.com', 'Dana Cole')
        answers = []
        for name, address in (('Nia Cole', 'nia@example.com'), ('Maria Rivera', 'maria2@example.com')):
            reply = self.add_relative(dana, name, address)
            self.assertEqual(reply.status_code, 302, name)
            page = dana.get(reply['Location']).content.decode()
            answers.append(re.sub(r'/people/[a-z]+-[a-z]+-[a-z2-9]{4}/', '/people/FOLDER/', reply['Location']))
            self.assertIn('Added. Nothing runs for them until they approve.', page)
        self.assertEqual(answers, ['/people/FOLDER/'] * 2)
        marias = [person for person in self.household()['people'] if person['name'] == 'Maria Rivera']
        self.assertEqual(marias[0], sams_maria)
        self.assertEqual(marias[1]['added_by'], self.slug('Dana Cole'))

    def test_the_letters_name_the_adding_member_as_the_sender_for_a_relative(self):
        self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com')
        person = self.person('Maria Rivera')
        self.assertEqual(person['mailbox_owner'], 'Sam Rivera')
        self.assertEqual(person['mailbox'], 'sam@example.com')
        self.assertEqual(self.person('Sam Rivera')['mailbox_owner'], '')


class MemberOwnRecordTests(SiteCase):
    def test_a_member_asks_for_themselves_so_nobody_signs_for_them(self):
        sam = self.make_member('sam@example.com', 'Sam Rivera')
        mail.outbox.clear()
        sam.post('/people/%s/approval/' % self.slug('Sam Rivera'))
        self.assertEqual(mail.outbox, [])
        self.assertIn('Sam Rivera', [p['name'] for p in household.eligible(self.household())])
        self.assertContains(sam.get('/people/%s/' % self.slug('Sam Rivera')), 'asks for themselves')

    def test_a_member_saves_their_own_mailbox_and_its_password_goes_to_the_letters_tool(self):
        self.make_member('sam@example.com', 'Sam Rivera')
        person = self.person('Sam Rivera')
        self.assertEqual((person['mailbox'], person['mailbox_owner'], person['added_by']), ('sam@example.com', '', 'avery-example'))
        seen = json.loads((self.root / 'home' / 'people' / person['slug'] / 'mail-seen.json').read_text())
        self.assertEqual(seen['password_length'], len('stand-in-app-password-1'))

    def test_an_unknown_provider_with_no_sending_server_is_refused_before_anything_is_saved(self):
        accounts.create_account('sam@proton.example', Profile.MEMBER, invited_by=self.operator)
        client = self.sign_in('sam@proton.example')
        reply = client.post('/me/', {'name': 'Sam Rivera', 'city': 'Sampleville', 'state': 'California', 'emails': 'sam.old@example.com',
                                     'mailbox': 'sam@proton.example', 'smtp_server': '', 'app_password': 'stand-in-app-password-1'})
        self.assertContains(reply, 'sending server')
        self.assertEqual([p['name'] for p in self.household()['people']], ['Avery Example'])
        self.assertEqual(Profile.objects.get(user__email='sam@proton.example').person_slug, '')

    def test_a_microsoft_mailbox_is_refused_for_a_member(self):
        accounts.create_account('sam@example.com', Profile.MEMBER, invited_by=self.operator)
        client = self.sign_in('sam@example.com')
        reply = client.post('/me/', {'name': 'Sam Rivera', 'city': 'Sampleville', 'state': 'California', 'emails': 'sam.old@example.com',
                                     'mailbox': 'sam.mail@' + 'outlook.com', 'app_password': 'stand-in-app-password-1'})
        self.assertContains(reply, 'cannot send for a member yet')
        self.assertEqual([p['name'] for p in self.household()['people']], ['Avery Example'])


class OwnDetailsNeverTakeOverTests(SiteCase):
    """A member's own details always start a record of their own, whatever name another household holds."""

    def setUp(self):
        super().setUp()
        self.sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com')
        accounts.create_account('dana@example.com', Profile.MEMBER, invited_by=self.operator)
        self.dana = self.sign_in('dana@example.com')

    def details(self, name):
        return self.dana.post('/me/', {
            'name': name, 'city': 'Austin', 'state': 'Texas', 'emails': 'dana.old@example.com', 'mailbox': 'dana@example.com',
            'smtp_server': 'smtp.example.com', 'app_password': 'stand-in-app-password-1'})

    def saved_as(self):
        """The record Dana's account now points at."""
        slug = Profile.objects.get(user__email='dana@example.com').person_slug
        return next(person for person in self.household()['people'] if person['slug'] == slug)

    def test_the_operators_name_starts_danas_own_record_and_leaves_the_operators_untouched(self):
        before = self.person('avery-example')
        self.assertEqual(self.details('Avery Example').status_code, 302)
        self.assertEqual(self.person('avery-example'), before)
        dana = self.saved_as()
        self.assertEqual((dana['name'], dana['city'], dana['mailbox']), ('Avery Example', 'Austin', 'dana@example.com'))

    def test_a_relatives_name_in_another_household_starts_danas_own_record_and_leaves_theirs_untouched(self):
        sams_maria = self.person('Maria Rivera')
        self.assertEqual(self.details('maria  RIVERA').status_code, 302)
        self.assertEqual(self.person(sams_maria['slug']), sams_maria)
        self.assertEqual((self.saved_as()['name'], self.saved_as()['city']), ('maria RIVERA', 'Austin'))

    def test_a_name_whose_plain_folder_name_is_taken_gets_its_own_folder_with_the_random_ending_everyone_gets(self):
        # A "-2" ending would tell Dana that someone else holds the name, so the ending is random for every new member.
        before = self.person('avery-example')
        self.assertEqual(self.details('Avery-Example').status_code, 302)
        self.assertEqual(self.person('avery-example'), before)
        self.assertRegex(self.saved_as()['slug'], r'^avery-example-[a-z2-9]{4}$')
        self.assertNotEqual(self.saved_as()['home'], before['home'])


class ApprovalTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com')
        self.maria = self.slug('Maria Rivera')
        mail.outbox.clear()
        self.sam.post('/people/%s/approval/' % self.maria)
        self.link = re.search(r'/approve/[\w-]+/', mail.outbox[0].body).group(0)
        mail.outbox.clear()

    def sign(self, client, name='Maria Rivera', tick=True, code=None):
        client.post(self.link, {'step': 'code'})
        sent = code or code_in(mail.outbox[-1])
        fields = {'code': sent, 'typed_name': name}
        if tick:
            fields['agree'] = 'on'
        return client.post(self.link, fields)

    def test_signing_saves_the_signed_copy_and_sets_signed_on_naming_the_member_as_agent(self):
        page = Client().get(self.link).content.decode()
        self.assertIn('Authorized agent: <strong>Sam Rivera</strong>', page)
        self.assertIn('section 7063', page)
        reply = self.sign(Client())
        self.assertContains(reply, 'Thank you, Maria')
        person = self.person('Maria Rivera')
        self.assertEqual(person['signed_on'], person['signed_at'][:10])
        copy = Path(person['signed_file']).read_text(encoding='utf-8')
        for words in ('Signed electronically by <strong>Maria Rivera</strong>', 'maria@example.com', person['signed_at'], 'Authorized agent: <strong>Sam Rivera</strong>'):
            self.assertIn(words, copy)
        self.assertIn('Maria Rivera', [p['name'] for p in household.eligible(self.household())])

    def test_a_wrong_name_no_tick_or_wrong_code_signs_nothing(self):
        client = Client()
        client.post(self.link, {'step': 'code'})
        right = code_in(mail.outbox[-1])
        wrong = '000000' if right != '000000' else '111111'
        for fields in ({'code': right, 'typed_name': 'Maria R.', 'agree': 'on'}, {'code': right, 'typed_name': 'Maria Rivera'},
                       {'code': wrong, 'typed_name': 'Maria Rivera', 'agree': 'on'}):
            client.post(self.link, fields)
        self.assertIsNone(self.person('Maria Rivera')['signed_on'])
        self.assertContains(client.post(self.link, {'code': right, 'typed_name': 'maria  rivera', 'agree': 'on'}), 'Thank you')

    def test_the_code_works_for_three_tries_then_a_new_one_is_needed(self):
        client = Client()
        client.post(self.link, {'step': 'code'})
        right = code_in(mail.outbox[-1])
        wrong = '000000' if right != '000000' else '111111'
        for _ in range(3):
            client.post(self.link, {'code': wrong, 'typed_name': 'Maria Rivera', 'agree': 'on'})
        client.post(self.link, {'code': right, 'typed_name': 'Maria Rivera', 'agree': 'on'})
        self.assertIsNone(self.person('Maria Rivera')['signed_on'])

    def test_a_code_expires_after_ten_minutes(self):
        client = Client()
        client.post(self.link, {'step': 'code'})
        code = code_in(mail.outbox[-1])
        Approval.objects.update(code_sent_at=timezone.now() - timedelta(minutes=10, seconds=5))
        client.post(self.link, {'code': code, 'typed_name': 'Maria Rivera', 'agree': 'on'})
        self.assertIsNone(self.person('Maria Rivera')['signed_on'])

    def test_a_link_another_request_already_used_cannot_sign_again(self):
        client = Client()
        client.post(self.link, {'step': 'code'})
        code = code_in(mail.outbox[-1])
        stale = Approval.objects.get()
        Approval.objects.update(used_at=timezone.now())
        with self.assertRaises(approvals.ApprovalError) as caught:
            approvals.sign(stale, code, 'Maria Rivera', True, '127.0.0.1')
        self.assertIn('already used', str(caught.exception))
        self.assertIsNone(self.person('Maria Rivera')['signed_on'])

    def test_a_used_or_expired_link_is_closed(self):
        self.sign(Client())
        self.assertEqual(Client().get(self.link).status_code, 404)
        self.assertEqual(Client().get('/approve/not-a-real-link/').status_code, 404)

    def test_an_expired_link_is_closed(self):
        Approval.objects.update(expires=timezone.now() - timedelta(seconds=1))
        self.assertEqual(Client().get(self.link).status_code, 404)

    def test_codes_are_limited_per_link(self):
        client = Client()
        for _ in range(8):
            client.post(self.link, {'step': 'code'})
            Approval.objects.update(code_sent_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(len(mail.outbox), 5)

    def test_only_three_links_a_day_per_person(self):
        for _ in range(4):
            self.sam.post('/people/%s/approval/' % self.maria)
        self.assertEqual(Approval.objects.filter(person_slug=self.maria).count(), 3)

    def test_a_guardian_approves_for_a_child_and_types_their_own_name(self):
        self.add_relative(self.sam, 'Leo Rivera', 'sam.guardian@example.com', child='on', guardian='Sam Rivera')
        mail.outbox.clear()
        self.sam.post('/people/%s/approval/' % self.slug('Leo Rivera'))
        link = re.search(r'/approve/[\w-]+/', mail.outbox[0].body).group(0)
        mail.outbox.clear()
        client = Client()
        self.assertIn('This person is under 18', client.get(link).content.decode())
        client.post(link, {'step': 'code'})
        code = code_in(mail.outbox[-1])
        client.post(link, {'code': code, 'typed_name': 'Leo Rivera', 'agree': 'on'})
        self.assertIsNone(self.person('Leo Rivera')['signed_on'])
        client.post(link, {'code': code, 'typed_name': 'Sam Rivera', 'agree': 'on'})
        self.assertTrue(self.person('Leo Rivera')['signed_on'])

    def test_a_paper_scan_upload_records_the_signature_and_a_bad_file_is_refused(self):
        refused = SimpleUploadedFile('scan.pdf', b'not a pdf at all', content_type='application/pdf')
        self.sam.post('/people/%s/scan/' % self.maria, {'scan': refused})
        self.assertIsNone(self.person('Maria Rivera')['signed_on'])
        good = SimpleUploadedFile('scan.pdf', b'%PDF-1.4 made-up signed form', content_type='application/pdf')
        self.sam.post('/people/%s/scan/' % self.maria, {'scan': good})
        person = self.person('Maria Rivera')
        self.assertTrue(person['signed_on'])
        self.assertTrue(person['signed_file'].endswith('.pdf'))

    def test_every_mail_about_a_relative_names_only_first_names(self):
        self.sign(Client())
        self.sam.post('/people/%s/invite/' % self.maria, {'email': 'maria.view@example.com'})
        for message in mail.outbox:
            self.assertNotIn('Rivera', message.subject + message.body, message.subject)
        self.assertTrue(len(mail.outbox) >= 3)


class ScopeTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.dana = self.make_member('dana@example.com', 'Dana Cole')
        self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com')
        self.add_relative(self.dana, 'Ben Cole', 'ben@example.com')
        self.maria, self.ben = self.slug('Maria Rivera'), self.slug('Ben Cole')

    def test_a_member_sees_their_household_and_not_another(self):
        page = self.sam.get('/').content.decode()
        self.assertIn('Maria Rivera', page)
        self.assertIn('Sam Rivera', page)
        self.assertNotIn('Ben Cole', page)
        self.assertEqual(self.sam.get('/people/%s/' % self.ben).status_code, 404)
        self.assertEqual(self.sam.get('/people/%s/history/' % self.ben).status_code, 404)
        self.assertEqual(self.sam.post('/people/%s/approval/' % self.ben).status_code, 404)

    def test_the_operator_sees_every_household_as_progress_with_no_names(self):
        # Intent: the admin_sees answer, progress-only; sharing is covered in test_roles_access.py.
        page = self.sign_in('avery.letters@example.com').get('/').content.decode()
        names = ('Sam Rivera', 'Dana Cole', 'Maria Rivera', 'Ben Cole')
        self.assertEqual(page.count('progress only'), len(names))
        for name in names:
            self.assertNotIn(name, page)
            self.assertNotIn(name.lower().replace(' ', '-'), page, 'a slug is the name in lower case')

    def test_a_viewer_sees_only_their_own_results_and_cannot_change_anything(self):
        self.sam.post('/people/%s/invite/' % self.maria, {'email': 'maria.view@example.com'})
        viewer = self.sign_in('maria.view@example.com')
        page = viewer.get('/').content.decode()
        self.assertIn('Maria Rivera', page)
        for hidden in ('Sam Rivera', 'Dana Cole', 'Ben Cole'):
            self.assertNotIn(hidden, page)
        self.assertEqual(viewer.get('/people/%s/' % self.maria).status_code, 200)
        self.assertEqual(viewer.get('/people/%s/' % self.slug('Sam Rivera')).status_code, 404)
        self.assertEqual(viewer.post('/people/%s/approval/' % self.maria).status_code, 404)
        self.assertEqual(viewer.get('/relatives/add/').status_code, 404)
        self.assertEqual(viewer.post('/members/invite/', {'first_name': 'X', 'email': 'x@example.com'}).status_code, 404)

    def test_a_viewer_invitation_is_optional_and_makes_no_account_by_itself(self):
        self.assertFalse(accounts.find('maria@example.com'))
        self.assertEqual(Profile.objects.filter(role=Profile.VIEWER).count(), 0)

    def test_signed_out_visitors_go_to_sign_in(self):
        for path in ('/', '/people/%s/' % self.maria, '/relatives/add/', '/people/%s/history/' % self.maria):
            reply = Client().get(path)
            self.assertEqual(reply.status_code, 302, path)
            self.assertIn('/sign-in/', reply['Location'])
