"""Sign up with plans, the stand-in checkout and Stop and delete.

Intent: the captain's brief for the sign-up-plans piece of the family site plan, with the join answer open-signup.
Anyone signs up from the Sign up page with a first name, an email, a password they type twice and a plan, lists what
they agree to behind an unticked box they must tick, and the account works at once; the address is confirmed afterwards
by one press of a mailed link. The password follows the approved plan's rules (15 to 64 characters, a refusal list, no
composition rules) and sign-ups are rate-limited. Plans are Do it yourself (free) and We handle it (a monthly price the
administrator sets on a settings page); We handle it shares the household with the administrator and the family's
activity says so. Checkout is a stand-in that charges nothing and says so. Stopping ends every request and deletes the
household's records from a page linked as plainly as Sign up. A new household is sealed to its own member.
Made-up people only.
"""

import os
import re
import subprocess
import sys
import time
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client

import json
from datetime import date, datetime, timedelta
from unittest import mock

from django.utils import timezone

from family import form as family_form, household, paths, report
from family_site.portal import accounts, policy
from family_site.portal.models import Activity, Contact, HelperRequest, Job, Profile, Removal, ViewAccess

from . import tool_files
from .support import OPERATOR_MAILBOX, PASSWORD, SiteCase

User = get_user_model()
ROOT = Path(__file__).resolve().parents[2]
DETAILS = {'city': 'Sampleville', 'state': 'California', 'smtp_server': 'smtp.example.com', 'app_password': 'stand-in-app-password-1'}


class Joining(SiteCase):
    def ask(self, client, address, first='Nia', plan='diy', agree=True, password=PASSWORD, again=None):
        fields = {'first_name': first, 'email': address, 'plan': plan, 'password1': password, 'password2': password if again is None else again}
        if agree:
            fields['agree'] = 'on'
        return client.post('/sign-up/', fields)

    def sign_up(self, address='nia.cole@example.com', first='Nia', plan='diy'):
        """Fill in the form with a password and press Create my account. Returns the client, signed in at once."""
        client = Client()
        reply = self.ask(client, address, first, plan)
        self.assertEqual(reply.status_code, 302, getattr(reply, 'context', None) and reply.context['form'].errors)
        return client

    def details(self, client, name, address):
        reply = client.post('/me/', dict(DETAILS, name=name, emails=address.replace('@', '.old@'), mailbox=address))
        self.assertEqual(reply.status_code, 302, getattr(reply, 'context', None) and reply.context['form'].errors)


class SignUpPage(Joining):
    def test_the_page_lists_what_you_agree_to_with_an_unticked_box_and_both_plans(self):
        page = Client().get('/sign-up/').content.decode()
        self.assertRegex(page, r'<input type="checkbox" name="agree"\s*>')
        # The agreement box is never ticked for the person; only the plan starts chosen.
        self.assertEqual(re.findall(r'<input[^>]*checked[^>]*>', page), ['<input type="radio" name="plan" value="we_handle" checked>'])
        self.assertEqual(len(re.findall(r'<ol class="agree">.*?</ol>', page, re.S)), 1)
        self.assertIn('Do it yourself', page)
        self.assertIn('We handle it', page)

    def test_we_handle_it_is_chosen_first_and_a_link_can_choose_do_it_yourself(self):
        def checked(page):
            return re.findall(r'<input type="radio" name="plan" value="(\w+)" checked', page)
        self.assertEqual(checked(Client().get('/sign-up/').content.decode()), ['we_handle'])
        self.assertEqual(checked(Client().get('/sign-up/?plan=diy').content.decode()), ['diy'])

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


class CreatingTheAccount(Joining):
    def test_the_box_must_be_ticked(self):
        reply = self.ask(Client(), 'nia.cole@example.com', agree=False)
        self.assertEqual(reply.status_code, 200)
        self.assertIn('Tick the box', reply.content.decode())
        self.assertFalse(User.objects.filter(email='nia.cole@example.com').exists())

    def test_a_plan_must_be_chosen(self):
        reply = Client().post('/sign-up/', {'first_name': 'Nia', 'email': 'nia.cole@example.com', 'agree': 'on', 'password1': PASSWORD, 'password2': PASSWORD})
        self.assertEqual(reply.status_code, 200)
        self.assertFalse(User.objects.filter(email='nia.cole@example.com').exists())

    def test_the_account_works_at_once_with_the_chosen_plan_the_agreement_time_and_no_sign_up_code(self):
        client = self.sign_up(plan='we_handle')
        user = User.objects.get(email='nia.cole@example.com')
        self.assertEqual((user.profile.role, user.profile.plan, user.first_name), (Profile.MEMBER, Profile.WE_HANDLE, 'Nia'))
        self.assertIsNotNone(user.profile.agreed_at)
        self.assertEqual(user.profile.person_slug, '')
        self.assertEqual(client.get('/me/').status_code, 200)
        self.assertEqual([m.subject for m in mail.outbox], ['Confirm your email address'])
        self.assertNotRegex(mail.outbox[0].body, r'\b\d{6}\b')

    def test_the_password_signs_them_in_later_and_is_kept_only_as_argon2id(self):
        self.sign_up()
        user = User.objects.get(email='nia.cole@example.com')
        self.assertTrue(user.password.startswith('argon2$argon2id$'))
        self.assertNotIn(PASSWORD, user.password)
        self.assertEqual(Client().post('/sign-in/', {'login': 'nia.cole@example.com', 'password': PASSWORD}).status_code, 302)

    def test_the_two_passwords_must_match(self):
        reply = self.ask(Client(), 'nia.cole@example.com', again=PASSWORD + 'x')
        self.assertContains(reply, 'The two passwords are not the same.')
        self.assertFalse(User.objects.filter(email='nia.cole@example.com').exists())

    def test_a_password_of_fourteen_characters_is_refused_and_fifteen_is_taken(self):
        short = self.ask(Client(), 'nia.cole@example.com', password='-'.join(['orchard', 'lamp', 'x']))
        self.assertContains(short, 'at least 15 characters')
        self.assertFalse(User.objects.filter(email='nia.cole@example.com').exists())
        self.assertEqual(self.ask(Client(), 'nia.cole@example.com', password='-'.join(['orchard', 'lamp', 'xy'])).status_code, 302)

    def test_a_password_of_sixty_four_characters_is_taken_and_sixty_five_refused_with_no_other_rule(self):
        long_enough = 'orchard' * 9 + 'x'
        self.assertEqual(len(long_enough), 64)
        self.assertEqual(self.ask(Client(), 'a.b@example.com', password=long_enough).status_code, 302)
        self.assertContains(self.ask(Client(), 'c.d@example.com', password=long_enough + 'x'), 'at most 64 characters')
        # All lower case letters, no digit and no symbol: no composition rule applies.
        self.assertEqual(self.ask(Client(), 'e.f@example.com', password=''.join(['orchardlamp', 'windowriver'])).status_code, 302)

    def test_a_common_password_is_refused(self):
        reply = self.ask(Client(), 'nia.cole@example.com', password=''.join(['1q2w3e4r5t', '6y7u8i9o0p']))
        self.assertContains(reply, 'too common')

    def test_a_password_with_the_persons_own_name_or_address_or_a_word_of_the_site_is_refused(self):
        for password in ('willa-and-the-orchard-lamp', 'nia.cole-lamp-window', 'the-family-orchard-window'):
            reply = self.ask(Client(), 'nia.cole@example.com', first='Willa', password=password)
            self.assertContains(reply, 'contains your name, your email address or a word of this site', msg_prefix=password)
        self.assertFalse(User.objects.filter(email='nia.cole@example.com').exists())

    def test_a_password_found_in_a_leak_is_refused_and_one_that_is_not_is_taken(self):
        self.assertContains(self.ask(Client(), 'nia.cole@example.com', password='-'.join(['made', 'up', 'leaked', 'password', '1'])), 'leaked passwords')
        self.assertEqual(self.ask(Client(), 'nia.cole@example.com').status_code, 302)

    def test_an_address_that_has_an_account_is_told_so_and_gets_no_second_account_or_mail(self):
        reply = self.ask(Client(), OPERATOR_MAILBOX)
        self.assertContains(reply, 'That address already has an account. Sign in, press Forgot your password, or, if an invitation link ran out, ask whoever invited you to invite you again.')
        self.assertEqual(User.objects.filter(email=OPERATOR_MAILBOX).count(), 1)
        self.assertEqual(mail.outbox, [])

    def test_signing_up_makes_no_household_record_until_their_own_details_are_entered(self):
        people_before = household.load()[0]['people']
        self.sign_up()
        self.assertEqual(household.load()[0]['people'], people_before)


