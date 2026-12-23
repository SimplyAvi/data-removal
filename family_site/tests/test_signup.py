"""Sign up with plans, the stand-in checkout and Stop and delete.

Intent: the captain's brief for the sign-up-plans piece of the family site plan, with the join answer open-signup.
Anyone signs up from the Sign up page with a first name, an email and a plan, lists what they agree to behind an
unticked box they must tick, and confirms the email with a 6-digit code before any account or household exists.
Sign-up sends are rate-limited like sign-in. Plans are Do it yourself (free) and We handle it (a monthly price the
administrator sets on a settings page); We handle it shares the household with the administrator and the family's
activity says so. Checkout is a stand-in that charges nothing and says so. Stopping ends every request and deletes the
household's records from a page linked as plainly as Sign up. A new household is sealed to its own member.
Made-up people only.
"""

import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client

from family import household
from family_site.portal import policy
from family_site.portal.models import Activity, Contact, PendingSignup, Profile, Removal, ViewAccess

from .support import OPERATOR_MAILBOX, SiteCase, code_in

User = get_user_model()
DETAILS = {'city': 'Sampleville', 'state': 'California', 'smtp_server': 'smtp.example.com', 'app_password': 'stand-in-app-password-1'}


class Joining(SiteCase):
    def ask(self, client, address, first='Nia', plan='diy', agree=True):
        fields = {'first_name': first, 'email': address, 'plan': plan}
        if agree:
            fields['agree'] = 'on'
        return client.post('/sign-up/', fields)

    def sign_up(self, address='nia.cole@example.com', first='Nia', plan='diy'):
        """Fill in the form, read the code from the mail, type it. Returns a signed-in client."""
        client = Client()
        before = len(mail.outbox)
        self.assertEqual(self.ask(client, address, first, plan).status_code, 302)
        self.assertEqual(len(mail.outbox) - before, 1)
        reply = client.post('/sign-up/code/', {'code': code_in(mail.outbox[-1])})
        self.assertEqual(reply.status_code, 302)
        return client

    def details(self, client, name, address):
        reply = client.post('/me/', dict(DETAILS, name=name, emails=address.replace('@', '.old@'), mailbox=address))
        self.assertEqual(reply.status_code, 302, getattr(reply, 'context', None) and reply.context['form'].errors)


class SignUpPage(Joining):
    def test_the_page_lists_what_you_agree_to_with_an_unticked_box_and_both_plans(self):
        page = Client().get('/sign-up/').content.decode()
        self.assertRegex(page, r'<input type="checkbox" name="agree"\s*>')
        self.assertEqual(re.findall(r'<input[^>]*checked[^>]*>', page), [])
        self.assertEqual(len(re.findall(r'<ol class="agree">.*?</ol>', page, re.S)), 1)
        self.assertIn('Do it yourself', page)
        self.assertIn('We handle it', page)

    def test_the_price_the_administrator_sets_shows_on_sign_up_and_on_plans(self):
        admin = self.sign_in(OPERATOR_MAILBOX)
        self.assertEqual(admin.post('/team/price/', {'price': '12'}).status_code, 302)
        self.assertIn('$12 a month', Client().get('/sign-up/').content.decode())
        self.assertIn('$12 a month', Client().get('/plans/').content.decode())

    def test_only_the_administrator_reaches_the_settings_page_and_sets_the_price(self):
        sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.assertEqual(sam.get('/settings/').status_code, 404)
        self.assertEqual(sam.post('/team/price/', {'price': '1'}).status_code, 404)
        self.assertEqual(self.sign_in(OPERATOR_MAILBOX).get('/settings/').status_code, 200)

    def test_without_an_administrator_the_page_says_sign_up_is_not_open(self):
        User.objects.all().delete()
        page = Client().get('/sign-up/').content.decode()
        self.assertIn('not open yet', page)
        self.assertEqual(Client().post('/sign-up/', {'first_name': 'Nia', 'email': 'nia@example.com', 'plan': 'diy', 'agree': 'on'}).status_code, 200)
        self.assertEqual(mail.outbox, [])


