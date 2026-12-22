"""Sign-in by a 6-digit code mailed to any address, with no passwords.

Intent: the captain's brief. A person signs in with a code mailed to their address, whatever the provider;
codes last 10 minutes; attempts and sends are limited; a new account needs an invitation.
"""

from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client

from family_site.portal import accounts
from family_site.portal.models import Profile

from .support import OPERATOR_MAILBOX, SiteCase, code_in

User = get_user_model()


class SignInTests(SiteCase):
    def test_an_invited_address_at_any_provider_signs_in_with_a_six_digit_code(self):
        accounts.create_account('sam.relative@aol.example', Profile.MEMBER, invited_by=self.operator)
        client = Client()
        client.post('/sign-in/code/', {'email': 'sam.relative@aol.example'})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['sam.relative@aol.example'])
        code = code_in(mail.outbox[0])
        self.assertRegex(code, r'^\d{6}$')
        reply = client.post('/sign-in/code/confirm/', {'code': code})
        self.assertEqual(reply.status_code, 302)
        self.assertEqual(client.get('/me/').status_code, 200)

    def test_an_address_nobody_invited_gets_no_mail_and_no_account(self):
        client = Client()
        for _ in range(2):
            client.post('/sign-in/code/', {'email': 'stranger@example.com'})
        self.assertEqual(mail.outbox, [])
        self.assertFalse(User.objects.filter(email='stranger@example.com').exists())
        self.assertEqual(Client().get('/accounts/signup/').status_code, 404)

    def test_there_is_no_password_sign_in_or_reset(self):
        client = Client()
        for path in ('/accounts/login/', '/accounts/password/reset/', '/accounts/signup/'):
            self.assertEqual(client.get(path).status_code, 404, path)
        page = client.get('/sign-in/').content.decode()
        self.assertNotIn('type="password"', page)

    def test_a_wrong_code_three_times_ends_the_attempt_even_for_the_right_code(self):
        client = Client()
        client.post('/sign-in/code/', {'email': OPERATOR_MAILBOX})
        right = code_in(mail.outbox[0])
        wrong = '000000' if right != '000000' else '111111'
        for _ in range(3):
            client.post('/sign-in/code/confirm/', {'code': wrong})
        client.post('/sign-in/code/confirm/', {'code': right})
        self.assertEqual(client.get('/').status_code, 302)

    def test_a_code_stops_working_after_ten_minutes(self):
        client = Client()
        now = [1_700_000_000.0]
        with mock.patch('time.time', lambda: now[0]):
            client.post('/sign-in/code/', {'email': OPERATOR_MAILBOX})
            code = code_in(mail.outbox[0])
            now[0] += 10 * 60 + 5
            client.post('/sign-in/code/confirm/', {'code': code})
        self.assertEqual(client.get('/').status_code, 302)

    def test_a_code_still_works_just_inside_ten_minutes(self):
        client = Client()
        now = [1_700_000_000.0]
        with mock.patch('time.time', lambda: now[0]):
            client.post('/sign-in/code/', {'email': OPERATOR_MAILBOX})
            code = code_in(mail.outbox[0])
            now[0] += 9 * 60
            client.post('/sign-in/code/confirm/', {'code': code})
        self.assertEqual(client.get('/').status_code, 200)

    def test_asking_for_codes_again_and_again_is_refused(self):
        client = Client()
        for _ in range(6):
            client.post('/sign-in/code/', {'email': OPERATOR_MAILBOX})
        self.assertLessEqual(len(mail.outbox), 3)

    def test_one_computer_asking_for_codes_for_many_invited_addresses_is_stopped_after_twenty_a_minute(self):
        addresses = ['guest' + str(number) + '@example.com' for number in range(24)]
        for address in addresses:
            accounts.create_account(address, Profile.VIEWER, invited_by=self.operator)
        for address in addresses:
            Client().post('/sign-in/code/', {'email': address})
        self.assertEqual(len(mail.outbox), 20)

    def test_the_code_mail_names_nobody(self):
        Client().post('/sign-in/code/', {'email': OPERATOR_MAILBOX})
        text = mail.outbox[0].subject + mail.outbox[0].body
        self.assertNotIn('Example', text)
        self.assertNotIn('Avery', text)
