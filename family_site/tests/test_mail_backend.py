"""Mail goes from the operator's mailbox through the letters tool's saved mail settings.

Intent: the captain's brief: the site's mail is sent from the operator's mailbox using the settings and
password the letters tool saved (the Keychain entry in real use), and names only first names.
"""

import json
import os
import smtplib
from unittest import mock

from django.core.mail import EmailMessage, get_connection
from django.test import override_settings

from family_site.portal.mail import MailError

from .support import OPERATOR_MAILBOX, SiteCase


class Recorder:
    def __init__(self):
        self.login = None
        self.sent = []
        self.host = None
        self.context = None

    def smtp_ssl(self, host, port, local_hostname=None, timeout=None, context=None):
        self.host, self.context = (host, port), context
        recorder = self

        class Connection:
            def __enter__(self):
                return self

            def __exit__(self, *problem):
                return False

            def login(self, user, password):
                recorder.login = (user, password)

            def sendmail(self, sender, recipients, data):
                recorder.sent.append((sender, recipients, data))
        return Connection()


@override_settings(EMAIL_BACKEND='family_site.portal.mail.OperatorMailBackend')
class OperatorMailTests(SiteCase):
    def save_settings(self, **changes):
        settings = {'email': OPERATOR_MAILBOX, 'transport': 'smtp', 'remember': False,
                    'SMTP': {'server': 'smtp.example.com:465', 'security': 'ssl', 'user': 'avery-login'},
                    'IMAP': {'server': 'imap.example.com:993', 'security': 'ssl', 'user': 'avery-login'}}
        settings.update(changes)
        (self.root / 'home' / 'people' / 'avery-example' / 'mail.json').write_text(json.dumps(settings))

    def test_a_message_is_sent_from_the_operators_mailbox_with_the_saved_settings(self):
        self.save_settings()
        recorder = Recorder()
        with mock.patch.dict(os.environ, {'FDB_SMTP_PASS': 'made-up-test-pass'}), mock.patch.object(smtplib, 'SMTP_SSL', recorder.smtp_ssl):
            sent = EmailMessage('Hello', 'Hi Maria', 'someone-else@example.com', ['maria@example.com']).send()
        self.assertEqual(sent, 1)
        self.assertEqual(recorder.host, ('smtp.example.com', 465))
        self.assertEqual(recorder.login, ('avery-login', 'made-up-test-pass'))
        self.assertEqual(recorder.sent[0][:2], (OPERATOR_MAILBOX, ['maria@example.com']))
        self.assertIn(OPERATOR_MAILBOX, recorder.sent[0][2].decode())
        self.assertIsNotNone(recorder.context)

    def test_without_saved_settings_the_site_says_to_set_up_the_mailbox_and_sends_nothing(self):
        with self.assertRaises(MailError) as caught:
            get_connection().send_messages([EmailMessage('Hello', 'Hi', None, ['maria@example.com'])])
        self.assertIn('setup', str(caught.exception))

    def test_a_microsoft_graph_mailbox_is_not_used_for_site_mail(self):
        self.save_settings(transport='graph', client_id='made-up', tenant='common', remember=True)
        with self.assertRaises(MailError):
            get_connection().send_messages([EmailMessage('Hello', 'Hi', None, ['maria@example.com'])])

    def test_a_mailbox_on_a_starttls_port_is_upgraded_to_tls_before_the_password_is_sent(self):
        self.save_settings(SMTP={'server': 'smtp.example.com:587', 'security': 'starttls', 'user': 'avery-login'})
        steps = []

        class Plain:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *problem):
                return False

            def starttls(self, context=None):
                steps.append('starttls')

            def login(self, user, password):
                steps.append('login')

            def sendmail(self, *args):
                steps.append('sendmail')

        with mock.patch.dict(os.environ, {'FDB_SMTP_PASS': 'made-up-test-pass'}), mock.patch.object(smtplib, 'SMTP', Plain):
            EmailMessage('Hello', 'Hi', None, ['maria@example.com']).send()
        self.assertEqual(steps, ['starttls', 'login', 'sendmail'])
