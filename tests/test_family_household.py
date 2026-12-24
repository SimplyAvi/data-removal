"""Household folder, setup, signed forms, and who a run may include.

Intent: the approved family-core spec. Records stay in a private folder outside
the project. Setup runs the letters tool’s setup, saves the mailbox password
with --remember, then runs optout-all once. Run includes the operator and each
signed person, and nobody else.
"""

import contextlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

import tests.test_family_support as support
from family import household, upstream
from family.errors import HouseholdError
from family.cli import main


PASSWORD = 'app-password-for-test'


class HouseholdTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        env = {'FAMILY_DATA_HOME': str(self.root / 'FamilyDataRemoval')}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop('FAMILY_UPSTREAM_SCRIPT', None)

    @unittest.skipUnless(os.name == 'posix', 'file modes are a POSIX thing')
    def test_the_household_folder_stays_out_of_the_project_and_is_private(self):
        # Spec: household.json and each FDB_HOME live in ~/FamilyDataRemoval, mode 0700, never in the repository.
        data, file = household.load()
        person = household.add_or_edit(
            data, name='Avery Example', emails=['avery.example@example.com'], city='Sampleville',
            state='California', mailbox='avery.privacy' + support.GMAIL, you=True, child=False, guardian='')
        household.save(data, file)
        self.assertEqual(stat.S_IMODE(file.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(file.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(Path(person['home']).stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(Path(person['home']).parent.stat().st_mode), 0o700)
        self.assertTrue(str(file).startswith(str(self.root)))
        self.assertFalse((support.ROOT / 'household.json').exists())
        self.assertNotIn(PASSWORD, file.read_text(encoding='utf-8'))

    def test_setup_without_a_password_saves_nothing(self):
        # Spec: setup saves the mail password to the Keychain; with none entered, nothing is saved.
        script, log = recorder(self.root)
        os.environ['FAMILY_UPSTREAM_SCRIPT'] = str(script)
        with mock.patch('family.cli._secret', return_value=''), mock.patch('sys.stderr'):
            code = main(['setup', '--you', '--privacy-only', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                         '--city', 'Sampleville', '--state', 'California', '--mailbox', 'avery.privacy' + support.GMAIL])
        self.assertEqual(code, 1)
        self.assertFalse(log.exists())
        self.assertFalse((self.root / 'FamilyDataRemoval' / 'household.json').exists())

    def test_a_piped_setup_asks_the_letters_tool_to_remember_the_password(self):
        script, log = recorder(self.root)
        env = os.environ.copy()
        env['FAMILY_UPSTREAM_SCRIPT'] = str(script)
        completed = subprocess.run(
            [sys.executable, str(support.ROOT / 'family.py'), 'setup', '--you', '--privacy-only',
             '--name', 'Avery Example', '--emails', 'avery.example@example.com',
             '--city', 'Sampleville', '--state', 'CA', '--mailbox', 'avery.privacy' + support.GMAIL],
            input=PASSWORD + '\n', text=True, capture_output=True, cwd=str(support.ROOT), env=env, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
        calls = json.loads(log.read_text(encoding='utf-8'))
        self.assertEqual([call['argv'] for call in calls], [
            ['setup'],
            ['setup', '--mail', 'smtp', '--remember'],
            ['optout-all'],
        ])
        self.assertEqual(calls[2]['stdin'].strip(), 'S')
        self.assertNotIn(PASSWORD, json.dumps([call['argv'] for call in calls]))
        self.assertIn(PASSWORD, calls[1]['stdin'])
        self.assertNotIn(PASSWORD, completed.stdout)
        self.assertNotIn(PASSWORD, completed.stderr)
        household_file = Path(env['FAMILY_DATA_HOME']) / 'household.json'
        self.assertNotIn(PASSWORD, household_file.read_text(encoding='utf-8'))
        homes = {call['home'] for call in calls}
        self.assertEqual(len(homes), 1)
        home = Path(next(iter(homes)))
        self.assertTrue(str(home).startswith(env['FAMILY_DATA_HOME']))
        if os.name == 'posix':  # file modes are a POSIX thing
            self.assertEqual(stat.S_IMODE(home.stat().st_mode), 0o700)

    def test_profile_answers_match_the_letters_tool_setup(self):
        # The answer list is what setup sends. The letters tool must store those fields, not a password.
        person = {
            'name': 'Avery Example', 'mailbox': 'avery.privacy' + support.GMAIL,
            'emails': ['avery.example@example.com'], 'city': 'Sampleville', 'state': 'California',
            'place': 'california', 'mailbox_private': True,
        }
        home = self.root / 'one-home'
        home.mkdir(mode=0o700)
        env = os.environ.copy()
        env['FDB_HOME'] = str(home)
        env.pop('FAMILY_UPSTREAM_SCRIPT', None)
        completed = subprocess.run(
            [sys.executable, str(support.ROOT / 'fuck_data_brokers.py'), 'setup'],
            input='\n'.join(upstream.profile_lines(person)) + '\n', text=True, capture_output=True,
            cwd=str(support.ROOT), env=env, check=False, timeout=60)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        profile = json.loads((home / 'state.json').read_text(encoding='utf-8'))['profile']
        self.assertEqual(profile['name'], 'Avery Example')
        self.assertEqual(profile['email'], 'avery.privacy' + support.GMAIL)
        self.assertEqual(profile['email2'], 'avery.example@example.com')
        self.assertEqual(profile['place'], 'california')
        self.assertIs(profile['reply_only'], True)
        self.assertNotIn('password', (home / 'state.json').read_text(encoding='utf-8').casefold())

    def test_signed_scan_is_copied_and_the_date_is_recorded(self):
        data, file = _person(you=True)
        member = household.add_or_edit(
            data, name='Blair Example', emails=['blair.example@example.com'], city='Sampleville',
            state='California', mailbox='blair.privacy' + support.GMAIL, you=False, child=False, guardian='')
        scan = self.root / 'scan.pdf'
        scan.write_bytes(b'%PDF-1.4 stand-in signed form')
        target = household.record_signature(member, scan, when='2026-12-21')
        household.save(data, file)
        self.assertEqual(member['signed_on'], '2026-12-21')
        self.assertEqual(target.read_bytes(), b'%PDF-1.4 stand-in signed form')
        self.assertTrue(str(target).startswith(member['home']))
        self.assertEqual(scan.read_bytes(), b'%PDF-1.4 stand-in signed form')
        if os.name == 'posix':  # file modes are a POSIX thing
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)

    def test_run_includes_the_operator_and_signed_people_only(self):
        script, log = recorder(self.root)
        os.environ['FAMILY_UPSTREAM_SCRIPT'] = str(script)
        data, file = _person(you=True)
        signed = household.add_or_edit(
            data, name='Blair Example', emails=['blair.example@example.com'], city='Sampleville',
            state='California', mailbox='blair.privacy' + support.GMAIL, you=False, child=False, guardian='')
        unsigned = household.add_or_edit(
            data, name='Casey Example', emails=['casey.example@example.com'], city='Sampleville',
            state='California', mailbox='casey.privacy' + support.GMAIL, you=False, child=False, guardian='')
        household.record_signature(signed, _scan(self.root), when='2026-12-21')
        household.save(data, file)
        self.assertEqual(main(['run']), 0)
        calls = json.loads(log.read_text(encoding='utf-8'))
        self.assertEqual([call['argv'] for call in calls], [
            ['auto', '--send', '--inbox', '--limit', '20'],
            ['auto', '--send', '--inbox', '--limit', '20'],
        ])
        self.assertEqual([call['home'] for call in calls], [data['people'][0]['home'], signed['home']])
        self.assertNotIn(unsigned['home'], [call['home'] for call in calls])

    def test_run_and_send_say_why_a_withdrawn_or_paused_person_is_skipped(self):
        # Intent: a skipped line must give the real reason, not always a missing form.
        script, _log = recorder(self.root)
        os.environ['FAMILY_UPSTREAM_SCRIPT'] = str(script)
        data, file = _person(you=True)
        for name, mark in (('Blair Example', 'withdrawn'), ('Casey Example', 'paused')):
            person = household.add_or_edit(
                data, name=name, emails=[name.split()[0].lower() + '@example.com'], city='Sampleville',
                state='California', mailbox=name.split()[0].lower() + '.privacy' + support.GMAIL, you=False, child=False, guardian='')
            household.record_signature(person, _scan(self.root), when='2026-12-21')
            person[mark] = '2026-12-22'
        household.save(data, file)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            main(['run'])
        self.assertIn('Skipped Blair Example: withdrew on 2026-12-22.', out.getvalue())
        self.assertIn("Skipped Casey Example: paused on 2026-12-22 because their member's account was removed.", out.getvalue())
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = main(['send', 'Casey Example'])
        self.assertNotEqual(code, 0)
        self.assertIn('paused on 2026-12-22', err.getvalue())
        self.assertNotIn('signed form is recorded', err.getvalue())

    def test_status_shows_the_signed_date(self):
        data, file = _person(you=True)
        member = household.add_or_edit(
            data, name='Blair Example', emails=['blair.example@example.com'], city='Sampleville',
            state='California', mailbox='blair.privacy' + support.GMAIL, you=False, child=False, guardian='')
        household.record_signature(member, _scan(self.root), when='2026-12-21')
        household.save(data, file)
        lines = '\n'.join(household.status_lines(data))
        self.assertIn('Blair Example', lines)
        self.assertIn('signed 2026-12-21', lines)
        self.assertIn('form waiting', lines)


class SharedNameTests(unittest.TestCase):
    """Shared names (DAR-68): two households may each hold a person with the same full name, and nothing about one
    household's people decides what another household's answer or page address looks like."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.dict(os.environ, {'FAMILY_DATA_HOME': str(Path(folder.name).resolve() / 'FamilyDataRemoval')})
        patch.start()
        self.addCleanup(patch.stop)
        self.data, _file = _person(you=True)
        self.sam = household.add_or_edit(
            self.data, name='Sam Rivera', emails=['sam.old@example.com'], city='Sampleville', state='California',
            mailbox='sam.rivera' + support.GMAIL, you=False, child=False, guardian='', own=True, tail=True)

    def relative(self, name, sender=None, city='Sampleville', tail=False):
        person = household.add_or_edit(
            self.data, name=name, emails=[name.lower().replace(' ', '.') + '@example.com'], city=city, state='California',
            mailbox='', you=False, child=False, guardian='', sender=sender, tail=tail)
        if sender:
            # The website records who added a relative (portal.hh.add_relative); the command line adds for the operator.
            person['added_by'] = sender['slug']
        return person

    def test_a_relative_is_looked_up_only_in_the_household_that_adds_them(self):
        averys = self.relative('Maria Rivera')
        before = dict(averys)
        sams = self.relative('Maria Rivera', sender=self.sam, tail=True)
        self.assertIsNot(sams, averys)
        self.assertEqual((sams['mailbox_owner'], averys['mailbox_owner']), ('Sam Rivera', 'Avery Example'))
        again = self.relative('maria  RIVERA', sender=self.sam, city='Austin', tail=True)
        self.assertIs(again, sams)
        self.assertEqual(averys, before)

    def test_a_person_added_on_the_site_gets_a_tail_on_their_folder_name_whether_or_not_the_plain_name_is_free(self):
        sams = self.relative('Maria Rivera', sender=self.sam, tail=True)
        averys = self.relative('Maria Rivera', tail=True)
        for person in (self.sam, sams, averys):
            self.assertRegex(person['slug'], r'^(sam|maria)-rivera-[a-z2-9]{4}$')
        self.assertNotEqual(sams['slug'], averys['slug'])

    def test_a_name_two_people_hold_is_found_by_folder_name_and_the_bare_name_lists_both(self):
        averys = self.relative('Maria Rivera')
        sams = self.relative('Maria Rivera', sender=self.sam, tail=True)
        with self.assertRaises(HouseholdError) as raised:
            household.find(self.data, 'maria rivera')
        self.assertEqual(str(raised.exception), 'More than one person is named maria rivera. Use their folder name instead: '
                         + averys['slug'] + ', ' + sams['slug'] + '.')
        self.assertIs(household.find(self.data, sams['slug']), sams)
        self.assertIs(household.find(self.data, 'maria-rivera'), averys)

    def test_each_of_two_members_who_share_a_name_sends_for_their_own_relatives(self):
        # Letters go from the sender's mailbox, so a sender found by name could mail from the other household's mailbox.
        other_sam = household.add_or_edit(
            self.data, name='Sam Rivera', emails=['sam.austin@example.com'], city='Austin', state='Texas',
            mailbox='sam.austin' + support.GMAIL, you=False, child=False, guardian='', own=True, tail=True)
        first = self.relative('Nora Rivera', sender=self.sam, tail=True)
        second = self.relative('Nora Rivera', sender=other_sam, tail=True)
        self.assertEqual((household.sender_slug(self.data, first), household.sender_slug(self.data, second)),
                         (self.sam['slug'], other_sam['slug']))
        self.assertEqual([person['slug'] for person in household.relatives_sent_by(self.data, other_sam)], [second['slug']])


def _person(you):
    data, file = household.load()
    household.add_or_edit(
        data, name='Avery Example', emails=['avery.example@example.com'], city='Sampleville',
        state='California', mailbox='avery.privacy' + support.GMAIL, you=you, child=False, guardian='')
    return data, file


def _scan(root):
    path = root / 'signed.pdf'
    path.write_bytes(b'%PDF-1.4 stand-in')
    return path


def recorder(root):
    path = root / 'recorder.py'
    log = root / 'calls.json'
    path.write_text(textwrap.dedent('''\
        import json, os, sys
        log = os.environ["RECORDER_LOG"]
        calls = json.loads(open(log, encoding="utf-8").read()) if os.path.exists(log) else []
        calls.append({"argv": sys.argv[1:], "home": os.environ.get("FDB_HOME", ""), "stdin": sys.stdin.read()})
        open(log, "w", encoding="utf-8").write(json.dumps(calls))
    '''))
    os.environ['RECORDER_LOG'] = str(log)
    return path, log


if __name__ == '__main__':
    unittest.main()