class RateLimited(Joining):
    def test_one_computer_signing_up_is_stopped_after_five_a_minute(self):
        for number in range(8):
            self.ask(Client(), 'guest%d@example.com' % number)
        self.assertEqual(User.objects.filter(email__startswith='guest').count(), 5)


class TheAddressIsConfirmedByOnePress(Joining):
    def test_when_the_confirmation_mail_cannot_go_out_the_account_still_stands_with_a_notice_and_its_activity(self):
        with self.settings(EMAIL_BACKEND='family_site.tests.support.RefusingBackend'):
            client = Client()
            reply = self.ask(client, 'nia.cole@example.com')
        self.assertEqual(reply.status_code, 302)
        self.assertIn('did not go out', client.get('/me/', follow=True).content.decode())
        user = User.objects.get(email='nia.cole@example.com')
        self.assertFalse(accounts.is_confirmed(user))
        self.assertTrue(Activity.objects.filter(actor=user, kind='joined').exists())
        self.assertContains(client.get('/me/address/'), 'Mail')

    def confirm_link(self):
        return re.search(r'/confirm-email/[\w:-]+/', mail.outbox[-1].body).group(0)

    def test_the_mail_carries_one_link_and_pressing_it_confirms_the_address(self):
        client = self.sign_up()
        user = User.objects.get(email='nia.cole@example.com')
        self.assertFalse(accounts.is_confirmed(user))
        link = self.confirm_link()
        page = client.get(link)
        self.assertContains(page, 'Yes, confirm it')
        self.assertFalse(accounts.is_confirmed(user), 'opening the link alone confirms nothing; the press does')
        client.post(link)
        self.assertTrue(accounts.is_confirmed(user))

    def test_a_reminder_with_a_fix_it_link_shows_on_the_members_pages_until_confirmed(self):
        client = self.sign_up()
        self.assertContains(client.get('/me/'), 'Confirm your address')
        self.assertContains(client.get('/me/'), '/me/address/')
        client.post(self.confirm_link())
        self.assertNotContains(client.get('/me/'), 'Confirm your address')

    def test_the_link_works_just_inside_three_days_and_not_just_after(self):
        client = self.sign_up()
        link = self.confirm_link()
        user = User.objects.get(email='nia.cole@example.com')
        # allauth's signed link counts its age with time.time(), not Django's clock.
        issued = time.time()
        with mock.patch('time.time', return_value=issued + 3 * 86400 + 60):
            client.post(link)
        self.assertFalse(accounts.is_confirmed(user), 'three days and a minute')
        with mock.patch('time.time', return_value=issued + 3 * 86400 - 60):
            client.post(link)
        self.assertTrue(accounts.is_confirmed(user), 'three days less a minute')

    def test_a_mistyped_address_can_be_fixed_with_the_password_and_the_link_goes_to_the_new_one(self):
        client = self.sign_up('nia.colle@example.com')
        mail.outbox.clear()
        wrong = client.post('/me/address/', {'step': 'change', 'email': 'nia.cole@example.com', 'password': 'not-the-password-at-all'})
        self.assertContains(wrong, 'That password is not right.')
        client.post('/me/address/', {'step': 'change', 'email': 'nia.cole@example.com', 'password': PASSWORD})
        self.assertEqual([m.to for m in mail.outbox], [['nia.cole@example.com']])
        user = User.objects.get(email='nia.cole@example.com')
        self.assertEqual(user.username, 'nia.cole@example.com')
        self.assertFalse(accounts.is_confirmed(user))

    def test_an_address_already_confirmed_cannot_be_changed_here(self):
        client = self.sign_up()
        client.post(self.confirm_link())
        self.assertEqual(client.post('/me/address/', {'step': 'change', 'email': 'other@example.com', 'password': PASSWORD}).status_code, 302)
        self.assertEqual(User.objects.get(pk=User.objects.get(email='nia.cole@example.com').pk).email, 'nia.cole@example.com')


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
        lines = [row.detail for row in Activity.objects.filter(household=self.slug('Nia Cole'), kind='plan')]
        self.assertEqual(lines, ["Chose We handle it: the administrator can open Nia's household details"])
        self.assertIn('administrator can open', client.get('/activity/').content.decode())
        self.assertTrue(policy.shares_with_admin(self.slug('Nia Cole')))
        admin = self.sign_in(OPERATOR_MAILBOX)
        self.assertEqual(admin.get('/people/%s/' % self.slug('Nia Cole')).status_code, 200)

    def test_do_it_yourself_does_not_share_and_the_administrator_sees_progress_only(self):
        client = self.sign_up(plan='diy')
        self.details(client, 'Nia Cole', 'nia.cole@example.com')
        self.assertFalse(policy.shares_with_admin(self.slug('Nia Cole')))
        admin = self.sign_in(OPERATOR_MAILBOX)
        self.assertEqual(admin.get('/people/%s/' % self.slug('Nia Cole')).status_code, 404)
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
        others = {name: self.slug(name) for name in ('Omar Diaz', 'Rosa Diaz', 'Sam Rivera', 'Maria Rivera')}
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
        self.assertEqual(self.nia.get('/people/%s/' % self.slug('Ana Cole')).status_code, 200)

    def test_the_other_way_round_too_and_an_earlier_member_cannot_read_a_new_household(self):
        self.assertEqual(self.omar.get('/people/%s/' % self.slug('Nia Cole')).status_code, 404)
        self.assertEqual(self.omar.get('/people/%s/' % self.slug('Ana Cole')).status_code, 404)
        self.assertEqual(self.old.get('/people/%s/' % self.slug('Nia Cole')).status_code, 404)
        self.assertEqual(self.old.get('/people/%s/' % self.slug('Omar Diaz')).status_code, 404)
        self.assertNotIn('Nia Cole', self.old.get('/').content.decode())

    def test_a_new_household_is_its_own_head_not_the_administrators(self):
        data = household.load()[0]
        self.assertEqual(policy.head_of(data, household.find(data, 'Ana Cole')), self.slug('Nia Cole'))
        self.assertEqual(policy.head_of(data, household.find(data, 'Nia Cole')), self.slug('Nia Cole'))

    def test_the_administrator_reads_the_details_of_we_handle_it_only(self):
        admin = self.sign_in(OPERATOR_MAILBOX)
        self.assertEqual(admin.get('/people/%s/' % self.slug('Omar Diaz')).status_code, 200)
        self.assertEqual(admin.get('/people/%s/' % self.slug('Nia Cole')).status_code, 404)
        self.assertEqual(admin.get('/people/%s/' % self.slug('Ana Cole')).status_code, 404)


