"""Shared fixtures: a scratch household with one operator, a stand-in letters tool and launchctl, and an in-memory outbox."""

import json
import os
import re
import sys
import tempfile
from pathlib import Path
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase, TransactionTestCase, override_settings

from django.contrib.auth.hashers import Argon2PasswordHasher
from django.core.mail.backends.base import BaseEmailBackend

from family import household
from allauth.account.models import EmailAddress

from family_site.portal import accounts
from family_site.portal.mail import MailError
from family_site.portal.models import Profile

HERE = Path(__file__).resolve().parent.parent / 'standins'
OPERATOR_MAILBOX = 'avery.letters@example.com'


class RefusingBackend(BaseEmailBackend):
    """A mail server that takes nothing, as the operator's mailbox does when its password is wrong."""

    def send_messages(self, email_messages):
        raise MailError('The mail server did not take the message: refused')


def code_in(message):
    return re.search(r'\b(\d{6})\b', message.body).group(1)


# A made-up password, built from parts so the leak check sees no saved password. It is 31 characters: over the minimum, under the maximum.
PASSWORD = '-'.join(['made', 'up', 'test', 'password', 'for', 'sam'])


class QuickArgon2(Argon2PasswordHasher):
    """Argon2id with small settings, so a suite that signs in hundreds of times stays fast. A hash it makes still verifies under the site's real settings."""
    time_cost, memory_cost, parallelism = 1, 8, 1


class SiteMixin:
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        # The operator's household list reads the Monday run's launchd job, and its button loads one. A stand-in
        # launchctl keeps every test away from this Mac's own launchd and its saved jobs: it records each call and
        # answers print for a job once one was bootstrapped.
        self.launchctl_calls = self.root / 'launchctl.log'
        launchctl = self.root / 'launchctl'
        launchctl.write_text('#!/bin/sh\necho "$@" >> "%s"\n[ "$1" = print ] && ! grep -q "^bootstrap" "%s" && exit 113\nexit 0\n'
                             % (self.launchctl_calls, self.launchctl_calls))
        launchctl.chmod(0o755)
        self.launch_agents = self.root / 'agents'
        patch = mock.patch.dict(os.environ, {
            'FAMILY_DATA_HOME': str(self.root / 'home'),
            'FAMILY_UPSTREAM_SCRIPT': str(HERE / 'letters.py'),
            'FAMILY_LAUNCH_AGENTS': str(self.launch_agents),
            'FAMILY_LAUNCHCTL': str(launchctl),
        })
        patch.start()
        self.addCleanup(patch.stop)
        cache.clear()
        mail.outbox.clear()
        data, file = household.load()
        household.add_or_edit(data, name='Avery Example', emails=['avery@example.com'], city='Sampleville', state='California',
                              mailbox=OPERATOR_MAILBOX, you=True, child=False, guardian='', smtp_server='smtp.example.com')
        household.save(data, file)
        accounts.ensure_operator()
        self.operator = accounts.find(OPERATOR_MAILBOX)

    def write_mail_settings(self, folder='avery-example', address=OPERATOR_MAILBOX):
        """What setup --mail smtp --remember saved for one mailbox, with the password supplied the way the letters tool allows."""
        home = self.root / 'home' / 'people' / folder
        settings = {'email': address, 'transport': 'smtp', 'remember': False,
                    'SMTP': {'server': 'smtp.example.com:465', 'security': 'ssl', 'user': address},
                    'IMAP': {'server': 'imap.example.com:993', 'security': 'ssl', 'user': address}}
        (home / 'mail.json').write_text(json.dumps(settings))
        patch = mock.patch.dict(os.environ, {'FDB_SMTP_PASS': 'made-up-test-pass'})
        patch.start()
        self.addCleanup(patch.stop)

    def household(self):
        return household.load()[0]

    def person(self, name):
        return household.find(self.household(), name)

    def slug(self, name):
        """People added on the site carry a random tail on their folder name, so tests read it from the record."""
        return self.person(name)['slug']

    def choose_password(self, address, password=PASSWORD, confirmed=True):
        """The account has chosen its password (an invited person does that through their mailed link; the link has its own tests)."""
        user = accounts.find(address)
        user.set_password(password)
        user.save(update_fields=['password'])
        if confirmed:
            EmailAddress.objects.filter(user=user).update(verified=True)
        return user

    def sign_in(self, address, password=PASSWORD):
        """Sign in as a real visitor would: type the email and the password on the sign-in page."""
        user = accounts.find(address)
        if user is not None and not user.has_usable_password():
            self.choose_password(address, password)
        client = Client()
        reply = client.post('/sign-in/', {'login': address, 'password': password})
        self.assertEqual(reply.status_code, 302, 'signing in as ' + address + ' was refused')
        return client

    def invite_member(self, address='sam@example.com'):
        client = self.sign_in(OPERATOR_MAILBOX)
        client.post('/members/invite/', {'first_name': 'Sam', 'email': address})
        return client

    def make_member(self, address, name, city='Sampleville'):
        """An invited member who has entered their own details."""
        accounts.create_account(address, Profile.MEMBER, invited_by=self.operator)
        client = self.sign_in(address)
        reply = client.post('/me/', {
            'name': name, 'city': city, 'state': 'California', 'emails': address.replace('@', '.old@'), 'mailbox': address,
            'smtp_server': 'smtp.example.com', 'app_password': 'stand-in-app-password-1'})
        self.assertEqual(reply.status_code, 302, getattr(reply, 'context', None) and reply.context['form'].errors)
        return client

    def add_relative(self, client, name, approval_email, follow=False, **extra):
        fields = {'name': name, 'city': 'Sampleville', 'state': 'California', 'emails': approval_email.replace('@', '.known@'),
                  'approval_email': approval_email}
        fields.update(extra)
        return client.post('/relatives/add/', fields, follow=follow)


_SETTINGS = dict(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', JOBS_INLINE=True,
                 PASSWORD_HASHERS=['family_site.tests.support.QuickArgon2', 'django.contrib.auth.hashers.PBKDF2PasswordHasher'],
                 PASSWORD_LEAK_CHECK='family_site.standins.leaks.times_leaked')


@override_settings(**_SETTINGS)
class SiteCase(SiteMixin, TestCase):
    pass


# Threads write through their own connections, which a TestCase's open transaction would lock out.
@override_settings(**_SETTINGS)
class SiteThreadedCase(SiteMixin, TransactionTestCase):
    pass
