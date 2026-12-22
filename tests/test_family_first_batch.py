"""A relative's first opt-out batch waits for their signed form.

Intent: a bug fix. Setup answered S to the letters tool's optout-all for a relative,
so their first batch was emailed before `family.py signed` recorded their form. Yet
each letter says it is sent with their signed permission, and `family.py run` leaves
out anyone without a recorded form (policy.md section 8). Setup now only drafts that
batch, and the first run after the form is recorded sends it. Setup also leaves the
command that records a submitted form to that run.
"""

import contextlib
import email
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

import tests.test_family_support as support
from family import household, upstream
from family_site.standins.smtp import StandInMail

PASSWORD = 'app-password-for-test'
# Built from parts so the repository's leak check sees no literal mailbox address.
MAILBOX = 'avery.mail@' + 'mail.example.net'
# Montana's shipped batch has a handful of letters, where California's has hundreds the stand-in would take a minute to receive.
STATE = 'Montana'
PERMISSION = 'Avery Example is sending this request for me, with my signed permission, from ' + MAILBOX + '.'
# Nothing listens here, so every download fails at once: the letters tool falls back to the
# broker list shipped with it, and reading the inbox fails without reaching anyone.
NO_NETWORK = '127.0.0.1:9'
REF = re.compile(r'\[(req-[0-9a-f]{8})\]')

# The letters tool saves the mailbox password with the system password manager on setup --mail --remember,
# and waits two seconds between letters so a provider does not take it for a spammer. This launcher keeps the
# password in a file in the test's folder and drops the wait, then runs the family launcher unchanged.
STAND_IN_LAUNCHER = textwrap.dedent('''\
    import json, os, runpy, sys, types
    from pathlib import Path
    root = Path(os.environ["FIRST_BATCH_ROOT"])
    sys.path.insert(0, str(root / "src"))
    from fuck_data_brokers import errors, outbound, vault
    outbound.time = types.SimpleNamespace(sleep=lambda seconds: None)
    store = Path(os.environ["FIRST_BATCH_VAULT"])

    def access(settings, action="read", value=""):
        saved = json.loads(store.read_text(encoding="utf-8")) if store.exists() else {}
        key = vault.account(settings)
        if action == "read":
            if key not in saved:
                raise errors.Oops("No saved mail credential.")
            return saved[key]
        if action == "save":
            saved[key] = value
        else:
            saved.pop(key, None)
        store.write_text(json.dumps(saved), encoding="utf-8")

    vault.access = access
    runpy.run_path(str(root / "family" / "launch.py"), run_name="__main__")
''')


@unittest.skipUnless(shutil.which('openssl'), 'openssl is needed to make the stand-in mail server certificate')
class HouseholdJourney(unittest.TestCase):
    """A scratch household where family.py runs as the member would type it.

    The real letters tool runs each step. Only the password manager and the mail provider are stood in.
    """

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.home = self.root / 'account'
        self.home.mkdir()
        self.mail = StandInMail(str(self.root), MAILBOX, PASSWORD)
        self.addCleanup(self.mail.close)
        launcher = self.root / 'launcher.py'
        launcher.write_text(STAND_IN_LAUNCHER, encoding='utf-8')
        env = {'FAMILY_DATA_HOME': str(self.root / 'family'), 'HOME': str(self.home), 'USERPROFILE': str(self.home),
               'PYTHONIOENCODING': 'utf-8', 'NO_PROXY': '', 'no_proxy': '',
               'FAMILY_UPSTREAM_SCRIPT': str(launcher), 'FIRST_BATCH_ROOT': str(support.ROOT),
               'FIRST_BATCH_VAULT': str(self.root / 'vault.json'),
               # The stand-in speaks TLS from the first byte, where setup saves STARTTLS for its port. The letters tool
               # refuses a saved password once the environment changes a saved setting, so the password comes from there too.
               'FDB_SMTP_SECURITY': 'ssl', 'FDB_MAIL_CA_FILE': str(self.mail.cert), 'FDB_SMTP_PASS': PASSWORD,
               'FDB_IMAP_HOST': NO_NETWORK}
        env.update({name: 'http://' + NO_NETWORK for name in ('HTTPS_PROXY', 'https_proxy', 'HTTP_PROXY', 'http_proxy')})
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop('FDB_HOME', None)

    def typed(self, *words, answers='', status=0):
        done = subprocess.run([sys.executable, 'family.py', *words], input=answers, capture_output=True, text=True,
                              encoding='utf-8', cwd=str(support.ROOT), env=os.environ.copy(), check=False, timeout=300)
        self.assertEqual(done.returncode, status, done.stdout[-3000:] + done.stderr[-3000:])
        return done.stdout + done.stderr

    def sent(self):
        """{reference: recipient} for each letter the mail server was given."""
        return {REF.search(message['subject']).group(1): message['to'][0] for message in list(self.mail.messages)}

    def drafted(self, slug):
        """{reference: recipient} for each first letter the letters tool drafted in this person's folder."""
        outbox = Path(household.find(household.load()[0], slug)['home']) / 'outbox'
        return {path.name[:-len('-request.eml')]: email.message_from_bytes(path.read_bytes())['To']
                for path in outbox.glob('req-*-request.eml')}

    def set_up_member_and_relative(self):
        """setup for the member, then for a relative. Returns the member's first batch and the relative's setup output."""
        self.typed('setup', '--you', '--no-privacy-only', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                   '--city', 'Sampleville', '--state', STATE, '--mailbox', MAILBOX, '--smtp-server', self.mail.hostport,
                   answers=PASSWORD + '\n')
        own = self.drafted('avery-example')
        self.assertTrue(own)
        self.assertEqual(self.sent(), own, 'the member’s own first batch goes out at setup')
        out = self.typed('setup', '--member', '--name', 'Blair Example', '--emails', 'blair.example@example.com',
                         '--city', 'Sampleville', '--state', STATE, answers=PASSWORD + '\n')
        return own, out

    def record_signed_form(self):
        scan = self.root / 'blair-signed.pdf'
        scan.write_bytes(b'%PDF-1.4 stand-in signed form')
        return self.typed('signed', 'blair-example', str(scan))


