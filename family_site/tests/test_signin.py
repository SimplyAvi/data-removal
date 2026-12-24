"""Sign-in by email and password; the mailed 6-digit code only resets a forgotten password.

Intent: the captain's words, "They should be able to type in their own password. The code should only be for
reset of the password." The reset code lasts 10 minutes with 3 tries; a reset gives no sign-in, ends every session
and mails a change notice. Passwords are Argon2id with PBKDF2 kept second; rate limits and a lock after 100 failures
follow the plan the captain approved.
"""

import hashlib
import io
import re
from datetime import timedelta
from unittest import mock
from urllib.error import URLError

from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core import mail
from django.test import Client, override_settings
from django.utils import timezone

from family_site.portal import accounts, choose, passwords
from family_site.portal.models import HelperRequest, PasswordLink, Profile

from .support import OPERATOR_MAILBOX, PASSWORD, SiteCase, code_in

User = get_user_model()
NEW_PASSWORD = '-'.join(['another', 'made', 'up', 'phrase', 'for', 'tests'])


class SigningIn(SiteCase):
    def test_the_right_email_and_password_sign_in_and_no_mail_is_sent(self):
        self.choose_password(OPERATOR_MAILBOX)
        client = Client()
        reply = client.post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': PASSWORD})
        self.assertEqual(reply.status_code, 302)
        self.assertEqual(client.get('/').status_code, 200)
        self.assertEqual(mail.outbox, [])

    def test_the_address_is_matched_whatever_its_letters(self):
        self.choose_password(OPERATOR_MAILBOX)
        reply = Client().post('/sign-in/', {'login': OPERATOR_MAILBOX.upper(), 'password': PASSWORD})
        self.assertEqual(reply.status_code, 302)

    def test_a_wrong_password_and_an_unknown_address_get_the_same_one_message(self):
        self.choose_password(OPERATOR_MAILBOX)
        wrong = Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': 'not-the-right-one-at-all'})
        unknown = Client().post('/sign-in/', {'login': 'stranger@example.com', 'password': PASSWORD})
        for reply in (wrong, unknown):
            self.assertContains(reply, 'That email and password do not match.')
        self.assertFalse(User.objects.filter(email='stranger@example.com').exists())
        self.assertEqual(mail.outbox, [])

    def test_the_sign_in_page_has_a_password_field_and_a_forgot_link_and_no_code_step(self):
        page = Client().get('/sign-in/').content.decode()
        self.assertIn('type="password"', page)
        self.assertIn('/forgot-password/', page)
        self.assertNotIn('Mail me the code', page)

    def test_the_old_code_addresses_send_people_to_the_sign_in_page(self):
        for path in ('/sign-in/code/', '/sign-in/code/confirm/'):
            reply = Client().get(path)
            self.assertEqual((reply.status_code, reply['Location']), (302, '/sign-in/'), path)

    def test_the_account_pages_allauth_ships_stay_closed(self):
        for path in ('/accounts/login/', '/accounts/password/reset/', '/accounts/signup/'):
            self.assertEqual(Client().get(path).status_code, 404, path)

    def test_a_password_is_stored_as_argon2id_and_an_older_pbkdf2_hash_still_works_and_is_replaced(self):
        user = self.choose_password(OPERATOR_MAILBOX)
        self.assertTrue(user.password.startswith('argon2$argon2id$'))
        user.password = make_password(PASSWORD, hasher='pbkdf2_sha256')
        user.save(update_fields=['password'])
        self.assertEqual(Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': PASSWORD}).status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.password.startswith('argon2$argon2id$'))

    def test_the_administrator_session_lasts_twelve_hours_and_a_member_fourteen_days(self):
        self.choose_password(OPERATOR_MAILBOX)
        accounts.create_account('sam.relative@example.com', Profile.MEMBER, invited_by=self.operator)
        lengths = {}
        for address in (OPERATOR_MAILBOX, 'sam.relative@example.com'):
            self.choose_password(address)
            client = Client()
            client.post('/sign-in/', {'login': address, 'password': PASSWORD})
            lengths[address] = client.session.get_expiry_age()
        self.assertEqual(lengths[OPERATOR_MAILBOX], 12 * 3600)
        self.assertEqual(lengths['sam.relative@example.com'], 14 * 86400)


class RateLimits(SiteCase):
    def assertTooMany(self, reply):
        self.assertContains(reply, 'Too many failed login attempts')
        self.assertNotIn('_auth_user_id', reply.wsgi_request.session)

    def test_five_wrong_passwords_in_five_minutes_for_one_account_stop_even_the_right_one(self):
        self.choose_password(OPERATOR_MAILBOX)
        for _ in range(5):
            Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': 'not-the-right-one-at-all'})
        self.assertTooMany(Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': PASSWORD}))

    def test_ten_wrong_tries_in_a_minute_from_one_computer_stop_further_ones(self):
        for number in range(10):
            Client().post('/sign-in/', {'login': 'nobody%d@example.com' % number, 'password': 'not-the-right-one-at-all'})
        self.choose_password(OPERATOR_MAILBOX)
        self.assertTooMany(Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': PASSWORD}))

    def test_thirty_sign_ins_in_a_minute_from_one_computer_are_the_most(self):
        self.choose_password(OPERATOR_MAILBOX)
        codes = [Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': PASSWORD}).status_code for _ in range(31)]
        self.assertEqual(codes[:30], [302] * 30)
        self.assertNotEqual(codes[30], 302)


class TheLockAfterManyFailures(SiteCase):
    def test_the_hundredth_failure_in_a_row_locks_the_account_ends_sessions_and_mails_a_notice(self):
        self.choose_password(OPERATOR_MAILBOX)
        signed_in = Client()
        signed_in.post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': PASSWORD})
        Profile.objects.filter(user=self.operator).update(failed_in_a_row=99)
        mail.outbox.clear()
        Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': 'not-the-right-one-at-all'})
        self.operator.refresh_from_db()
        self.assertFalse(self.operator.has_usable_password())
        self.assertEqual(signed_in.get('/').status_code, 302)
        self.assertEqual([m.to for m in mail.outbox], [[OPERATOR_MAILBOX]])
        self.assertEqual(Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': PASSWORD}).status_code, 200)

    def test_wrong_passwords_typed_to_confirm_a_big_change_or_fix_an_address_count_too(self):
        accounts.create_account('sam.relative@example.com', Profile.MEMBER, invited_by=self.operator)
        for page, fields in (('/confirm/', {}), ('/me/address/', {'step': 'change', 'email': 'sam.fixed@example.com'})):
            user = self.choose_password('sam.relative@example.com', confirmed=page == '/confirm/')
            user.set_password(PASSWORD)
            user.save()
            EmailAddress.objects.filter(user=user).update(verified=page == '/confirm/')
            client = self.sign_in('sam.relative@example.com')
            Profile.objects.filter(user=user).update(failed_in_a_row=99)
            client.post(page, dict(fields, password='-'.join(['not', 'the', 'right', 'one', 'at', 'all'])))
            self.assertFalse(User.objects.get(pk=user.pk).has_usable_password(), page)
            self.assertEqual(client.get('/me/').status_code, 302, page)

    def test_a_right_password_typed_again_breaks_the_row(self):
        client = self.sign_in(OPERATOR_MAILBOX)
        Profile.objects.filter(user=self.operator).update(failed_in_a_row=60)
        client.post('/confirm/', {'password': PASSWORD})
        self.assertEqual(Profile.objects.get(user=self.operator).failed_in_a_row, 0)

    def test_a_reset_lifts_the_lock_and_a_good_sign_in_clears_the_count(self):
        self.choose_password(OPERATOR_MAILBOX)
        Profile.objects.filter(user=self.operator).update(failed_in_a_row=50)
        Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': PASSWORD})
        self.assertEqual(Profile.objects.get(user=self.operator).failed_in_a_row, 0)
        Profile.objects.filter(user=self.operator).update(failed_in_a_row=99)
        Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': 'not-the-right-one-at-all'})
        self.assertFalse(User.objects.get(pk=self.operator.pk).has_usable_password())
        self.reset(Client(), OPERATOR_MAILBOX, NEW_PASSWORD)
        self.assertEqual(Profile.objects.get(user=self.operator).failed_in_a_row, 0)
        self.assertEqual(Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': NEW_PASSWORD}).status_code, 302)

    def reset(self, client, address, password):
        client.post('/forgot-password/', {'email': address})
        client.post('/forgot-password/code/', {'code': code_in(mail.outbox[-1])})
        return client.post('/forgot-password/new/', {'password1': password, 'password2': password})


class ForgotYourPassword(SiteCase):
    def reset(self, client, address, password=NEW_PASSWORD):
        client.post('/forgot-password/', {'email': address})
        client.post('/forgot-password/code/', {'code': code_in(mail.outbox[-1])})
        return client.post('/forgot-password/new/', {'password1': password, 'password2': password})

    def test_a_confirmed_address_gets_a_six_digit_code_that_resets_the_password(self):
        self.choose_password(OPERATOR_MAILBOX)
        client = Client()
        client.post('/forgot-password/', {'email': OPERATOR_MAILBOX})
        self.assertEqual([m.to for m in mail.outbox], [[OPERATOR_MAILBOX]])
        self.assertRegex(code_in(mail.outbox[0]), r'^\d{6}$')
        reply = self.reset(client, OPERATOR_MAILBOX)
        self.assertEqual(reply.status_code, 302)
        self.assertEqual(Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': NEW_PASSWORD}).status_code, 302)
        self.assertContains(Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': PASSWORD}), 'do not match')

    def test_an_unknown_address_and_an_unconfirmed_one_get_the_same_page_and_no_mail(self):
        accounts.create_account('sam.relative@example.com', Profile.MEMBER, invited_by=self.operator)
        replies = [Client().post('/forgot-password/', {'email': address}) for address in ('stranger@example.com', 'sam.relative@example.com')]
        self.assertEqual([(r.status_code, r['Location']) for r in replies], [(302, replies[0]['Location'])] * 2)
        self.assertEqual(mail.outbox, [])

    def test_the_reset_gives_no_sign_in_ends_every_session_and_mails_a_change_notice(self):
        self.choose_password(OPERATOR_MAILBOX)
        elsewhere = Client()
        elsewhere.post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': PASSWORD})
        self.assertEqual(elsewhere.get('/').status_code, 200)
        client = Client()
        self.reset(client, OPERATOR_MAILBOX)
        self.assertEqual(client.get('/').status_code, 302)
        self.assertEqual(elsewhere.get('/').status_code, 302)
        self.assertEqual(mail.outbox[-1].subject, 'Your password was changed')
        self.assertEqual(mail.outbox[-1].to, [OPERATOR_MAILBOX])

    def test_three_wrong_codes_end_the_attempt_even_for_the_right_one(self):
        self.choose_password(OPERATOR_MAILBOX)
        client = Client()
        client.post('/forgot-password/', {'email': OPERATOR_MAILBOX})
        right = code_in(mail.outbox[0])
        wrong = '000000' if right != '000000' else '111111'
        for _ in range(3):
            client.post('/forgot-password/code/', {'code': wrong})
        client.post('/forgot-password/code/', {'code': right})
        client.post('/forgot-password/new/', {'password1': NEW_PASSWORD, 'password2': NEW_PASSWORD})
        self.assertEqual(Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': NEW_PASSWORD}).status_code, 200)

    def test_a_code_stops_working_after_ten_minutes_and_still_works_just_inside(self):
        self.choose_password(OPERATOR_MAILBOX)
        for minutes, works in ((9, True), (10.1, False)):
            mail.outbox.clear()
            client = Client()
            now = [1_700_000_000.0]
            with mock.patch('time.time', lambda: now[0]):
                client.post('/forgot-password/', {'email': OPERATOR_MAILBOX})
                code = code_in(mail.outbox[0])
                now[0] += minutes * 60
                client.post('/forgot-password/code/', {'code': code})
                client.post('/forgot-password/new/', {'password1': NEW_PASSWORD, 'password2': NEW_PASSWORD})
            changed = Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': NEW_PASSWORD}).status_code == 302
            self.assertEqual(changed, works, minutes)
            if changed:
                self.choose_password(OPERATOR_MAILBOX)

    def test_asking_again_and_again_is_refused(self):
        self.choose_password(OPERATOR_MAILBOX)
        for _ in range(6):
            Client().post('/forgot-password/', {'email': OPERATOR_MAILBOX})
        self.assertLessEqual(len(mail.outbox), 3)

    def test_the_code_mail_names_nobody_and_carries_no_link(self):
        self.choose_password(OPERATOR_MAILBOX)
        Client().post('/forgot-password/', {'email': OPERATOR_MAILBOX})
        text = mail.outbox[0].subject + mail.outbox[0].body
        self.assertNotIn('Example', text)
        self.assertNotIn('Avery', text)
        self.assertNotIn('http', text)

    def test_the_new_password_must_pass_the_same_rules(self):
        self.choose_password(OPERATOR_MAILBOX)
        client = Client()
        client.post('/forgot-password/', {'email': OPERATOR_MAILBOX})
        client.post('/forgot-password/code/', {'code': code_in(mail.outbox[0])})
        for bad in ('too-short-1', 'made-up-leaked-password-1'):
            reply = client.post('/forgot-password/new/', {'password1': bad, 'password2': bad})
            self.assertEqual(reply.status_code, 200, bad)
        self.assertEqual(Client().post('/sign-in/', {'login': OPERATOR_MAILBOX, 'password': PASSWORD}).status_code, 302)


class InviteLinks(SiteCase):
    def link_for(self, address):
        user = accounts.find(address)
        return '/choose-password/%s/' % choose.issue(user)

    def test_the_link_sets_the_password_confirms_the_address_signs_in_and_works_once(self):
        accounts.create_account('sam.relative@example.com', Profile.MEMBER, invited_by=self.operator)
        link = self.link_for('sam.relative@example.com')
        client = Client()
        self.assertEqual(client.get(link).status_code, 200)
        reply = client.post(link, {'password1': PASSWORD, 'password2': PASSWORD})
        self.assertEqual(reply.status_code, 302)
        user = accounts.find('sam.relative@example.com')
        self.assertTrue(accounts.is_confirmed(user))
        self.assertTrue(user.check_password(PASSWORD))
        self.assertEqual(client.get('/me/').status_code, 200)
        self.assertEqual(Client().get(link).status_code, 404)
        self.assertEqual(Client().post(link, {'password1': NEW_PASSWORD, 'password2': NEW_PASSWORD}).status_code, 404)

    def test_only_a_digest_of_the_link_is_stored(self):
        accounts.create_account('sam.relative@example.com', Profile.MEMBER, invited_by=self.operator)
        link = self.link_for('sam.relative@example.com')
        token = link.split('/')[2]
        self.assertNotIn(token, PasswordLink.objects.get().token_digest)
        self.assertEqual(len(PasswordLink.objects.get().token_digest), 64)

    def test_the_link_works_just_inside_seven_days_and_not_just_after(self):
        accounts.create_account('sam.relative@example.com', Profile.MEMBER, invited_by=self.operator)
        link = self.link_for('sam.relative@example.com')
        for offset, status in ((timedelta(days=7, minutes=1), 404), (timedelta(days=7, minutes=-1), 200)):
            with mock.patch('django.utils.timezone.now', return_value=timezone.now() + offset):
                self.assertEqual(Client().get(link).status_code, status, offset)

    def test_a_new_link_replaces_an_earlier_one(self):
        accounts.create_account('sam.relative@example.com', Profile.MEMBER, invited_by=self.operator)
        first = self.link_for('sam.relative@example.com')
        self.link_for('sam.relative@example.com')
        self.assertEqual(Client().get(first).status_code, 404)

    def test_a_password_that_breaks_the_rules_sets_nothing_and_keeps_the_link(self):
        accounts.create_account('sam.relative@example.com', Profile.MEMBER, invited_by=self.operator)
        link = self.link_for('sam.relative@example.com')
        for first, second in (('too-short-1', 'too-short-1'), (PASSWORD, NEW_PASSWORD)):
            self.assertEqual(Client().post(link, {'password1': first, 'password2': second}).status_code, 200)
        self.assertFalse(accounts.find('sam.relative@example.com').has_usable_password())
        self.assertEqual(Client().get(link).status_code, 200)

    def test_the_page_says_what_each_role_will_see_and_never_calls_a_manager_a_viewer(self):
        pages = {}
        for role, address in ((Profile.VIEWER, 'v@example.com'), (Profile.MEMBER, 'm@example.com'), (Profile.HELPER, 'h@example.com')):
            accounts.create_account(address, role, invited_by=self.operator)
            pages[role] = Client().get(self.link_for(address)).content.decode()
        self.assertIn('Only your own page', pages[Profile.VIEWER])
        for role in (Profile.MEMBER, Profile.HELPER):
            self.assertNotIn('Only your own page', pages[role])
            self.assertNotIn('Nothing to manage', pages[role])
        self.assertIn('Your own household', pages[Profile.MEMBER])
        self.assertIn('household you were asked to help', pages[Profile.HELPER])

    def test_an_invited_member_viewer_and_helper_are_each_mailed_a_link_that_opens_the_choose_page(self):
        client = self.sign_in(OPERATOR_MAILBOX)
        client.post('/members/invite/', {'first_name': 'Sam', 'email': 'sam.member@example.com'})
        self.assertEqual(mail.outbox[-1].to, ['sam.member@example.com'])
        path = re.search(r'/choose-password/[\w-]+/', mail.outbox[-1].body).group(0)
        self.assertEqual(Client().get(path).status_code, 200)
        self.assertNotRegex(mail.outbox[-1].body, r'\b\d{6}\b')


class AnInviteThatRanOut(SiteCase):
    def test_inviting_a_member_again_mails_a_new_link_that_works_when_the_first_ran_out(self):
        client = self.sign_in(OPERATOR_MAILBOX)
        client.post('/members/invite/', {'first_name': 'Sam', 'email': 'sam.member@example.com'})
        first = re.search(r'/choose-password/[\w-]+/', mail.outbox[-1].body).group(0)
        PasswordLink.objects.update(expires=timezone.now() - timedelta(seconds=1))
        self.assertEqual(Client().get(first).status_code, 404)
        client.post('/members/invite/', {'first_name': 'Sam', 'email': 'sam.member@example.com'})
        second = re.search(r'/choose-password/[\w-]+/', mail.outbox[-1].body).group(0)
        self.assertNotEqual(first, second)
        self.assertEqual(User.objects.filter(email='sam.member@example.com').count(), 1)
        self.assertEqual(Client().post(second, {'password1': PASSWORD, 'password2': PASSWORD}).status_code, 302)

    def test_approving_a_helper_again_mails_a_new_link_when_the_first_ran_out(self):
        sam, admin = self.make_member('sam.member@example.com', 'Sam Rivera'), self.sign_in(OPERATOR_MAILBOX)
        links = []
        for _ in range(2):
            sam.post('/team/helpers/invite/', {'email': 'casey@example.com'})
            asked = HelperRequest.objects.filter(email='casey@example.com', state=HelperRequest.PENDING).get()
            admin.post('/team/helpers/%d/approve/' % asked.pk)
            links.append(re.search(r'/choose-password/[\w-]+/', mail.outbox[-1].body).group(0))
            PasswordLink.objects.update(expires=timezone.now() - timedelta(seconds=1))
        self.assertEqual(User.objects.filter(email='casey@example.com').count(), 1)
        PasswordLink.objects.update(expires=timezone.now() + timedelta(days=7))
        self.assertEqual(Client().post(links[1], {'password1': PASSWORD, 'password2': PASSWORD}).status_code, 302)

    def test_an_address_that_chose_its_password_or_has_another_role_is_still_refused(self):
        client = self.sign_in(OPERATOR_MAILBOX)
        accounts.create_account('sam.viewer@example.com', Profile.VIEWER, invited_by=self.operator)
        self.assertEqual(len(mail.outbox), 0)
        client.post('/members/invite/', {'first_name': 'Sam', 'email': 'sam.viewer@example.com'})
        client.post('/members/invite/', {'first_name': 'Sam', 'email': OPERATOR_MAILBOX})
        self.assertEqual(mail.outbox, [])

    def test_a_self_signed_up_member_whose_password_was_locked_is_not_handed_over_by_an_invitation(self):
        signed_up = Client()
        signed_up.post('/sign-up/', {'first_name': 'Nia', 'email': 'nia.cole@example.com', 'plan': 'diy', 'agree': 'on',
                                     'password1': PASSWORD, 'password2': PASSWORD})
        user = User.objects.get(email='nia.cole@example.com')
        user.set_unusable_password()
        user.save()
        mail.outbox.clear()
        self.sign_in(OPERATOR_MAILBOX).post('/members/invite/', {'first_name': 'Nia', 'email': 'nia.cole@example.com'})
        self.assertEqual(mail.outbox, [])
        self.assertEqual(PasswordLink.objects.count(), 0)

    def test_the_closed_link_page_says_to_ask_for_a_new_invitation_not_to_press_forgot(self):
        page = Client().get('/choose-password/not-a-real-link/')
        self.assertContains(page, 'invite you again', status_code=404)
        self.assertNotContains(page, 'Forgot your password', status_code=404)


class WhatMakesAPasswordAcceptable(SiteCase):
    def test_the_leak_check_sends_only_five_characters_and_refuses_a_password_the_list_has_seen(self):
        with override_settings(PASSWORD_LEAK_CHECK='family_site.portal.passwords.times_leaked'):
            seen = []

            def fake_open(request, timeout=None):
                seen.append(request.full_url if hasattr(request, 'full_url') else request)
                digest = hashlib.sha1(PASSWORD.encode()).hexdigest().upper()
                body = digest[5:] + ':7\r\n' + '0' * 35 + ':0\r\n'
                return mock.MagicMock(__enter__=lambda s: io.BytesIO(body.encode()), __exit__=lambda *a: False, read=lambda: body.encode())

            with mock.patch('urllib.request.urlopen', fake_open):
                self.assertTrue(passwords.problems(PASSWORD))
            digest = hashlib.sha1(PASSWORD.encode()).hexdigest().upper()
            self.assertTrue(seen)
            self.assertIn(digest[:5], str(seen[0]))
            self.assertNotIn(digest[5:], str(seen[0]))

    def test_when_the_service_cannot_be_reached_the_other_checks_alone_decide(self):
        with override_settings(PASSWORD_LEAK_CHECK='family_site.portal.passwords.times_leaked'):
            with mock.patch('urllib.request.urlopen', side_effect=URLError('offline')):
                self.assertEqual(passwords.problems(PASSWORD), [])
                self.assertTrue(passwords.problems('short'))

    def test_a_mistyped_leak_check_path_is_a_bug_that_shows_not_a_silent_pass(self):
        with override_settings(PASSWORD_LEAK_CHECK='family_site.portal.passwords.no_such_function'):
            with self.assertRaises(ImportError):
                passwords.problems(PASSWORD)


class PasswordAgain(SiteCase):
    def test_the_confirm_page_takes_the_password_and_is_rate_limited(self):
        client = self.sign_in(OPERATOR_MAILBOX)
        replies = [client.post('/confirm/', {'password': 'not-the-right-one-at-all'}, follow=True) for _ in range(11)]
        self.assertNotContains(replies[9], 'Too many tries')
        self.assertContains(replies[10], 'Too many tries')
        self.assertContains(client.post('/confirm/', {'password': PASSWORD}, follow=True), 'Too many tries')