class StopAndDelete(Joining):
    def setUp(self):
        super().setUp()
        self.nia = self.sign_up('nia.cole@example.com', 'Nia', 'diy')
        self.details(self.nia, 'Nia Cole', 'nia.cole@example.com')
        self.add_relative(self.nia, 'Ana Cole', 'ana@example.com')
        self.omar = self.sign_up('omar.diaz@example.com', 'Omar', 'diy')
        self.details(self.omar, 'Omar Diaz', 'omar.diaz@example.com')
        self.add_relative(self.omar, 'Rosa Diaz', 'rosa@example.com')
        # The household record is gone after a stop, so each folder name is read while it is there.
        self.nia_slug, self.ana_slug, self.omar_slug, self.rosa_slug = (
            self.slug(name) for name in ('Nia Cole', 'Ana Cole', 'Omar Diaz', 'Rosa Diaz'))
        self.nia.post('/people/%s/invite/' % self.ana_slug, {'email': 'ana.view@example.com'})
        self.ana = self.sign_in('ana.view@example.com')
        Removal.objects.create(person_slug=self.ana_slug, site_key='spokeo', site_name='Spokeo', route='letter', found_on='2026-12-01', found_search='s')
        Removal.objects.create(person_slug=self.rosa_slug, site_key='spokeo', site_name='Spokeo', route='letter', found_on='2026-12-01', found_search='s')
        Contact.objects.create(person_slug=self.nia_slug, kind='call', happened_on='2026-12-01', company='Made Up Co')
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
        self.assertEqual(Removal.objects.filter(person_slug=self.ana_slug).count(), 0)
        self.assertEqual(Contact.objects.filter(person_slug=self.nia_slug).count(), 0)
        self.assertEqual(Activity.objects.filter(household=self.nia_slug).count(), 0)
        self.assertEqual(Removal.objects.filter(person_slug=self.rosa_slug).count(), 1)
        self.assertEqual(self.omar.get('/people/%s/' % self.rosa_slug).status_code, 200)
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

    def test_an_old_sign_in_asks_for_the_password_again_before_anything_is_deleted(self):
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

    def test_a_stop_with_no_details_leaves_older_reports_and_combined_forms_byte_for_byte_alone(self):
        root = self._printed_files()
        old = root / 'reports' / '2026-Q3.html'
        old.write_text('<p>Omar Diaz, counts as they stood in that quarter</p>')
        combined = root / 'forms' / 'all.html'
        combined.write_text('<p>Omar Diaz combined</p>')
        lee = self.sign_up('lee.park@example.com', 'Lee', 'diy')
        lee.post('/leave/', {'confirm': 'on'})
        self.assertEqual(old.read_text(), '<p>Omar Diaz, counts as they stood in that quarter</p>')
        self.assertEqual(combined.read_text(), '<p>Omar Diaz combined</p>')

    def test_a_helper_account_ends_with_the_household_and_cannot_stop_it(self):
        helper = accounts.create_helper('nia.helper@example.com', User.objects.get(email='nia.cole@example.com'), self.operator)
        self.assertEqual(self.sign_in('nia.helper@example.com').get('/leave/').status_code, 404)
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertFalse(User.objects.filter(pk=helper.pk).exists())

    def test_stopping_with_no_details_leaves_every_other_line_of_activity_alone(self):
        Activity.objects.create(kind='opened', household=self.omar_slug, person_slug=self.rosa_slug, actor_email='former.admin@example.com')
        Activity.objects.create(kind='opened', household='', detail='site wide')
        before = sorted(Activity.objects.exclude(actor_email='lee.park@example.com').values_list('pk', flat=True))
        lee = self.sign_up('lee.park@example.com', 'Lee', 'diy')
        lee.post('/leave/', {'confirm': 'on'})
        after = sorted(Activity.objects.filter(pk__in=before).values_list('pk', flat=True))
        self.assertEqual(after, before)
        self.assertEqual(Activity.objects.filter(actor_email='lee.park@example.com').count(), 0)

    def test_a_former_administrators_lines_in_other_households_survive(self):
        mine = Activity.objects.create(kind='opened', household=self.nia_slug, person_slug=self.nia_slug, actor_email='former.admin@example.com')
        theirs = Activity.objects.create(kind='opened', household=self.omar_slug, person_slug=self.rosa_slug, actor_email='former.admin@example.com')
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertFalse(Activity.objects.filter(pk=mine.pk).exists())
        self.assertTrue(Activity.objects.filter(pk=theirs.pk).exists())

    def _printed_files(self):
        data = household.load()[0]
        data['people'] = [dict(person, home=person.get('home', '')) for person in data['people']]
        family_form.write_all(data)
        report.write(data, date(2026, 12, 1))
        root = paths.data_root()
        (root / 'broker-search' / self.ana_slug).mkdir(parents=True)
        (root / 'broker-search' / self.ana_slug / 'one.png').write_bytes(b'x')
        return root

    def test_the_combined_forms_and_the_quarterly_report_are_written_again_without_the_deleted_people(self):
        root = self._printed_files()
        combined, quarterly = root / 'forms' / 'all.html', root / 'reports' / '2026-Q4.html'
        self.assertIn('Ana Cole', combined.read_text())
        self.assertIn('Ana Cole', quarterly.read_text())
        self.nia.post('/leave/', {'confirm': 'on'})
        for file in (combined, quarterly):
            text = file.read_text()
            self.assertNotIn('Ana Cole', text, file.name)
            self.assertNotIn('Nia Cole', text, file.name)
            self.assertIn('Omar Diaz', text, file.name)
        self.assertFalse((root / 'forms' / 'ana-cole.html').exists())
        self.assertFalse((root / 'broker-search' / self.ana_slug).exists())

    def test_an_unreadable_report_is_a_note_and_the_rest_of_the_stop_still_finishes(self):
        root = self._printed_files()
        (root / 'reports' / 'notes-Q.html').write_text('Ana Cole')
        reply = self.nia.post('/leave/', {'confirm': 'on'}, follow=True)
        self.assertEqual(reply.status_code, 200)
        self.assertIn('notes-Q.html', reply.content.decode())
        self.assertFalse(User.objects.filter(email='nia.cole@example.com').exists())
        self.assertNotIn('Ana Cole', (root / 'reports' / '2026-Q4.html').read_text())

    def test_a_relative_added_while_the_stop_runs_is_deleted_with_the_household(self):
        from family_site.portal import leaving
        real = leaving._delete_records

        def with_a_late_relative(*args):
            real(*args)
            self.add_relative(self.nia, 'Late Cole', 'late@example.com')
        with mock.patch.object(leaving, '_delete_records', with_a_late_relative):
            self.nia.post('/leave/', {'confirm': 'on'})
        self.assertNotIn('Late Cole', [person['name'] for person in household.load()[0]['people']])

    def _save_results(self):
        """The real formats: results.json counts by folder name, and the tool's state.json in each person's own
        people-search folder, keyed by site alone because each person's config holds only them."""
        from family import ps_install, ps_run
        self.counts = {'found': 2, 'submitted': 1, 'confirmed': 0, 'needs_you': 0, 'needs_sites': []}
        ps_run.save_results({'first_run_on': '2026-12-01', 'last_verify_on': '2026-12-01', 'failed_steps': [],
                             'people': {self.ana_slug: self.counts, self.nia_slug: self.counts, self.rosa_slug: self.counts}})
        self.entry = {'outcome': 'found', 'at': '2026-12-01T10:00:00Z', 'lastSuccess': '2026-12-01T10:00:00Z'}
        for slug in (self.ana_slug, self.nia_slug, self.rosa_slug):
            paths.private_file(ps_install.person_home(slug) / 'state.json',
                               json.dumps({'scans': {'Spokeo': self.entry}, 'optOuts': {'Spokeo': self.entry}}))
        return ps_run

    def _assert_only_rosa_is_left(self, ps_run):
        from family import ps_install
        self.assertEqual(ps_run.load_results()['people'], {self.rosa_slug: self.counts})
        self.assertEqual(ps_run.load_results()['first_run_on'], '2026-12-01')
        folders = ps_install.person_home_path(self.rosa_slug).parent
        self.assertEqual(sorted(path.name for path in folders.iterdir()), [self.rosa_slug])
        self.assertEqual(json.loads((folders / self.rosa_slug / 'state.json').read_text()),
                         {'scans': {'Spokeo': self.entry}, 'optOuts': {'Spokeo': self.entry}})

    def test_the_saved_people_search_results_of_the_deleted_people_go_and_the_others_stay(self):
        ps_run = self._save_results()
        self.nia.post('/leave/', {'confirm': 'on'})
        self._assert_only_rosa_is_left(ps_run)

    def test_stopping_leaves_the_people_search_results_of_namesakes_in_another_household(self):
        # The captain's words (DAR-68): results were keyed "Broker|First Last", so Ana Cole and Ana B Cole in different
        # households shared one entry, and either one's Stop and delete forgot both people's results.
        from family import ps_install, ps_run
        self.add_relative(self.nia, 'Ana B Cole', 'ana.b@example.com')
        self.add_relative(self.omar, 'Ana Cole', 'ana.diaz@example.com')
        data = household.load()[0]
        ana_b = household.find(data, 'Ana B Cole')['slug']
        omars_ana = next(person['slug'] for person in data['people'] if person['name'] == 'Ana Cole' and person['slug'] != self.ana_slug)
        counts = {'found': 1, 'submitted': 1, 'confirmed': 0, 'needs_you': 0, 'needs_sites': []}
        ps_run.save_results({'people': {slug: counts for slug in (self.ana_slug, ana_b, omars_ana)}})
        state = {'optOuts': {'Spokeo': {'lastSuccess': '2026-12-01T10:00:00Z'}}}
        for slug in (self.ana_slug, ana_b, omars_ana):
            paths.private_file(ps_install.person_home(slug) / 'state.json', json.dumps(state))
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertEqual(ps_run.load_results()['people'], {omars_ana: counts})
        self.assertEqual(json.loads((ps_install.person_home_path(omars_ana) / 'state.json').read_text()), state)
        for slug in (self.ana_slug, ana_b):
            self.assertFalse(ps_install.person_home_path(slug).exists(), slug)

    def test_the_record_everyone_shared_is_handed_out_first_so_only_the_deleted_peoples_share_goes(self):
        # A people-search folder from before each person had their own: one state.json keyed "Site|First Last", and a
        # bare "Site" record from when its config held one person, who may be one of the people deleted.
        from family import ps_install, ps_state
        entry = {'lastSuccess': '2026-12-01T10:00:00Z'}
        paths.private_file(ps_install.home_dir() / 'state.json', json.dumps({
            'optOuts': {'Spokeo': entry, 'Spokeo|Ana Cole': entry, 'Spokeo|Nia Cole': entry, 'Spokeo|Rosa Diaz': entry},
            'scans': {}}))
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertEqual(json.loads(ps_state.state_file(self.rosa_slug).read_text()), {'optOuts': {'Spokeo': entry}, 'scans': {}})
        for slug in (self.ana_slug, self.nia_slug):
            self.assertFalse(ps_install.person_home_path(slug).exists(), slug)
        self.assertEqual(json.loads(ps_state.set_aside_file().read_text())['optOuts'], {'Spokeo|Rosa Diaz': entry})

    def test_the_shared_config_goes_and_the_shared_journals_keep_only_the_people_who_stay(self):
        # A pass from before each person had a folder ran everyone from the shared one: its encrypted config lists
        # everyone who could run, and its journals name a person on each result line. Omar's household adds Ana B Cole,
        # whose first and last names are Ana's, so a line naming Ana Cole may be the deleted Ana's and goes too, as does
        # the line a crash cut short.
        from family import ps_install, ps_state
        self.add_relative(self.omar, 'Ana B Cole', 'ana.b@example.com')
        lines = [tool_files.HEADER, tool_files.result_line('Nia Cole'), tool_files.result_line('Rosa Diaz'),
                 tool_files.result_line('Ana Cole'), tool_files.result_line('Omar Diaz', 'Spokeo'), tool_files.end_line(4)]
        torn = tool_files.result_line('Ana Cole', 'Spokeo')[:60]
        tool_files.leave_shared_pass(ps_install.home_dir(), {
            'run-2026-12-01T15-00-00.jsonl': '\n'.join(lines) + '\n' + torn,
            'run-2026-11-01T15-00-00.jsonl': '\n'.join([tool_files.HEADER, tool_files.result_line('Nia Cole'), tool_files.end_line(1)]) + '\n'})
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertFalse(ps_state.shared_config().exists())
        self.assertEqual([file.name for file in ps_state.shared_journals()], ['run-2026-12-01T15-00-00.jsonl'])
        self.assertEqual(ps_state.shared_journals()[0].read_text().splitlines(), [lines[0], lines[2], lines[4], lines[5]])

    def test_the_shared_summaries_audits_snapshots_checkpoint_and_state_copy_keep_only_what_names_the_people_who_stay(self):
        # Intent (this task's goal): after Stop and delete, the shared folder holds nothing naming the deleted people, so
        # the run summaries, audit reports, page snapshots, resume checkpoint and state.json.bak a pass left there go or
        # are cut. Rosa stays and Nia is deleted. A summary naming only Nia goes, one naming Rosa keeps just her entry, an
        # audit naming Nia goes whole while one naming only Rosa stays, and the snapshots and checkpoint go. The copy of
        # the state keeps only Rosa's record.
        from family import ps_install, ps_state
        rosa_line, nia_line = tool_files.result_line('Rosa Diaz'), tool_files.result_line('Nia Cole')
        logs = ps_install.home_dir() / 'logs'
        paths.private_file(logs / 'run-2026-12-01T15-00-00.json', tool_files.run_summary([nia_line, rosa_line]))
        paths.private_file(logs / 'run-2026-11-01T15-00-00.json', tool_files.run_summary([nia_line]))
        paths.private_file(logs / 'audit-2026-12-01T15-00-00.md', tool_files.audit_report(['Nia Cole (nia.cole@example.com)', 'Rosa Diaz (omar.diaz@example.com)']))
        paths.private_file(logs / 'audit-2026-10-01T15-00-00.md', tool_files.audit_report(['Rosa Diaz (omar.diaz@example.com)']))
        paths.private_file(logs / 'snapshots' / 'Spokeo-2026-12-01T15-00-01-000Z.png', 'a picture of a page naming Nia Cole')
        paths.private_file(ps_install.home_dir() / 'state.json.checkpoint', '{"phase":"generic","personIndex":0,"key":"Spokeo","index":3}\n')
        entry = {'lastSuccess': '2026-12-01T10:00:00Z'}
        paths.private_file(ps_install.home_dir() / 'state.json.bak', json.dumps({
            'optOuts': {'Spokeo|Nia Cole': entry, 'Spokeo|Rosa Diaz': entry}, 'scans': {}}))
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertEqual([file.name for file in ps_state.shared_summaries()], ['run-2026-12-01T15-00-00.json'])
        self.assertEqual(json.loads(ps_state.shared_summaries()[0].read_text())['succeeded'], [json.loads(rosa_line)])
        self.assertEqual([file.name for file in ps_state.shared_audits()], ['audit-2026-10-01T15-00-00.md'])
        self.assertFalse(ps_state.shared_snapshots().exists())
        self.assertFalse(ps_state.shared_checkpoint().exists())
        self.assertEqual(json.loads(ps_state.shared_backup().read_text()), {'optOuts': {'Spokeo|Rosa Diaz': entry}, 'scans': {}})

    def test_a_shared_journal_line_under_a_name_a_deleted_person_had_goes_though_someone_who_stays_has_it_now(self):
        # Intent: the goal that after Stop and delete the folder the passes once shared keeps nothing filed under a name
        # a deleted person had before a rename, for the journals and summaries, which keep a line only when it names
        # someone who stays and none of the deleted people. A pass from the shared folder named Ana as Ana Cole; Nia
        # then renames Ana to Ana Marsh, and Omar's household adds an Ana Cole of its own. The Ana Cole line may be the
        # deleted Ana's, so it goes, and Rosa's stays.
        from family import ps_install, ps_state
        self.assertEqual(self.nia.post('/people/%s/edit/' % self.ana_slug, {
            'name': 'Ana Marsh', 'city': 'Sampleville', 'state': 'California', 'emails': 'ana.known@example.com'}).status_code, 302)
        self.add_relative(self.omar, 'Ana Cole', 'ana.diaz@example.com')
        lines = [tool_files.HEADER, tool_files.result_line('Ana Cole'), tool_files.result_line('Rosa Diaz'), tool_files.end_line(2)]
        tool_files.leave_shared_pass(ps_install.home_dir(), {'run-2026-12-01T15-00-00.jsonl': '\n'.join(lines) + '\n'})
        paths.private_file(ps_install.home_dir() / 'logs' / 'run-2026-12-01T15-00-00.json', tool_files.run_summary(lines[1:3]))
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertEqual(ps_state.shared_journals()[0].read_text().splitlines(), [lines[0], lines[2], lines[3]])
        self.assertEqual(json.loads(ps_state.shared_summaries()[0].read_text())['succeeded'], [json.loads(lines[2])])

    def test_a_shared_record_under_a_deleted_persons_name_stamped_for_a_namesake_who_stays_stays(self):
        # Intent: the goal that Stop and delete keeps no set-aside record under a deleted person's name whose fingerprint
        # stamp names nobody who stays, so one stamped for someone who stays is theirs and stays. Omar's household has an
        # Ana Cole of its own. The tool kept one Spokeo record for both Anas, keyed "Spokeo|Ana Cole", and stamped it for
        # the one it last wrote for, Omar's Ana, so Nia's stop leaves it in the set-aside copy and the copy from before
        # the last save.
        from family import ps_install, ps_state
        from tests.test_family_people_search import tool_fingerprint
        self.add_relative(self.omar, 'Ana Cole', 'ana.diaz@example.com', zip_code='94110')
        omars_ana = {'lastSuccess': '2026-12-01T10:00:00Z', 'fp': tool_fingerprint('Ana', 'Cole', '94110', 'omar.diaz@example.com')}
        rosa = {'lastSuccess': '2026-12-01T10:01:00Z'}
        shared = {'optOuts': {'Spokeo|Ana Cole': omars_ana, 'Spokeo|Rosa Diaz': rosa}, 'scans': {}}
        paths.private_file(ps_install.home_dir() / 'state.json', json.dumps(shared))
        paths.private_file(ps_install.home_dir() / 'state.json.bak', json.dumps(shared))
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertEqual(json.loads(ps_state.set_aside_file().read_text()), shared)
        self.assertEqual(json.loads(ps_state.shared_backup().read_text()), shared)

    def test_the_browser_profiles_of_the_deleted_people_go_even_from_older_details_and_the_others_stay(self):
        # A stop removes each deleted person's Chromium profile from the browser folder every pass gives the tool,
        # which holds the history and cookies of the people-search sites visited for them, and Rosa, who stays, keeps
        # hers. The tool names a profile by the details its pass gave, so the one Ana's passes used before her phone
        # was added goes too.
        from family import ps_config
        ana = {'name': 'Ana Cole', 'city': 'Sampleville', 'state': 'California', 'emails': 'ana.known@example.com',
               'approval_email': 'ana@example.com', 'zip_code': '94105'}
        for client, slug, fields in (
                (self.nia, self.nia_slug, {'name': 'Nia Cole', 'city': 'Sampleville', 'state': 'California',
                                           'emails': 'nia.cole.old@example.com', 'zip_code': '94105'}),
                (self.nia, self.ana_slug, ana), (self.nia, self.ana_slug, dict(ana, phone='4155550123')),
                (self.omar, self.rosa_slug, {'name': 'Rosa Diaz', 'city': 'Sampleville', 'state': 'California',
                                             'emails': 'rosa.known@example.com', 'approval_email': 'rosa@example.com',
                                             'zip_code': '94110', 'phone': '4155550188'})):
            self.assertEqual(client.post('/people/%s/edit/' % slug, fields).status_code, 302, slug)
        rosa = household.find(household.load()[0], 'Rosa Diaz')
        folder = Path(ps_config.build([rosa])['profileDir'])
        rosas = tool_files.PROFILES['Rosa Diaz, 94110, omar.diaz@example.com, 4155550188']
        for name in ('Nia Cole, 94105, nia.cole@example.com', 'Ana Cole, 94105, nia.cole@example.com',
                     'Ana Cole, 94105, nia.cole@example.com, 4155550123', 'Rosa Diaz, 94110, omar.diaz@example.com, 4155550188'):
            paths.private_dir(folder / tool_files.PROFILES[name] / 'Default')
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertEqual([path.name for path in folder.iterdir()], [rosas])

    def test_the_results_are_forgotten_even_when_a_report_cannot_be_rewritten(self):
        ps_run = self._save_results()
        self._printed_files()
        with mock.patch('family_site.portal.leaving.report.write', side_effect=ValueError('bad state')):
            reply = self.nia.post('/leave/', {'confirm': 'on'}, follow=True)
        self.assertIn('could not be rewritten', reply.content.decode())
        self._assert_only_rosa_is_left(ps_run)

    def test_a_report_written_before_a_rename_is_rewritten_too(self):
        root = self._printed_files()
        old = root / 'reports' / '2026-Q3.html'
        old.write_text('<p>Ana Before-Rename and Ana O&#x27;Neil</p>')
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertNotIn('Ana Before-Rename', old.read_text())
        self.assertIn('Omar Diaz', old.read_text())

    def test_when_nobody_is_left_the_combined_forms_and_every_report_are_deleted_not_rewritten(self):
        from family_site.portal import leaving
        root = self._printed_files()
        with mock.patch.object(leaving.household, 'load', return_value=({'people': []}, None)), \
                mock.patch.object(leaving.report, 'write') as rewritten:
            notes = leaving._rewrite_shared_files(root)
        self.assertEqual(notes, [])
        rewritten.assert_not_called()
        self.assertFalse((root / 'forms' / 'all.html').exists())
        self.assertEqual(list((root / 'reports').glob('*.html')), [])

    def test_a_run_that_is_going_blocks_the_button_on_the_server_not_only_on_the_page(self):
        Job.objects.create(kind='search', person_slug=self.ana_slug, state='running')
        self.assertIn('has not finished', self.nia.post('/leave/', {'confirm': 'on'}, follow=True).content.decode())
        self.assertTrue(User.objects.filter(email='nia.cole@example.com').exists())
        self.assertTrue(self.folder.exists())

    def test_a_launchd_run_that_takes_the_household_after_the_page_checked_still_stops_the_stop(self):
        # The weekly run and the people-search pass are launchd jobs with no Job row; each holds the household as here.
        from family import holds
        from family_site.portal import leaving
        with holds.Runs() as run:
            self.assertEqual(run.current(self.ana_slug)[0]['name'], 'Ana Cole')
            idle = dict(leaving.counts(User.objects.get(email='nia.cole@example.com')), running=False)
            with mock.patch.object(leaving, 'counts', return_value=idle):
                page = self.nia.post('/leave/', {'confirm': 'on'}, follow=True).content.decode()
        self.assertIn('has not finished', page)
        self.assertTrue(User.objects.filter(email='nia.cole@example.com').exists())
        self.assertIn('Ana Cole', [person['name'] for person in household.load()[0]['people']])
        self.assertEqual(Removal.objects.filter(person_slug=self.ana_slug).count(), 1)
        self.assertTrue(self.folder.exists())

    def test_a_finished_stop_leaves_no_hold_file_named_after_the_household(self):
        from family import holds
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertFalse(User.objects.filter(email='nia.cole@example.com').exists())
        self.assertFalse(holds.path(self.nia_slug).exists())

    def test_a_run_left_running_by_a_restart_does_not_hold_the_button_forever(self):
        job = Job.objects.create(kind='search', person_slug=self.ana_slug, state='running')
        Job.objects.filter(pk=job.pk).update(created=timezone.now() - timedelta(hours=2))
        self.assertNotIn('has not finished', self.nia.get('/leave/').content.decode())
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertFalse(User.objects.filter(email='nia.cole@example.com').exists())
        self.assertFalse(Job.objects.filter(person_slug=self.ana_slug).exists())

    def test_a_failure_while_deleting_rows_changes_nothing_and_pressing_again_finishes(self):
        with mock.patch('family_site.portal.leaving.Activity') as broken:
            broken.objects.filter.side_effect = RuntimeError('disk full')
            with self.assertRaises(RuntimeError):
                self.nia.post('/leave/', {'confirm': 'on'})
        self.assertEqual(Removal.objects.filter(person_slug=self.ana_slug).count(), 1)
        self.assertTrue(self.folder.exists())
        self.assertIn('Ana Cole', [person['name'] for person in household.load()[0]['people']])
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertEqual(Removal.objects.filter(person_slug=self.ana_slug).count(), 0)
        self.assertFalse(self.folder.exists())
        self.assertFalse(User.objects.filter(email='nia.cole@example.com').exists())

    def _monday_run(self):
        """The Monday run as launchd starts it: `family.py run` in a process of its own, its output appended to the two
        logs its job names. The letters tool is the stand-in the site's tests use."""
        from family import job_logs
        logs = paths.private_dir(job_logs.folder())
        printed, problems = job_logs.WEEKLY
        with open(str(logs / printed), 'a') as out, open(str(logs / problems), 'a') as err:
            subprocess.run([sys.executable, str(ROOT / 'family.py'), 'run'], cwd=str(ROOT), env=dict(os.environ),
                           stdout=out, stderr=err, check=True)
        return logs

    def test_the_jobs_logs_lose_every_line_naming_the_deleted_people_and_their_monday_turns(self):
        # Intent (this task's goal): after Stop and delete, the logs launchd keeps for the Monday run and the monthly
        # people-search pass no longer name the deleted people, Nia and Ana, and Omar's and Rosa's lines stay. The
        # Monday run is the real one. The other lines are as the jobs print them: a letters tool failure that gives
        # Nia's folder, another for Omar that names no one, the pass's opening line as it named everyone before this
        # change and as it reads now, its lines for each person, and the people-search tool's errors with each folder.
        logs = self._monday_run()
        data = household.load()[0]
        nia_home, root = household.find(data, 'Nia Cole')['home'], paths.data_root()
        with open(str(logs / 'weekly.err'), 'a') as err:
            err.write("The letters tool failed (auto --send --inbox --limit 20): PermissionError: [Errno 13] Permission denied: '"
                      + nia_home + "/state.json'\n"
                      'The letters tool failed (auto --send --inbox --limit 20): Your mailbox said no (timed out). It wants an '
                      'app password, and mail-app access (IMAP) switched on in your email settings.\n')
        (logs / 'people-search.log').write_text(
            'People-search pass for Avery Example, Nia Cole, Omar Diaz.\nStep: submit.\n  Avery Example.\n  Nia Cole.\n'
            '  Omar Diaz.\nAvery Example: found 1, submitted 1, confirmed 0, needs you 0.\n'
            'Nia Cole: found 2, submitted 1, confirmed 0, needs you 0.\nOmar Diaz: found 0, submitted 0, confirmed 0, needs you 0.\n'
            'People-search pass for 3 people.\nStep: submit.\n  Avery Example.\n  Nia Cole.\n  Omar Diaz.\n')
        tool_error = "Error: EACCES: permission denied, open '" + str(root / 'people-search' / 'people') + "/%s/state.json'\n"
        (logs / 'people-search.err').write_text(tool_error % self.nia_slug + tool_error % self.omar_slug)
        monday = datetime(2026, 12, 21, 9, 0, 41).timestamp()
        os.utime(str(logs / 'weekly.log'), (monday, monday))
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertEqual((logs / 'weekly.log').read_text().splitlines(), [
            'Skipped Rosa Diaz: no signed form.', 'Running for Avery Example.', 'Read the replies. No new letters.',
            'Running for Omar Diaz.', 'Read the replies. No new letters.'])
        self.assertEqual((logs / 'weekly.err').read_text().splitlines(), [
            'The letters tool failed (auto --send --inbox --limit 20): Your mailbox said no (timed out). It wants an '
            'app password, and mail-app access (IMAP) switched on in your email settings.'])
        self.assertEqual((logs / 'people-search.log').read_text().splitlines(), [
            'Step: submit.', '  Avery Example.', '  Omar Diaz.', 'Avery Example: found 1, submitted 1, confirmed 0, needs you 0.',
            'Omar Diaz: found 0, submitted 0, confirmed 0, needs you 0.', 'People-search pass for 3 people.', 'Step: submit.',
            '  Avery Example.', '  Omar Diaz.'])
        self.assertEqual((logs / 'people-search.err').read_text(), tool_error % self.omar_slug)
        # The administrator's home page says when the Monday run last ran from this file's time.
        self.assertEqual((logs / 'weekly.log').stat().st_mtime, monday)

    def test_a_person_renamed_twice_loses_the_monday_turns_printed_under_each_earlier_name(self):
        # Intent: the goal that after Stop and delete the job logs hold no line naming a deleted person by a name they
        # had before a rename. Nia renames herself twice on her Fix details page, with a real Monday run under each of
        # her three names.
        fields = {'city': 'Sampleville', 'state': 'California', 'emails': 'nia.cole.old@example.com'}
        self._monday_run()
        self.assertEqual(self.nia.post('/people/%s/edit/' % self.nia_slug, dict(fields, name='Nia Marsh')).status_code, 302)
        self._monday_run()
        self.assertEqual(self.nia.post('/people/%s/edit/' % self.nia_slug, dict(fields, name='Nia Okafor')).status_code, 302)
        logs = self._monday_run()
        printed = (logs / 'weekly.log').read_text().splitlines()
        for name in ('Nia Cole', 'Nia Marsh', 'Nia Okafor'):
            self.assertIn('Running for ' + name + '.', printed)
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertEqual((logs / 'weekly.log').read_text().splitlines(), [
            'Skipped Rosa Diaz: no signed form.', 'Running for Avery Example.', 'Read the replies. No new letters.',
            'Running for Omar Diaz.', 'Read the replies. No new letters.'] * 3)

    def test_the_name_a_relative_signed_under_before_former_names_were_kept_counts_whether_or_not_they_signed_again(self):
        # Intent: the same goal, for a rename saved before former names were kept. It left a relative's earlier name
        # only as the one they had signed under, which signing again drops. Ana has not signed again since hers; Lena
        # has, through the step every signature takes (the approval page, an uploaded scan or family.py signed). Their
        # lines are as the Monday run and the people-search pass printed them before the renames.
        from family import job_logs
        self.add_relative(self.nia, 'Lena Cole', 'lena@example.com')
        scan = self.root / 'signed-scan.pdf'
        scan.write_bytes(b'%PDF-1.4 signed permission\n')
        with household.edit() as data:
            for name, was in (('Ana Cole', 'Ana Ruiz'), ('Lena Cole', 'Lena Ruiz')):
                person = household.find(data, name)
                person.update(signed_on='2026-11-02', signed_scope=family_form.SCOPE, renamed={'was': was, 'on': '2026-12-01'})
            household.record_signature(household.find(data, 'Lena Cole'), scan, when='2026-12-03', wording=family_form.SCOPE)
        logs = paths.private_dir(job_logs.folder())
        (logs / 'weekly.log').write_text('Running for Ana Ruiz.\nRead the replies. No new letters.\nRunning for Lena Ruiz.\n'
                                         'Read the replies. No new letters.\nRunning for Omar Diaz.\nRead the replies. No new letters.\n')
        (logs / 'people-search.log').write_text('Step: submit.\n  Ana Ruiz.\n  Lena Ruiz.\n  Omar Diaz.\n'
                                                'Lena Ruiz: found 1, submitted 1, confirmed 0, needs you 0.\n')
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertEqual((logs / 'weekly.log').read_text(), 'Running for Omar Diaz.\nRead the replies. No new letters.\n')
        self.assertEqual((logs / 'people-search.log').read_text(), 'Step: submit.\n  Omar Diaz.\n')

    def test_the_sites_own_logs_lose_every_line_giving_the_deleted_peoples_folder_names(self):
        # Intent (this task's goal): after Stop and delete, the site's own logs no longer name the deleted people, Nia
        # and Ana, by their folder name in a page address or a path, and Omar's and Rosa's lines stay. The lines are as
        # the site writes them: waitress's first line, the thirty-day recheck clock's failure line
        # (portal/removals.loop), Django's Not Found warnings, and the people-search tool's error when the site runs it
        # for one person (portal/removals._resend_pass).
        from family import job_logs
        logs, root = paths.private_dir(job_logs.folder()), paths.data_root()
        printed, problems = job_logs.SITE
        failed = "The thirty-day recheck failed: PermissionError [Errno 13] Permission denied: '" + str(root / 'broker-search') + "/%s'\n"
        (logs / printed).write_text('Serving on http://127.0.0.1:8765\n' + failed % self.nia_slug + failed % self.omar_slug)
        tool_error = "Error: EACCES: permission denied, open '" + str(root / 'people-search' / 'people') + "/%s/state.json'\n"
        (logs / problems).write_text(
            'WARNING:django.request:Not Found: /people/%s/\n' % self.nia_slug
            + 'WARNING:django.request:Not Found: /people/%s/approval/\n' % self.ana_slug
            + 'WARNING:django.request:Not Found: /people/%s/stop/contact/\n' % self.omar_slug
            + tool_error % self.ana_slug + tool_error % self.rosa_slug + 'WARNING:django.request:Not Found: /relatives/add/\n')
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertEqual((logs / printed).read_text(), 'Serving on http://127.0.0.1:8765\n' + failed % self.omar_slug)
        self.assertEqual((logs / problems).read_text(), 'WARNING:django.request:Not Found: /people/%s/stop/contact/\n' % self.omar_slug
                         + tool_error % self.rosa_slug + 'WARNING:django.request:Not Found: /relatives/add/\n')

    def test_a_log_that_cannot_be_cleaned_is_a_note_and_the_rest_of_the_stop_still_finishes(self):
        # Intent: Stop and delete's own rule (family_site/portal/leaving.py) that each file it cannot remove or clean
        # is reported and never stops the rest, so the member can still be deleted and press the button again.
        logs = self._monday_run()
        (logs / 'weekly.log').chmod(0o200)
        self.addCleanup((logs / 'weekly.log').chmod, 0o600)
        reply = self.nia.post('/leave/', {'confirm': 'on'}, follow=True)
        self.assertIn('The log weekly.log could not be cleaned', reply.content.decode())
        self.assertFalse(User.objects.filter(email='nia.cole@example.com').exists())
        self.assertNotIn('Nia Cole', [person['name'] for person in household.load()[0]['people']])

    def test_a_viewer_who_also_views_another_household_keeps_that_access(self):
        ana = User.objects.get(email='ana.view@example.com')
        ViewAccess.objects.create(user=ana, person_slug=self.rosa_slug)
        self.nia.post('/leave/', {'confirm': 'on'})
        self.assertTrue(User.objects.filter(email='ana.view@example.com').exists())
        self.assertEqual(list(ViewAccess.objects.filter(user=ana).values_list('person_slug', flat=True)), [self.rosa_slug])


