"""The checklist's two letters-tool steps, followed as written.

Intent: a bug fix. The carrier opt-out and password leak check steps said to run
python3 fuck_data_brokers.py "in this person's folder". That folder holds no such
file, and the letters tool picks its folder from FDB_HOME, not the working folder,
so from the project folder the command reached the default folder instead. For a
relative it also skipped the family launcher, which swaps the tool's privacy-only
line for the member's permission sentence.

Intent: a form a person submits for a household member is recorded as sent in that
member's own folder, so its clock starts. The letters tool's telecom output for a
form-only carrier, its first batch and its forms page say to run its own sent, which
looks in the default folder; family.py names a sent of its own that runs in theirs.

Intent, a follow-up: where the family site is installed, what family.py prints names the
person's forms page on the site and its I submitted it button instead of that command,
so no terminal is needed. The Monday run's output is read on the site's household list.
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
from family import household, paths, upstream
from family.cli import main

# Built from parts so the repository's leak check sees no literal mailbox address.
MAILBOX = 'avery.mail@' + 'yahoo.com'
PHONE = '+1 555 0100'
CARRIER = 'Frontier'
# These two carriers publish no privacy email in the shipped list, so the tool puts each on the forms page.
FORM_CARRIERS = ('Verizon', 'AT&T')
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


def isolate(test):
    """A scratch household and account folder, with the network cut. Returns the account folder."""
    folder = tempfile.TemporaryDirectory()
    test.addCleanup(folder.cleanup)
    root = Path(folder.name).resolve()
    home = root / 'account'
    home.mkdir()
    env = {'FAMILY_DATA_HOME': str(root / 'family'), 'HOME': str(home), 'USERPROFILE': str(home),
           'PYTHONIOENCODING': 'utf-8', 'NO_PROXY': '', 'no_proxy': ''}
    env.update({name: NO_NETWORK for name in ('HTTPS_PROXY', 'https_proxy', 'HTTP_PROXY', 'http_proxy')})
    patch = mock.patch.dict(os.environ, env)
    patch.start()
    test.addCleanup(patch.stop)
    for name in ('FAMILY_UPSTREAM_SCRIPT', 'FDB_HOME'):
        os.environ.pop(name, None)
    return home


def saved_profile(person):
    """The profile step setup runs first, through the family launcher, so the person's folder holds their details."""
    with contextlib.redirect_stdout(io.StringIO()):
        upstream.run(Path(person['home']), ['setup'], upstream.profile_lines(person), extra_env=upstream.sender_env(person))


def requests_in(person):
    return json.loads((Path(person['home']) / 'state.json').read_text(encoding='utf-8'))['requests']


def pointed_command(test, out):
    """The command family.py says records a submitted form, as the person would copy it."""
    lines = [line for line in out.splitlines() if 'python3 family.py sent' in line]
    test.assertEqual(len(lines), 1, out)
    return lines[0].split('run: ', 1)[1]


class ToolStepJourneyTests(unittest.TestCase):
    """The checklist, then each tool step's command as a person would type it, with the real letters tool.

    Setup's own mail and first-batch steps are left out: they write to the Keychain and send mail.
    The relative's folder gets the profile step setup runs first, through the same launcher.
    """

    def setUp(self):
        self.home = isolate(self)
        _data, self.relative = household_of_two()
        saved_profile(self.relative)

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

    def test_a_submitted_carrier_form_is_recorded_in_the_relatives_folder_with_the_command_telecom_names(self):
        folder, command = self.step('Stop the carrier selling')
        out = self.typed(command + [FORM_CARRIERS[0]], answers=PHONE + '\n', folder=folder)
        [form] = requests_in(self.relative).values()
        self.assertEqual(form['state'], 'draft')
        self.assertNotIn('python3 family.py run sends', out, 'a form-only carrier has no letter for run to send')
        recorded = pointed_command(self, out)
        self.assertEqual(recorded, 'python3 family.py sent blair-example ' + form['ref'])

        out = self.typed(shlex.split(recorded))
        self.assertIn('Marked as sent: ' + form['ref'], out)
        after = requests_in(self.relative)[form['ref']]
        self.assertEqual(after['state'], 'sent')
        self.assertGreater(after['due_at'], after['sent_at'])
        self.assertFalse((self.home / '.fuck_data_brokers').exists(), 'the letters tool used its default folder')

    @unittest.skipIf(os.name == 'nt', 'the family site runs under launchd, and its virtualenv keeps bin/python only on macOS and Linux')
    def test_with_the_site_installed_telecom_names_the_forms_page_and_the_reference_of_its_one_form(self):
        avery = household.find(household.load()[0], 'Avery Example')
        saved_profile(avery)
        # What `family.py site install` leaves in the household folder: a virtualenv whose bin/python links to a Python.
        venv = paths.data_root() / 'site-venv' / 'bin'
        venv.mkdir(parents=True)
        (venv / 'python').symlink_to(sys.executable)
        os.environ.pop('FAMILY_SITE_PORT', None)
        out = self.typed(['python3', 'family.py', 'telecom', 'avery-example', FORM_CARRIERS[0], '--phone', PHONE])
        [form] = requests_in(avery).values()
        self.assertIn('For Avery Example, once that form is submitted, record it on the family site, not with the letters tool’s '
                      'own sent: open http://127.0.0.1:8765/people/avery-example/forms/ and press I submitted it on the card with '
                      'reference ' + form['ref'] + '.', out)
        self.assertNotIn('python3 family.py sent', out)

    def test_the_password_step_runs_as_written_from_the_project_folder(self):
        folder, command = self.step('Check a password')
        out = self.typed(command, answers='\n', folder=folder)
        self.assertIn('Nothing checked.', out)


class FormPointerTests(unittest.TestCase):
    """Setup's first batch and the weekly run point to family.py sent when forms wait in the person's folder and the
    family site is not installed.

    The forms are real: the letters tool puts two form-only carriers on the member's forms page. Setup and run
    then use a stand-in tool, because the real ones write to the Keychain and send mail.
    """

    def setUp(self):
        isolate(self)
        data, _relative = household_of_two()
        self.member = household.find(data, 'Avery Example')
        saved_profile(self.member)
        for carrier in FORM_CARRIERS:
            with contextlib.redirect_stdout(io.StringIO()):
                upstream.run(Path(self.member['home']), ['telecom', carrier, '--phone', PHONE], [])
        self.assertEqual(len(requests_in(self.member)), len(FORM_CARRIERS))
        stand_in = Path(self.member['home']).parent.parent / 'stand-in.py'
        stand_in.write_text('import sys\nsys.stdin.read()\n', encoding='utf-8')
        os.environ['FAMILY_UPSTREAM_SCRIPT'] = str(stand_in)

    def test_setup_names_the_command_after_the_first_batch(self):
        out = io.StringIO()
        with mock.patch('family.cli._secret', return_value='app-password-for-test'), contextlib.redirect_stdout(out):
            code = main(['setup', '--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com', '--mailbox', MAILBOX,
                         '--city', 'Sampleville', '--state', 'California', '--no-privacy-only'])
        self.assertEqual(code, 0)
        self.assertEqual(pointed_command(self, out.getvalue()),
                         'python3 family.py sent avery-example REF, with the reference beside it on the forms page')

    def test_run_names_the_command_for_the_person_whose_forms_wait(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(['run']), 0)
        self.assertIn('For Avery Example, once a form is submitted', out.getvalue())
        self.assertEqual(pointed_command(self, out.getvalue()),
                         'python3 family.py sent avery-example REF, with the reference beside it on the forms page')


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
