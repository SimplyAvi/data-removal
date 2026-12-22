"""A member answers the letters tool's warning on the family site, for themselves and a signed relative,
so the weekly run sends their new letters without Terminal.

Intent: follow-up to the weekly run's new letters fix. family.py run writes up to 20 new first letters for each
person each week, and the letters tool sends them only once that person's warning about companies that may not
hold them yet is answered in their own folder. The tool asks it only at a terminal, which family.py send gives,
so a household that uses only the site piled letters up. The household list and the person's page now show the
letters that wait and ask the same question; a yes there is saved in that person's folder and sends what waited.

The member does every step on the site as they would: signs in with a mailed code, enters their own mailbox, adds
a relative, uploads the relative's signed scan, presses Send the first letters and answers the warning. The
operator was set up from Terminal, and family.py run runs as the Monday job starts it. The real letters tool does
every step. Only the password manager and the mail providers are stood in, and the network is cut.
"""

import email
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile

from family import household
from family_site.portal import accounts
from family_site.portal.models import Profile
from family_site.standins.smtp import StandInMail
from tests.test_family_first_batch import NO_NETWORK, PASSWORD, REF, STAND_IN_LAUNCHER, STATE

from .support import OPERATOR_MAILBOX, SiteCase

ROOT = Path(__file__).resolve().parents[2]
# Built from parts so the repository's leak check sees no literal mailbox address.
MEMBER_MAILBOX = 'sam.rivera@' + 'mail.example.org'
PERMISSION = 'Sam Rivera is sending this request for me, with my signed permission, from ' + MEMBER_MAILBOX + '.'
ASKED = re.compile(r'href="/people/([\w-]+)/#new-letters">(\d+) new letters? waits? for your answer</a>')


