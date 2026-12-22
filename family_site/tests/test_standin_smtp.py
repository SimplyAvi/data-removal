"""The stand-in mail server must behave like a real one, or the simulation proves nothing.

Intent: the captain's brief asked for a simulation with a stand-in mail server. Here the site's real mail
backend sends through it, over TLS with the certificate checked, using the letters tool's own settings.
"""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from django.core.mail import EmailMessage

from family_site.portal.mail import MailError

from family_site.standins.smtp import StandInMail
from .support import OPERATOR_MAILBOX, SiteCase


@unittest.skipUnless(shutil.which('openssl'), 'openssl is needed to make the stand-in certificate')
class StandInMailTests(SiteCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.server = StandInMail(folder.name, OPERATOR_MAILBOX, 'made-up-test-pass')
        self.addCleanup(self.server.close)
        settings = {'email': OPERATOR_MAILBOX, 'transport': 'smtp', 'remember': False,
                    'SMTP': {'server': self.server.hostport, 'security': 'ssl', 'user': OPERATOR_MAILBOX},
                    'IMAP': {'server': 'localhost:1', 'security': 'ssl', 'user': OPERATOR_MAILBOX}}
        (self.root / 'home' / 'people' / 'avery-example' / 'mail.json').write_text(json.dumps(settings))
        self.env = {'FDB_MAIL_CA_FILE': str(self.server.cert), 'FDB_SMTP_PASS': 'made-up-test-pass'}

    def send(self):
        return EmailMessage('Hello', 'Hi Maria, your code is 123456.', None, ['maria@example.com']).send()

    def test_a_message_crosses_a_checked_tls_connection_and_is_kept_by_the_stand_in(self):
        with mock.patch.dict(os.environ, self.env), self.settings(EMAIL_BACKEND='family_site.portal.mail.OperatorMailBackend'):
            self.assertEqual(self.send(), 1)
        sent = self.server.mail_to('maria@example.com')[0]
        self.assertEqual((sent['from'], sent['subject']), (OPERATOR_MAILBOX, 'Hello'))
        self.assertIn('your code is 123456', sent['body'])

    def test_a_wrong_saved_password_is_refused_by_the_server_and_nothing_is_kept(self):
        with mock.patch.dict(os.environ, dict(self.env, FDB_SMTP_PASS='wrong')), self.settings(EMAIL_BACKEND='family_site.portal.mail.OperatorMailBackend'):
            with self.assertRaises(MailError):
                self.send()
        self.assertEqual(self.server.messages, [])
        self.assertGreaterEqual(self.server.refused_logins, 1)  # smtplib retries with its next login method

    def test_a_certificate_the_site_does_not_trust_stops_the_send(self):
        with mock.patch.dict(os.environ, {'FDB_SMTP_PASS': 'made-up-test-pass'}), self.settings(EMAIL_BACKEND='family_site.portal.mail.OperatorMailBackend'):
            with self.assertRaises(MailError):
                self.send()
        self.assertEqual(self.server.messages, [])