class HeldNamesReadLikeNewOnes(SiteCase):
    """Shared names (DAR-68): open sign-up lets a stranger try names and addresses, so a name or helper address another
    household holds gets the answer a new one gets on every form, and no answer shows that it exists."""

    def setUp(self):
        super().setUp()
        self.sam = self.make_member('sam@example.com', 'Sam Ortiz')
        self.make_member('dana@example.com', 'Dana Nair')

    def answers(self, member, own_name, relative, helper):
        """What a new member's own details, Sam's Add a relative and Sam's helper request answer: the page a save goes
        to, with its number left out, and the last notice each form shows."""
        accounts.create_account(member, Profile.MEMBER, invited_by=self.operator)
        details = self.sign_in(member).post('/me/', dict(DETAILS, name=own_name, emails='old.' + member, mailbox=member))
        added = self.add_relative(self.sam, relative, relative.split()[0].lower() + '@example.com', follow=True)
        asked = self.sam.post('/team/helpers/invite/', {'email': helper}, follow=True)
        return (details.status_code, re.sub(r'\d+', 'N', details.get('Location', '')),
                [str(message) for message in added.context['messages']][-1:], [str(message) for message in asked.context['messages']][-1:])

    def test_a_name_or_address_held_elsewhere_gets_the_answer_a_new_one_gets_on_every_form(self):
        held = self.answers('lee@example.com', 'Dana Nair', 'Avery Example', 'dana@example.com')
        new = self.answers('kim@example.com', 'Kim Park', 'Ivy Ortiz', 'riley@example.com')
        self.assertEqual(held, new)
        self.assertEqual(new, (302, '/jobs/N/', ['Added. Nothing runs for them until they approve.'],
                               ['Asked. The helper is invited once the administrator approves.']))

    def test_renaming_to_a_name_held_elsewhere_reads_like_renaming_to_a_new_one(self):
        slug = self.slug('Sam Ortiz')

        def rename(name):
            reply = self.sam.post('/people/%s/edit/' % slug, {'name': name, 'city': 'Sampleville', 'state': 'California',
                                                              'emails': 'sam.old@example.com'}, follow=True)
            return [str(message) for message in reply.context['messages']][-1:], self.person(slug)['name']

        self.assertEqual(rename('Dana Nair'), (['Saved.'], 'Dana Nair'))
        self.assertEqual(rename('Sam Q Ortiz'), (['Saved.'], 'Sam Q Ortiz'))