class NothingExistsUntilTheCode(Joining):
    def test_the_form_alone_makes_no_account_and_no_household(self):
        people_before = household.load()[0]['people']
        client = Client()
        self.ask(client, 'nia.cole@example.com')
        self.assertEqual(len(mail.outbox), 1)
        self.assertFalse(User.objects.filter(email='nia.cole@example.com').exists())
        self.assertEqual(household.load()[0]['people'], people_before)
        self.assertEqual(client.get('/').status_code, 302)

    def test_the_box_must_be_ticked(self):
        reply = self.ask(Client(), 'nia.cole@example.com', agree=False)
        self.assertEqual(reply.status_code, 200)
        self.assertIn('Tick the box', reply.content.decode())
        self.assertEqual(mail.outbox, [])
        self.assertEqual(PendingSignup.objects.count(), 0)

    def test_a_plan_must_be_chosen(self):
        reply = Client().post('/sign-up/', {'first_name': 'Nia', 'email': 'nia.cole@example.com', 'agree': 'on'})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(mail.outbox, [])

    def test_three_wrong_codes_end_the_attempt_even_for_the_right_code(self):
        client = Client()
        self.ask(client, 'nia.cole@example.com')
        right = code_in(mail.outbox[0])
        wrong = '000000' if right != '000000' else '111111'
        for _ in range(3):
            client.post('/sign-up/code/', {'code': wrong})
        client.post('/sign-up/code/', {'code': right})
        self.assertFalse(User.objects.filter(email='nia.cole@example.com').exists())
        self.assertEqual(PendingSignup.objects.count(), 0)

    def test_the_right_code_makes_the_account_with_the_chosen_plan_and_the_agreement_time(self):
        client = self.sign_up(plan='we_handle')
        user = User.objects.get(email='nia.cole@example.com')
        self.assertEqual((user.profile.role, user.profile.plan, user.first_name), (Profile.MEMBER, Profile.WE_HANDLE, 'Nia'))
        self.assertIsNotNone(user.profile.agreed_at)
        self.assertEqual(user.profile.person_slug, '')
        self.assertEqual(PendingSignup.objects.count(), 0)
        self.assertEqual(client.get('/me/').status_code, 200)

    def test_a_code_is_stored_only_as_a_digest(self):
        self.ask(Client(), 'nia.cole@example.com')
        self.assertNotIn(code_in(mail.outbox[0]), PendingSignup.objects.get().code_digest)

    def test_an_address_that_has_an_account_gets_a_note_and_no_second_account(self):
        self.ask(Client(), OPERATOR_MAILBOX)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('already have an account', mail.outbox[0].subject.lower())
        self.assertNotRegex(mail.outbox[0].body, r'\b\d{6}\b')
        self.assertEqual(User.objects.filter(email=OPERATOR_MAILBOX).count(), 1)
        self.assertEqual(PendingSignup.objects.count(), 0)


class RateLimited(Joining):
    def test_one_address_gets_three_codes_a_minute(self):
        for _ in range(6):
            self.ask(Client(), 'nia.cole@example.com')
        self.assertEqual(len(mail.outbox), 3)

    def test_one_computer_asking_for_many_addresses_is_stopped_after_twenty_a_minute(self):
        for number in range(24):
            self.ask(Client(), 'guest%d@example.com' % number)
        self.assertEqual(len(mail.outbox), 20)


class PlansAndCheckout(Joining):
    def test_checkout_says_nothing_is_charged_and_is_for_we_handle_it_only(self):
        self.sign_in(OPERATOR_MAILBOX).post('/team/price/', {'price': '12'})
        client = self.sign_up(plan='we_handle')
        reply = client.get('/checkout/')
        self.assertEqual(reply.status_code, 200)
        page = reply.content.decode()
        self.assertIn('Nothing is charged', page)
        self.assertIn('no payment account exists', page)
        self.assertIn('$12 a month', page)
        self.assertEqual(client.post('/checkout/').status_code, 302)
        free = self.sign_up('lee.cole@example.com', 'Lee', 'diy')
        self.assertEqual(free.get('/checkout/').status_code, 302)
        self.assertEqual(Client().get('/checkout/').status_code, 302)

    def test_we_handle_it_shares_the_household_and_the_familys_activity_says_so(self):
        client = self.sign_up(plan='we_handle')
        self.details(client, 'Nia Cole', 'nia.cole@example.com')
        lines = [row.detail for row in Activity.objects.filter(household='nia-cole', kind='plan')]
        self.assertEqual(lines, ["Chose We handle it: the administrator can open Nia's household details"])
        self.assertIn('administrator can open', client.get('/activity/').content.decode())
        self.assertTrue(policy.shares_with_admin('nia-cole'))
        admin = self.sign_in(OPERATOR_MAILBOX)
        self.assertEqual(admin.get('/people/nia-cole/').status_code, 200)

    def test_do_it_yourself_does_not_share_and_the_administrator_sees_progress_only(self):
        client = self.sign_up(plan='diy')
        self.details(client, 'Nia Cole', 'nia.cole@example.com')
        self.assertFalse(policy.shares_with_admin('nia-cole'))
        admin = self.sign_in(OPERATOR_MAILBOX)
        self.assertEqual(admin.get('/people/nia-cole/').status_code, 404)
        self.assertNotIn('Nia Cole', admin.get('/').content.decode())

    def test_signing_up_is_in_the_administrators_activity_without_a_household_name(self):
        self.sign_up(plan='diy')
        rows = Activity.objects.filter(kind='joined')
        self.assertEqual([row.detail for row in rows], ['Signed up and chose Do it yourself'])