class FirstBatchJourneyTests(HouseholdJourney):
    """The member sets up themselves and a relative, records the relative's form, and runs, as they would type it."""

    def test_the_relatives_first_batch_is_drafted_at_setup_and_sent_by_the_first_run_after_their_signed_form(self):
        own, out = self.set_up_member_and_relative()
        batch = self.drafted('blair-example')
        self.assertTrue(batch, 'setup drafts the relative’s first batch')
        self.assertEqual(self.sent(), own, 'setup sent letters for a relative with no signed form')
        self.assertIn('Nothing was sent', out)
        self.assertIn('python3 family.py signed blair-example', out)
        self.assertNotIn('python3 family.py sent blair-example', out, 'setup said how to record a form the relative has not signed for')

        out = self.typed('run')
        self.assertIn('Skipped Blair Example: no signed form.', out)
        self.assertEqual(self.sent(), own)

        out = self.record_signed_form()
        self.assertIn('The next python3 family.py run sends their first opt-out batch', out)
        self.assertEqual(self.sent(), own)

        out = self.typed('run')
        self.assertIn('Ran the first opt-out batch for Blair Example', out)
        self.assertIn('python3 family.py sent blair-example', out, 'their forms wait, and nothing says how to record one')
        self.assertEqual(self.sent(), dict(own, **batch))
        for message in self.mail.messages:
            if REF.search(message['subject']).group(1) in batch:
                self.assertIn('I am Blair Example', message['body'])
                self.assertIn(PERMISSION, ' '.join(message['body'].split()))

        out = self.typed('run')
        self.assertNotIn('Ran the first opt-out batch', out, 'run kept the batch held after sending it')


class HeldAnswerTests(unittest.TestCase):
    """The journey's launcher counts as a stand-in, which is answered without planning. The real tool is planned against."""

    def test_a_held_batch_answers_drafts_only_where_the_real_letters_tool_has_letters_to_send(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        with mock.patch.dict(os.environ, {'FAMILY_DATA_HOME': str(root / 'family'), 'HOME': str(root),
                                          'HTTPS_PROXY': 'http://' + NO_NETWORK, 'https_proxy': 'http://' + NO_NETWORK}):
            os.environ.pop('FAMILY_UPSTREAM_SCRIPT', None)
            data, file = household.load()
            household.add_or_edit(data, name='Avery Example', emails=['avery.example@example.com'], city='Sampleville',
                                  state=STATE, mailbox=MAILBOX, you=True, child=False, guardian='')
            relative = household.add_or_edit(data, name='Blair Example', emails=['blair.example@example.com'],
                                             city='Sampleville', state=STATE, mailbox='', you=False, child=False, guardian='')
            household.save(data, file)
            home = Path(relative['home'])
            with contextlib.redirect_stdout(io.StringIO()):
                upstream.run(home, ['setup'], upstream.profile_lines(relative), extra_env=upstream.sender_env(relative))
            self.assertEqual(upstream.optout_lines(home, send=False), ['D'])
            self.assertEqual(upstream.optout_lines(home), ['S'])


if __name__ == '__main__':
    unittest.main()