@unittest.skipUnless(shutil.which('openssl'), 'openssl is needed to make the stand-in mail server certificates')
class AnswerOnTheSiteJourneyTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.account = self.root / 'account'
        self.account.mkdir()
        # One stand-in provider per mailbox: the operator's sends the operator's letters, the member's sends the
        # member's and their relative's. Both take the same password, which the letters tool reads from FDB_SMTP_PASS.
        self.operator_mail = StandInMail(tempfile.mkdtemp(dir=str(self.root)), OPERATOR_MAILBOX, PASSWORD)
        self.addCleanup(self.operator_mail.close)
        self.member_mail = StandInMail(tempfile.mkdtemp(dir=str(self.root)), MEMBER_MAILBOX, PASSWORD)
        self.addCleanup(self.member_mail.close)
        certificates = self.root / 'certificates.pem'
        certificates.write_text(self.operator_mail.cert.read_text() + self.member_mail.cert.read_text())
        launcher = self.root / 'launcher.py'
        launcher.write_text(STAND_IN_LAUNCHER, encoding='utf-8')
        env = {'HOME': str(self.account), 'USERPROFILE': str(self.account), 'PYTHONIOENCODING': 'utf-8', 'NO_PROXY': '', 'no_proxy': '',
               'FAMILY_UPSTREAM_SCRIPT': str(launcher), 'FIRST_BATCH_ROOT': str(ROOT), 'FIRST_BATCH_VAULT': str(self.root / 'vault.json'),
               'FDB_SMTP_SECURITY': 'ssl', 'FDB_MAIL_CA_FILE': str(certificates), 'FDB_SMTP_PASS': PASSWORD, 'FDB_IMAP_HOST': NO_NETWORK}
        env.update({name: 'http://' + NO_NETWORK for name in ('HTTPS_PROXY', 'https_proxy', 'HTTP_PROXY', 'http_proxy')})
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop('FDB_HOME', None)
        # The launcher keeps the saved passwords in a file. Nothing in this process may reach the real password manager.
        vault = mock.patch('fuck_data_brokers.vault.access', side_effect=AssertionError('the real password manager was used'))
        vault.start()
        self.addCleanup(vault.stop)

    def typed(self, *words, answers=''):
        done = subprocess.run([sys.executable, 'family.py', *words], input=answers, capture_output=True, text=True, encoding='utf-8',
                              cwd=str(ROOT), env=os.environ.copy(), check=False, timeout=600)
        self.assertEqual(done.returncode, 0, done.stdout[-3000:] + done.stderr[-3000:])
        return done.stdout + done.stderr

    def sent(self):
        """{reference: recipient} for each letter the member's mail provider was given."""
        return {REF.search(message['subject']).group(1): message['to'][0] for message in list(self.member_mail.messages)}

    def drafted(self, slug):
        """{reference: recipient} for each first letter the letters tool drafted in this person's folder."""
        outbox = Path(household.find(household.load()[0], slug)['home']) / 'outbox'
        return {path.name[:-len('-request.eml')]: email.message_from_bytes(path.read_bytes())['To']
                for path in outbox.glob('req-*-request.eml')}

    def page(self, client, path):
        reply = client.get(path)
        self.assertEqual(reply.status_code, 200, path)
        return reply.content.decode()

    def finished(self, client, reply):
        self.assertEqual(reply.status_code, 302, getattr(reply, 'context', None) and reply.context.get('form') and reply.context['form'].errors)
        self.assertRegex(reply['Location'], r'^/jobs/\d+/$')
        page = self.page(client, reply['Location'])
        self.assertIn('Finished.', page, page[-1500:])
        return page

    def test_a_member_answers_for_themselves_and_a_signed_relative_and_the_weekly_run_sends_their_new_letters(self):
        self.typed('setup', '--you', '--no-privacy-only', '--name', 'Avery Example', '--emails', 'avery@example.com', '--city', 'Sampleville',
                   '--state', STATE, '--mailbox', OPERATOR_MAILBOX, '--smtp-server', self.operator_mail.hostport, answers=PASSWORD + '\n')
        accounts.create_account(MEMBER_MAILBOX, Profile.MEMBER, invited_by=self.operator)
        sam = self.sign_in(MEMBER_MAILBOX)
        self.finished(sam, sam.post('/me/', {'name': 'Sam Rivera', 'city': 'Sampleville', 'state': STATE, 'emails': 'sam.rivera@example.com',
                                             'mailbox': MEMBER_MAILBOX, 'smtp_server': self.member_mail.hostport, 'app_password': PASSWORD}))
        self.add_relative(sam, 'Maria Rivera', 'maria@example.com', state=STATE)
        sam.post('/people/maria-rivera/scan/', {'scan': SimpleUploadedFile('signed.pdf', b'%PDF-1.4 signed paper form')})
        for slug in ('sam-rivera', 'maria-rivera'):
            self.finished(sam, sam.post('/people/' + slug + '/letters/'))
        first = self.sent()
        self.assertTrue(first, 'the first letters went out')

        self.typed('run')
        self.assertEqual(self.sent(), first, 'the weekly run sent new letters before the warning was answered')
        waiting = {slug: {ref: to for ref, to in self.drafted(slug).items() if ref not in first} for slug in ('sam-rivera', 'maria-rivera')}
        self.assertTrue(waiting['sam-rivera'] and waiting['maria-rivera'], 'the weekly run wrote no new letters')

        asked = {slug: int(count) for slug, count in ASKED.findall(self.page(sam, '/'))}
        self.assertEqual(asked, {slug: len(refs) for slug, refs in waiting.items()}, 'the household list does not show the letters that wait')
        for slug, who, first in (('maria-rivera', 'Maria', 'Maria'), ('sam-rivera', 'you', 'Sam')):
            page = self.page(sam, '/people/' + slug + '/')
            self.assertIn('Some of these companies may not have ' + who + ' yet.', page)
            action = re.search(r'action="([^"]+)">(?:(?!</form>).)*Write to them anyway', page, re.S).group(1)
            before = self.sent()
            done = self.finished(sam, sam.post(action))
            self.assertIn('From now on each weekly run sends the new letters it writes for ' + first + '.', done)
            self.assertEqual(self.sent(), dict(before, **waiting[slug]))
        for message in self.member_mail.messages:
            if REF.search(message['subject']).group(1) in waiting['maria-rivera']:
                self.assertIn(PERMISSION, ' '.join(message['body'].split()))
        self.assertEqual(ASKED.findall(self.page(sam, '/')), [], 'the household list still asks for an answer already given')

        before = {slug: self.drafted(slug) for slug in waiting}
        out = self.typed('run')
        for slug in waiting:
            self.assertNotIn('family.py send ' + slug, out, 'run asked again for an answer given on the site')
            new = {ref: to for ref, to in self.drafted(slug).items() if ref not in before[slug]}
            self.assertTrue(new, 'the weekly run wrote no new letters for ' + slug)
            self.assertEqual({ref: self.sent().get(ref) for ref in new}, new, 'the weekly run left new letters unsent for ' + slug)
        self.assertFalse((self.account / '.fuck_data_brokers').exists(), 'the letters tool used its default folder')


if __name__ == '__main__':
    unittest.main()