class SealedHousehold(Joining):
    def setUp(self):
        super().setUp()
        self.nia = self.sign_up('nia.cole@example.com', 'Nia', 'diy')
        self.details(self.nia, 'Nia Cole', 'nia.cole@example.com')
        self.add_relative(self.nia, 'Ana Cole', 'ana@example.com')
        self.omar = self.sign_up('omar.diaz@example.com', 'Omar', 'we_handle')
        self.details(self.omar, 'Omar Diaz', 'omar.diaz@example.com')
        self.add_relative(self.omar, 'Rosa Diaz', 'rosa@example.com')
        self.old = self.make_member('sam@example.com', 'Sam Rivera')
        self.add_relative(self.old, 'Maria Rivera', 'maria@example.com')

    def test_a_signed_up_member_sees_no_other_household(self):
        others = {'Omar Diaz': 'omar-diaz', 'Rosa Diaz': 'rosa-diaz', 'Sam Rivera': 'sam-rivera', 'Maria Rivera': 'maria-rivera'}
        for client in (self.nia,):
            for slug in others.values():
                self.assertEqual(client.get('/people/%s/' % slug).status_code, 404, slug)
                self.assertEqual(client.get('/people/%s/stop/' % slug).status_code, 404, slug)
                self.assertEqual(client.get('/people/%s/history/' % slug).status_code, 404, slug)
                self.assertEqual(client.get('/people/%s/edit/' % slug).status_code, 404, slug)
                self.assertEqual(client.get('/households/%s/' % policy.opaque(slug)).status_code, 404, slug)
            for page in ('/', '/team/', '/activity/'):
                body = client.get(page).content.decode()
                for name in others:
                    self.assertNotIn(name, body, page)
        self.assertEqual(self.nia.get('/people/ana-cole/').status_code, 200)

    def test_the_other_way_round_too_and_an_earlier_member_cannot_read_a_new_household(self):
        self.assertEqual(self.omar.get('/people/nia-cole/').status_code, 404)
        self.assertEqual(self.omar.get('/people/ana-cole/').status_code, 404)
        self.assertEqual(self.old.get('/people/nia-cole/').status_code, 404)
        self.assertEqual(self.old.get('/people/omar-diaz/').status_code, 404)
        self.assertNotIn('Nia Cole', self.old.get('/').content.decode())

    def test_a_new_household_is_its_own_head_not_the_administrators(self):
        data = household.load()[0]
        self.assertEqual(policy.head_of(data, household.find(data, 'Ana Cole')), 'nia-cole')
        self.assertEqual(policy.head_of(data, household.find(data, 'Nia Cole')), 'nia-cole')

    def test_the_administrator_reads_the_details_of_we_handle_it_only(self):
        admin = self.sign_in(OPERATOR_MAILBOX)
        self.assertEqual(admin.get('/people/omar-diaz/').status_code, 200)
        self.assertEqual(admin.get('/people/nia-cole/').status_code, 404)
        self.assertEqual(admin.get('/people/ana-cole/').status_code, 404)


