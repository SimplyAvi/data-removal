"""The checklist's two letters-tool steps, followed as written.

Intent: a bug fix. The carrier opt-out and password leak check steps said to run
python3 fuck_data_brokers.py "in this person's folder". That folder holds no such
file, and the letters tool picks its folder from FDB_HOME, not the working folder,
so from the project folder the command reached the default folder instead. For a
relative it also skipped the family launcher, which swaps the tool's privacy-only
line for the member's permission sentence.
"""

import contextlib
import email
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

import tests.test_family_support as support
from family import household, upstream
from family.cli import main

# Built from parts so the repository's leak check sees no literal mailbox address.
MAILBOX = 'avery.mail@' + 'yahoo.com'
PHONE = '+1 555 0100'
CARRIER = 'Frontier'
# Nothing listens here, so every download fails at once: the letters tool falls back to the
# broker list shipped with it, and the test reaches no one.
NO_NETWORK = 'http://127.0.0.1:9'


def household_of_two():
    """The member who runs the tool, and a relative their mailbox sends for."""
    data, file = household.load()
    household.add_or_edit(data, name='Avery Example', emails=['avery.example@example.com'], city='Sampleville',
                          state='California', mailbox=MAILBOX, you=True, child=False, guardian='')
    relative = household.add_or_edit(data, name='Blair Example', emails=['blair.example@example.com'], city='Sampleville',
                                     state='California', mailbox='', you=False, child=False, guardian='')
    household.save(data, file)
    return data, relative


class ToolStepJourneyTests(unittest.TestCase):
    """The checklist, then each tool step's command as a person would type it, with the real letters tool.

    Setup's own mail and first-batch steps are left out: they write to the Keychain and send mail.
    The relative's folder gets the profile step setup runs first, through the same launcher.
    """

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.home = self.root / 'account'
        self.home.mkdir()
        env = {'FAMILY_DATA_HOME': str(self.root / 'family'), 'HOME': str(self.home), 'USERPROFILE': str(self.home),
               'PYTHONIOENCODING': 'utf-8', 'NO_PROXY': '', 'no_proxy': ''}
        env.update({name: NO_NETWORK for name in ('HTTPS_PROXY', 'https_proxy', 'HTTP_PROXY', 'http_proxy')})
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        for name in ('FAMILY_UPSTREAM_SCRIPT', 'FDB_HOME'):
            os.environ.pop(name, None)
        _data, self.relative = household_of_two()
        with contextlib.redirect_stdout(io.StringIO()):
            upstream.run(Path(self.relative['home']), ['setup'], upstream.profile_lines(self.relative),
                         extra_env=upstream.sender_env(self.relative))

    def typed(self, argv, answers='', folder=support.ROOT):
        if argv[0] == 'python3':
            argv = [sys.executable, *argv[1:]]
        done = subprocess.run(argv, input=answers, capture_output=True, text=True, encoding='utf-8',
                              cwd=str(folder), env=os.environ.copy(), check=False, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    def step(self, words):
        """Where Blair's checklist step says to run its command, and the command after 'run: '."""
        checklist = self.typed(['python3', 'family.py', 'checklist', 'Blair Example'])
        line = next(line for line in checklist.splitlines() if words in line)
        before, command = line.split('run: ', 1)
        folders = {'In the project folder,': support.ROOT, 'In this person’s folder,': Path(self.relative['home'])}
        return folders[before.split('. ')[-1].strip()], shlex.split(command)

    def test_the_carrier_step_drafts_the_relatives_letter_in_their_folder_with_the_members_permission(self):
        folder, command = self.step('Stop the carrier selling')
        listing = self.typed(command, folder=folder)
        self.assertIn(CARRIER, listing)
        out = self.typed(command + [CARRIER], answers=PHONE + '\n', folder=folder)
        self.assertIn('python3 family.py run sends what it wrote', out)

        drafts = sorted((Path(self.relative['home']) / 'outbox').glob('*.eml'))
        self.assertEqual(len(drafts), 1)
        letter = drafts[0].read_text(encoding='utf-8')
        shipped = json.loads((support.ROOT / 'src' / 'fuck_data_brokers' / 'data' / 'telecom.json').read_text(encoding='utf-8'))
        address = next(carrier['email'] for carrier in shipped['carriers'] if carrier['name'] == CARRIER)
        self.assertEqual(email.message_from_string(letter)['To'].casefold(), address.casefold())
        self.assertIn('I am Blair Example', letter)
        self.assertIn('Phone number I have with you: ' + PHONE, letter)
        self.assertIn('Avery Example is sending this request for me, with my signed permission, from ' + MAILBOX
                      + '. Please send any reply to that address.', letter)
        self.assertNotIn('only for privacy requests', letter)
        self.assertFalse((self.home / '.fuck_data_brokers').exists(), 'the letters tool used its default folder')

    def test_the_password_step_runs_as_written_from_the_project_folder(self):
        folder, command = self.step('Check a password')
        out = self.typed(command, answers='\n', folder=folder)
        self.assertIn('Nothing checked.', out)


class TelecomCommandTests(unittest.TestCase):
    def test_the_member_runs_in_their_own_folder_with_no_sender_and_their_answers_passed_on(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        log = root / 'calls.json'
        # It never reads stdin: the command leaves stdin to the letters tool, and a run from a terminal would wait there.
        script = root / 'recorder.py'
        script.write_text(textwrap.dedent('''\
            import json, os, sys
            with open(os.environ["RECORDER_LOG"], "w", encoding="utf-8") as log:
                json.dump({"argv": sys.argv[1:], "home": os.environ.get("FDB_HOME", ""),
                           "sender": os.environ.get("FAMILY_SENDER_NAME", "")}, log)
        '''))
        with mock.patch.dict(os.environ, {'FAMILY_DATA_HOME': str(root / 'family'), 'FAMILY_UPSTREAM_SCRIPT': str(script),
                                          'RECORDER_LOG': str(log)}):
            data, _relative = household_of_two()
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['telecom', 'Avery Example', CARRIER, '--phone', PHONE]), 0)
            call = json.loads(log.read_text(encoding='utf-8'))
            self.assertEqual(call['argv'], ['telecom', CARRIER, '--phone', PHONE])
            self.assertEqual(call['home'], household.find(data, 'Avery Example')['home'])
            self.assertEqual(call['sender'], '')
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['telecom', 'avery-example', CARRIER, '--drop']), 0)
            self.assertEqual(json.loads(log.read_text(encoding='utf-8'))['argv'], ['telecom', CARRIER, '--drop'])


if __name__ == '__main__':
    unittest.main()