class StopAndDelete(Joining):
    def setUp(self):
        super().setUp()
        self.nia = self.sign_up('nia.cole@example.com', 'Nia', 'diy')
        self.details(self.nia, 'Nia Cole', 'nia.cole@example.com')
        self.add_relative(self.nia, 'Ana Cole', 'ana@example.com')
        self.omar = self.sign_up('omar.diaz@example.com', 'Omar', 'diy')
        self.details(self.omar, 'Omar Diaz', 'omar.diaz@example.com')
        self.add_relative(self.omar, 'Rosa Diaz', 'rosa@example.com')
        self.nia.post('/people/ana-cole/invite/', {'email': 'ana.view@example.com'})
        self.ana = self.sign_in('ana.view@example.com')
        Removal.objects.create(person_slug='ana-cole', site_key='spokeo', site_name='Spokeo', route='letter', found_on='2026-12-01', found_search='s')
        Removal.objects.create(person_slug='rosa-diaz', site_key='spokeo', site_name='Spokeo', route='letter', found_on='2026-12-01', found_search='s')
        Contact.objects.create(person_slug='nia-cole', kind='call', happened_on='2026-12-01', company='Made Up Co')
        self.folder = Path(household.find(household.load()[0], 'Ana Cole')['home'])
        self.assertTrue(self.folder.is_dir())

    def test_the_page_is_linked_from_the_public_bar_the_footer_and_the_members_menu(self):
        page = Client().get('/about/').content.decode()
        self.assertGreaterEqual(page.count('href="/leave/"'), 2)
        self.assertIn('Stop and delete', page)
        self.assertIn('Sign up', page)
        self.assertIn('href="/leave/"', self.nia.get('/').content.decode())

    def test_a_visitor_can_read_what_stopping_does_and_is_pointed_to_sign_in(self):
        page = Client().get('/leave/').content.decode()
        self.assertIn('Ends every request', page)
        self.assertIn('/sign-in/', page)

    def test_stopping_deletes_the_household_its_records_and_its_accounts_and_leaves_the_other_alone(self):
        page = self.nia.get('/leave/').content.decode()
        self.assertIn('cannot be undone', page)
        self.nia.post('/leave/', {})
        self.assertTrue(User.objects.filter(email='nia.cole@example.com').exists())
        reply = self.nia.post('/leave/', {'confirm': 'on'})
        self.assertEqual(reply.status_code, 302)
        names = [person['name'] for person in household.load()[0]['people']]
        self.assertNotIn('Nia Cole', names)
        self.assertNotIn('Ana Cole', names)
        self.assertIn('Omar Diaz', names)
        self.assertIn('Rosa Diaz', names)
        self.assertFalse(self.folder.exists())
        for address in ('nia.cole@example.com', 'ana.view@example.com'):
            self.assertFalse(User.objects.filter(email=address).exists(), address)
        self.assertEqual(Removal.objects.filter(person_slug='ana-cole').count(), 0)
        self.assertEqual(Contact.objects.filter(person_slug='nia-cole').count(), 0)
        self.assertEqual(Activity.objects.filter(household='nia-cole').count(), 0)
        self.assertEqual(Removal.objects.filter(person_slug='rosa-diaz').count(), 1)
        self.assertEqual(self.omar.get('/people/rosa-diaz/').status_code, 200)
        self.assertEqual(self.nia.get('/').status_code, 302)
        self.assertEqual(self.ana.get('/').status_code, 302)
        self.assertEqual([row.detail for row in Activity.objects.filter(kind='stopped')], ['A household stopped and deleted its records'])

    def test_the_administrator_reads_that_a_household_stopped_but_not_whose(self):
        self.nia.post('/leave/', {'confirm': 'on'})
        page = self.sign_in(OPERATOR_MAILBOX).get('/activity/').content.decode()
        self.assertIn('A household stopped and deleted its records', page)
        self.assertNotIn('Nia', page)
        self.assertNotIn('nia.cole', page)

    def test_a_relative_who_views_a_helper_and_the_administrator_cannot_stop_a_household(self):
        for client in (self.ana, self.sign_in(OPERATOR_MAILBOX)):
            self.assertEqual(client.get('/leave/').status_code, 404)
            self.assertEqual(client.post('/leave/', {'confirm': 'on'}).status_code, 404)
        self.assertIn('Nia Cole', [person['name'] for person in household.load()[0]['people']])

    def test_an_old_sign_in_asks_for_a_fresh_code_before_anything_is_deleted(self):
        session = self.nia.session
        session['signed_in_at'] = 1.0
        session.save()
        reply = self.nia.post('/leave/', {'confirm': 'on'})
        self.assertEqual(reply.status_code, 302)
        self.assertIn('/confirm/', reply['Location'])
        self.assertIn('Nia Cole', [person['name'] for person in household.load()[0]['people']])

    def test_a_member_who_signed_up_but_never_entered_details_can_stop_too(self):
        lee = self.sign_up('lee.park@example.com', 'Lee', 'diy')
        self.assertEqual(lee.post('/leave/', {'confirm': 'on'}).status_code, 302)
        self.assertFalse(User.objects.filter(email='lee.park@example.com').exists())

    def test_a_viewer_who_also_views_another_household_keeps_that_access(self):
        ana = User.objects.get(email='ana.view@example.com')
        ViewAccess.objects.create(user=ana, person_slug='rosa-diaz')
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertTrue(User.objects.filter(email='ana.view@example.com').exists())
        self.assertEqual(list(ViewAccess.objects.filter(user=ana).values_list('person_slug', flat=True)), ['rosa-diaz'])
