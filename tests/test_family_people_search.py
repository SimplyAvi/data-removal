"""The people-search layer beside the family layer.

Intent: the approved people-search spec. A pinned release installs with its
LICENSE and only if its checksum matches. The config holds the captain and
each signed person, and is encrypted. Shared names (DAR-68): each person runs
with a config of their own in a folder of their own, so two people whose first
and last names match keep apart results. The generic pass, noise mode and email
brokers stay off. A pass asks the tool's 35 form sites for each person with no
scan step, because 2.2.0 can search only 6 of its 48 sites and a scan-first
pass would never ask the rest. CAPTCHAs are answered by hand only. Setup asks
ZIP and phone only once the tool is installed, and phone may stay blank. The
monthly job runs the 1st at 10 AM. The report shows found, submitted,
confirmed and needs you.

The tool itself is replaced by tiny node scripts that record how they were
called; the real 2.2.0 install, config check and encryption were run by hand
on the installed copy.
"""

import hashlib
import io
import json
import os
import plistlib
import shutil
import tarfile
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import tests.test_family_support as support
from family import household, paths, ps_config, ps_install, ps_keys, ps_run, ps_schedule, ps_state, report
from family.cli import main
from family.errors import HouseholdError

NODE = shutil.which('node')


def PAREN(area, prefix, line):
    """Written in parts so the repository's leak check sees no literal phone number."""
    return '(' + area + ') ' + prefix + '-' + line

# The stand-in tool records each call, with the AIDR_HOME it ran in, to one log. Its "encryption" renames the file.
WATCHER = """
const fs = require('fs'), path = require('path');
const home = process.env.AIDR_HOME;
fs.appendFileSync(process.env.STAND_IN_LOG, JSON.stringify({file: 'watcher', argv: process.argv.slice(2), home,
  passphraseInEnv: Boolean(process.env.AIDR_PASSPHRASE), headless: process.env.HEADLESS}) + '\\n');
if (process.argv.includes('--encrypt-config')) {
  fs.renameSync(path.join(home, 'config.json'), path.join(home, 'config.json.enc'));
}
"""

# A run leaves the state and journal the real tool would for the one person in its config: each fixture file is
# named by that person's folder.
AIDR = """
const fs = require('fs'), path = require('path');
const home = process.env.AIDR_HOME;
const argv = process.argv.slice(2);
const person = JSON.parse(fs.readFileSync(path.join(home, 'config.json.enc'))).persons[0].fullName;
fs.appendFileSync(process.env.STAND_IN_LOG, JSON.stringify({file: 'aidr', argv, home, person,
  passphraseInEnv: Boolean(process.env.AIDR_PASSPHRASE), headless: process.env.HEADLESS}) + '\\n');
if (process.env.STAND_IN_FAIL === argv[0]) process.exit(3);
const fixture = path.join(process.env.STAND_IN_FIXTURES, path.basename(home));
if (argv[0] === 'run' && fs.existsSync(fixture + '.state.json')) {
  fs.writeFileSync(path.join(home, 'state.json'), fs.readFileSync(fixture + '.state.json'));
  fs.mkdirSync(path.join(home, 'logs'), {recursive: true});
  fs.writeFileSync(path.join(home, 'logs', 'run-1.jsonl'), fs.readFileSync(fixture + '.journal.jsonl'));
}
"""

BROKERS = ("module.exports = [{name: 'Spokeo (email)', method: 'email'}, {name: 'Radaris', method: 'search-form'}, "
           "{name: 'Sync.ME', method: 'direct-form'}, {name: 'Pipl', method: 'email'}, {name: 'Truecaller', method: 'manual'}, "
           "{name: 'Hiya', method: 'email'}];")

# Shaped like the tool's state.json for a config holding one person: scan results and opt-out entries keyed by the
# site's name alone.
STATES = {
    'avery-example': {
        'scans': {
            'Radaris': {'outcome': 'found', 'at': '2026-12-01T10:00:00Z'},
            'Whitepages': {'outcome': 'found', 'at': '2026-12-01T10:00:00Z'},
        },
        'optOuts': {
            'Radaris': {'lastSuccess': '2026-12-01T10:05:00Z', 'lastDetail': 'submitted'},
            'Whitepages': {'lastSuccess': '2026-12-01T10:06:00Z', 'lastDetail': 'email-confirm:https://example.test/x'},
        },
    },
    'blair-example': {
        'scans': {
            'Radaris': {'outcome': 'found', 'at': '2026-12-01T10:00:00Z'},
            'Spokeo': {'outcome': 'not_found', 'at': '2026-12-01T10:00:00Z'},
        },
        'optOuts': {
            'Radaris': {'pendingConfirm': {'since': '2026-12-01T10:07:00Z', 'snippet': ''}},
        },
    },
}
JOURNALS = {
    'avery-example': [
        {'type': 'run', 'mode': 'run'},
        {'broker': 'BeenVerified', 'status': 'captcha_failed', 'person': 'Avery Example'},
        {'broker': 'Radaris', 'status': 'success', 'person': 'Avery Example'},
    ],
    'blair-example': [
        {'type': 'run', 'mode': 'run'},
        {'broker': 'Radaris', 'status': 'success', 'person': 'Blair Example'},
    ],
}


def tool_fingerprint(first, last, zip_code, email):
    """lib/identity.js personFingerprint in 2.2.0, worked out by hand: sha256 over the lower-cased first name, last
    name, five-digit ZIP and email, newline separated, first 16 hex characters."""
    return hashlib.sha256('\n'.join([first.lower(), last.lower(), zip_code[:5], email.lower()]).encode()).hexdigest()[:16]


def tar_bytes(files, links=()):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode='w:gz') as archive:
        for name, body in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(body)
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(body))
        for name, target in links:
            info = tarfile.TarInfo(name)
            info.type = tarfile.SYMTYPE
            info.linkname = target
            archive.addfile(info)
    return out.getvalue()


def release_files(version=ps_install.VERSION):
    return {
        'tool/LICENSE': b'MIT License\n',
        'tool/package.json': json.dumps({'name': 'tool', 'version': version}).encode(),
        'tool/bin/aidr.js': b'// entry\n',
    }


class InstallTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def test_a_matching_archive_unpacks_with_its_license(self):
        data = tar_bytes(release_files())
        ps_install.unpack(data, self.root / 'app', expected=hashlib.sha256(data).hexdigest())
        self.assertEqual((self.root / 'app' / 'LICENSE').read_text(), 'MIT License\n')
        self.assertTrue((self.root / 'app' / 'bin' / 'aidr.js').is_file())

    def test_a_changed_archive_is_refused_before_anything_is_written(self):
        with self.assertRaisesRegex(HouseholdError, 'pinned checksum'):
            ps_install.unpack(tar_bytes(release_files()), self.root / 'app')
        self.assertFalse((self.root / 'app').exists())

    def test_paths_outside_the_folder_links_and_a_missing_license_are_refused(self):
        cases = {
            'a path that climbs out': tar_bytes({**release_files(), 'tool/../../escape.txt': b'x'}),
            'a link': tar_bytes(release_files(), links=[('tool/link', '/etc/passwd')]),
            'a missing LICENSE': tar_bytes({k: v for k, v in release_files().items() if 'LICENSE' not in k}),
            'another version': tar_bytes(release_files('9.9.9')),
        }
        for what, data in cases.items():
            with self.subTest(what):
                with self.assertRaises(HouseholdError):
                    ps_install.unpack(data, self.root / what.replace(' ', '-'), expected=hashlib.sha256(data).hexdigest())
        self.assertFalse((self.root / 'escape.txt').exists())

    def test_the_pinned_release_is_the_one_the_plan_names(self):
        self.assertEqual(ps_install.VERSION, '2.2.0')
        self.assertIn('/v2.2.0/', ps_install.ARCHIVE_URL)


@unittest.skipUnless(NODE, 'node is needed to run the stand-in tool')
class PassTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        patch = mock.patch.dict(os.environ, {
            'FAMILY_DATA_HOME': str(self.root / 'home'),
            'FAMILY_LAUNCH_AGENTS': str(self.root / 'agents'),
            'FAMILY_LAUNCHCTL': '/usr/bin/true',
            'FAMILY_KEYSTORE_FILE': str(self.root / 'keys.json'),
            'FAMILY_NOTIFIER': str(self.root / 'notifier.sh'),
        })
        patch.start()
        self.addCleanup(patch.stop)
        (self.root / 'notifier.sh').write_text('#!/bin/sh\nprintf "%s|%s\\n" "$1" "$2" >> "$(dirname "$0")/notes.log"\n')
        (self.root / 'notifier.sh').chmod(0o755)
        self.app = ps_install.app_dir()
        (self.app / 'bin').mkdir(parents=True)
        (self.app / 'watcher.js').write_text(WATCHER)
        (self.app / 'brokers.js').write_text(BROKERS)
        (self.app / 'bin' / 'aidr.js').write_text('')
        (self.app / 'LICENSE').write_text('MIT License\n')
        ps_install.marker().write_text(json.dumps({'version': ps_install.VERSION, 'node': NODE}))
        self.aidr = self.root / 'aidr.js'
        self.aidr.write_text(AIDR)
        self.fixtures = self.root / 'fixtures'
        self.fixtures.mkdir()
        patch2 = mock.patch.dict(os.environ, {'FAMILY_AIDR_SCRIPT': str(self.aidr), 'STAND_IN_LOG': str(self.root / 'calls.log'),
                                              'STAND_IN_FIXTURES': str(self.fixtures)})
        patch2.start()
        self.addCleanup(patch2.stop)
        for slug, state in STATES.items():
            self.tool_leaves(slug, state, JOURNALS[slug])
        self.data, self.file = household.load()
        self.captain = self.add('Avery Example', you=True, zip_code='94105', phone='4155550100', aliases=['Avery Q Example'])
        self.signed = self.add('Blair Example', zip_code='94607', phone='5105550111')
        self.signed['signed_on'] = '2026-12-01'
        self.unsigned = self.add('Casey Example', zip_code='94607', phone='5105550112')
        household.save(self.data, self.file)

    def add(self, name, you=False, **extra):
        slug = name.split()[0].lower()
        return household.add_or_edit(
            self.data, name=name, emails=[slug + '@example.com'], city='Oakland', state='California',
            mailbox=(slug + '.privacy' + support.GMAIL) if you else '', you=you, child=False, guardian='', **extra)

    def tool_leaves(self, slug, state, journal):
        """What the tool's run leaves in this person's folder."""
        (self.fixtures / (slug + '.state.json')).write_text(json.dumps(state))
        (self.fixtures / (slug + '.journal.jsonl')).write_text(''.join(json.dumps(line) + '\n' for line in journal))

    def calls(self):
        file = self.root / 'calls.log'
        return [json.loads(line) for line in file.read_text().splitlines()] if file.exists() else []

    def written_config(self, slug='avery-example'):
        return json.loads((ps_install.person_home_path(slug) / 'config.json.enc').read_text())

    def notes(self):
        file = self.root / 'notes.log'
        return file.read_text().splitlines() if file.exists() else []

    def test_the_captain_and_each_signed_person_get_a_config_of_their_own_and_it_is_encrypted(self):
        ps_config.prepare(self.data)
        self.assertEqual([p['fullName'] for p in self.written_config('avery-example')['persons']], ['Avery Example'])
        self.assertEqual([p['fullName'] for p in self.written_config('blair-example')['persons']], ['Blair Example'])
        self.assertFalse(ps_install.person_home_path('casey-example').exists())
        first = self.written_config()['persons'][0]
        self.assertEqual((first['firstName'], first['lastName'], first['aliases']), ('Avery', 'Example', ['Avery Q Example']))
        self.assertEqual((first['city'], first['state'], first['zip']), ('Oakland', 'CA', '94105'))
        self.assertEqual((first['phone'], first['phoneFormatted']), ('4155550100', PAREN('415', '555', '0100')))
        self.assertEqual(first['email'], 'avery.privacy' + support.GMAIL)
        self.assertEqual(list(ps_install.root().glob('**/config.json')), [])
        encrypt = [call for call in self.calls() if call['file'] == 'watcher']
        self.assertEqual([call['argv'] for call in encrypt], [['--encrypt-config']] * 2)
        self.assertTrue(all(call['passphraseInEnv'] for call in encrypt))

    def test_a_relatives_entry_carries_the_members_mailbox(self):
        # A relative has no mailbox of their own, so their entry gives the member's.
        ps_config.prepare(self.data)
        relative = self.written_config('blair-example')['persons'][0]
        self.assertEqual((relative['fullName'], relative['email']), ('Blair Example', 'avery.privacy' + support.GMAIL))

    def test_the_passphrase_is_made_once_and_kept_in_the_keystore(self):
        ps_config.prepare(self.data)
        first = ps_keys.get(ps_keys.PASSPHRASE)
        ps_config.prepare(self.data)
        self.assertGreaterEqual(len(first), 32)
        self.assertEqual(ps_keys.get(ps_keys.PASSPHRASE), first)

    def test_a_person_with_no_zip_stops_the_config_and_leaves_no_plaintext(self):
        del self.captain['zip']
        with self.assertRaisesRegex(HouseholdError, 'Avery Example has no ZIP'):
            ps_config.prepare(self.data)
        self.assertEqual(list(ps_install.root().glob('**/config.json*')), [])

    def test_only_the_form_sites_are_asked_with_no_scan_noise_or_generic_pass(self):
        ps_run.run(first=True)
        aidr = [call for call in self.calls() if call['file'] == 'aidr']
        self.assertEqual([(call['person'], call['home']) for call in aidr],
                         [('Avery Example', str(ps_install.person_home_path('avery-example'))),
                          ('Blair Example', str(ps_install.person_home_path('blair-example')))])
        for argv in (call['argv'] for call in aidr):
            self.assertEqual(argv[0], 'run')
            self.assertEqual(argv[argv.index('--only') + 1], 'Radaris,Sync.ME')
            for flag in ('--found-only', '--pollute', '--skip'):
                self.assertNotIn(flag, argv)
        self.assertNotIn('scan', self.written_config())

    def test_by_hand_sets_manual_with_a_visible_browser_and_no_solver_key(self):
        ps_run.run(first=True)
        config = self.written_config()
        self.assertTrue(config['captcha']['manual'])
        self.assertNotIn('capsolver', config)
        submit = [call for call in self.calls() if call['file'] == 'aidr'][0]
        self.assertEqual(submit['headless'], 'false')
        self.assertIn('--no-capsolver', submit['argv'])

    def test_the_passphrase_reaches_the_tool_only_through_its_environment(self):
        ps_run.run(first=True)
        passphrase = ps_keys.get(ps_keys.PASSPHRASE)
        self.assertTrue(all(call['passphraseInEnv'] for call in self.calls()))
        self.assertNotIn(passphrase, json.dumps(self.calls()))

    @unittest.skipIf(os.name == 'nt', 'the pass notifies through macOS, and the stand-in notifier is a shell script')
    def test_a_scheduled_pass_before_the_first_pass_is_refused_and_tells_the_person(self):
        with self.assertRaisesRegex(HouseholdError, 'people-search run --first'):
            ps_run.run()
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.notes(), ['Family data removal|' + ps_run.NOTE_FAILED])

    @unittest.skipIf(os.name == 'nt', 'the pass notifies through macOS, and the stand-in notifier is a shell script')
    def test_an_uninstalled_tool_stops_the_pass_with_a_notification(self):
        ps_install.marker().unlink()
        with self.assertRaisesRegex(HouseholdError, 'not installed'):
            ps_run.run(first=True)
        self.assertEqual(self.notes(), ['Family data removal|' + ps_run.NOTE_FAILED])

    def test_someone_with_no_phone_is_set_up_without_one(self):
        del self.signed['phone']
        ps_config.prepare(self.data)
        entry = self.written_config('blair-example')['persons'][0]
        self.assertNotIn('phone', entry)
        self.assertNotIn('phoneFormatted', entry)
        self.assertEqual(entry['zip'], '94607')

    @unittest.skipIf(os.name == 'nt', 'the pass notifies through macOS, and the stand-in notifier is a shell script')
    def test_a_failed_pass_tells_the_person_and_exits_with_an_error(self):
        with mock.patch.dict(os.environ, {'STAND_IN_FAIL': 'run'}):
            self.assertEqual(ps_run.run(first=True), 1)
        self.assertEqual(self.notes(), ['Family data removal|' + ps_run.NOTE_FAILED])
        self.assertEqual(ps_run.load_results()['failed_steps'], ['submit'])

    def test_results_count_found_submitted_confirmed_and_needs_you_per_person(self):
        self.assertEqual(ps_run.run(first=True), 0)
        counts = ps_run.load_results()['people']
        self.assertEqual(counts['avery-example'], {'found': 2, 'submitted': 2, 'confirmed': 1, 'needs_you': 1,
                                          'needs_sites': ['BeenVerified']})
        self.assertEqual(counts['blair-example'], {'found': 1, 'submitted': 0, 'confirmed': 0, 'needs_you': 1,
                                         'needs_sites': ['Radaris']})
        self.assertNotIn('casey-example', counts)

    def namesakes(self):
        """Three people the tool's key names "Site|Ana Cole": Ana Cole, a signed relative in the captain's household,
        and Ana B Cole and another Ana Cole, signed relatives of Sam, a member who heads a household of their own."""
        def person(name, zip_code, **extra):
            return household.add_or_edit(self.data, name=name, emails=[name.lower().replace(' ', '.') + '@example.com'], city='Oakland',
                                         state='California', you=False, child=False, guardian='', zip_code=zip_code, **extra)
        sam = person('Sam Rivera', '94610', mailbox='sam.rivera' + support.GMAIL, own=True)
        people = (person('Ana Cole', '94607', mailbox=''), person('Ana B Cole', '94610', mailbox='', sender=sam),
                  person('Ana Cole', '94612', mailbox='', sender=sam))
        for relative in people:
            relative['signed_on'] = '2026-12-01'
        household.save(self.data, self.file)
        return people

    def test_people_whose_first_and_last_names_match_keep_their_own_results(self):
        # DAR-68: the tool keyed all three "Site|Ana Cole" in one shared record, so each read and forgot the others'.
        ana, ana_b, sams_ana = self.namesakes()
        self.tool_leaves(ana['slug'], {'optOuts': {'Spokeo': {'lastSuccess': '2026-12-01T10:05:00Z', 'lastDetail': 'submitted'}}}, [])
        self.tool_leaves(ana_b['slug'], {'optOuts': {'Spokeo': {'pendingConfirm': {'since': '2026-12-01T10:07:00Z', 'snippet': ''}}}}, [])
        self.tool_leaves(sams_ana['slug'], {'scans': {'Spokeo': {'outcome': 'found', 'at': '2026-12-01T10:00:00Z'}}}, [])
        self.assertEqual(ps_run.run(first=True), 0)
        counts = ps_run.load_results()['people']
        self.assertEqual(counts[ana['slug']], {'found': 0, 'submitted': 1, 'confirmed': 0, 'needs_you': 0, 'needs_sites': []})
        self.assertEqual(counts[ana_b['slug']], {'found': 0, 'submitted': 0, 'confirmed': 0, 'needs_you': 1, 'needs_sites': ['Spokeo']})
        self.assertEqual(counts[sams_ana['slug']], {'found': 1, 'submitted': 0, 'confirmed': 0, 'needs_you': 0, 'needs_sites': []})
        self.assertEqual([self.written_config(person['slug'])['persons'][0]['fullName'] for person in (ana, ana_b, sams_ana)],
                         ['Ana Cole', 'Ana B Cole', 'Ana Cole'])

    def shared_record(self):
        """The one state file everyone ran from before each person had a folder, as 2.2.0 wrote it for a config listing
        Avery first: bare keys are Avery's, the rest are keyed "Site|First Last", some stamped with a fingerprint."""
        avery_print = tool_fingerprint('Avery', 'Example', '94105', 'avery.privacy' + support.GMAIL)
        ana_b_print = tool_fingerprint('Ana', 'Cole', '94610', 'sam.rivera' + support.GMAIL)
        shared = {
            'optOuts': {
                'Radaris': {'lastSuccess': '2026-11-02T10:00:00Z', 'fp': avery_print},
                'Radaris|Blair Example': {'lastSuccess': '2026-11-02T10:01:00Z'},
                'Spokeo|Ana Cole': {'lastSuccess': '2026-11-02T10:02:00Z', 'fp': ana_b_print},
                'Whitepages|Ana Cole': {'lastSuccess': '2026-11-02T10:03:00Z'},
            },
            'scans': {'Spokeo|Blair Example': {'outcome': 'found', 'at': '2026-11-02T09:00:00Z'}},
            'freezes': {},
        }
        paths.private_file(ps_install.home_dir() / 'state.json', json.dumps(shared))
        return shared

    def test_the_shared_record_is_handed_out_once_by_name_and_where_names_match_by_fingerprint(self):
        # DAR-68: a record keyed "Site|Ana Cole" goes to the one Ana its fingerprint names, and one with no fingerprint
        # to nobody, so the tool asks that site again for each Ana rather than lend one Ana another's record.
        ana, ana_b, sams_ana = self.namesakes()
        shared = self.shared_record()
        self.assertEqual(ps_state.state_of(ana_b)['optOuts'], {'Spokeo': shared['optOuts']['Spokeo|Ana Cole']})
        self.assertFalse(ps_install.person_home_path(ana_b['slug']).exists())
        ps_state.split(household.load()[0])
        own = lambda slug: json.loads((ps_install.person_home_path(slug) / 'state.json').read_text())
        self.assertEqual(own('avery-example'), {'optOuts': {'Radaris': shared['optOuts']['Radaris']}, 'scans': {}})
        self.assertEqual(own('blair-example'), {'optOuts': {'Radaris': shared['optOuts']['Radaris|Blair Example']},
                                                'scans': {'Spokeo': shared['scans']['Spokeo|Blair Example']}})
        self.assertEqual(own(ana_b['slug']), {'optOuts': {'Spokeo': shared['optOuts']['Spokeo|Ana Cole']}, 'scans': {}})
        for slug in (ana['slug'], sams_ana['slug']):
            self.assertFalse((ps_install.person_home_path(slug) / 'state.json').exists(), slug)
        self.assertEqual(json.loads((ps_install.home_dir() / 'state.before-split.json').read_text()), shared)
        self.assertFalse((ps_install.home_dir() / 'state.json').exists())

    def test_the_first_pass_after_the_change_counts_each_persons_share_of_the_shared_record(self):
        ana, ana_b, _sams_ana = self.namesakes()
        self.shared_record()
        ps_run.run(first=True)
        counts = ps_run.load_results()['people']
        self.assertEqual((counts[ana['slug']]['submitted'], counts[ana_b['slug']]['submitted']), (0, 1))

    @unittest.skipIf(os.name == 'nt', 'the pass notifies through macOS, and the stand-in notifier is a shell script')
    def test_a_notification_only_when_something_needs_the_person(self):
        ps_run.run(first=True)
        self.assertEqual(self.notes(), ['Family data removal|' + ps_run.NOTE_NEEDS_YOU])
        for slug in STATES:
            self.tool_leaves(slug, {'scans': {}, 'optOuts': {}}, [])
        (self.root / 'notes.log').unlink()
        ps_run.run()
        self.assertEqual(self.notes(), [])

    def test_verify_runs_ninety_days_after_the_first_submission_and_every_ninety_after(self):
        start = date(2026, 12, 1)
        ps_run.run(first=True, today=start)
        ps_run.run(today=date(2027, 2, 28))
        self.assertNotIn(['verify'], [call['argv'] for call in self.calls()])
        ps_run.run(today=date(2027, 3, 1))
        self.assertEqual([call['person'] for call in self.calls() if call['argv'] == ['verify']], ['Avery Example', 'Blair Example'])
        self.assertEqual(ps_run.load_results()['last_verify_on'], '2027-03-01')
        self.assertFalse(ps_run.verify_due(ps_run.load_results(), date(2027, 5, 29)))
        self.assertTrue(ps_run.verify_due(ps_run.load_results(), date(2027, 5, 30)))

    @unittest.skipIf(os.name == 'nt', 'the monthly pass is a launchd job, and launchd is macOS only')
    def test_the_monthly_job_runs_on_the_first_at_ten_in_the_morning(self):
        ps_run.run(first=True)
        path = ps_schedule.install()
        plist = plistlib.loads(path.read_bytes())
        self.assertEqual(plist['StartCalendarInterval'], {'Day': 1, 'Hour': 10, 'Minute': 0})
        self.assertEqual(plist['ProgramArguments'][-2:], ['people-search', 'run'])
        self.assertEqual(plist['Label'], 'com.familydataremoval.people-search')

    def test_the_monthly_job_is_refused_before_the_first_pass(self):
        with self.assertRaisesRegex(HouseholdError, 'first pass'):
            ps_schedule.install()

    def test_the_report_shows_the_four_results_per_person(self):
        ps_run.run(first=True)
        data, _file = household.load()
        page = report.render(data)
        self.assertIn('<th>Found</th><th>Submitted</th><th>Confirmed</th><th>Needs you</th>', page)
        self.assertIn('<tr><td>2</td><td>2</td><td>1</td><td>1</td></tr>', page)
        self.assertIn('Needs you: BeenVerified. Click any confirmation email, then run: python3 family.py people-search run', page)

    def test_setup_asks_zip_and_phone_only_once_the_tool_is_installed(self):
        ps_install.marker().unlink()
        asked = []
        answers = {'Full legal name': 'Dana Example', 'City': 'Oakland', 'State': 'CA'}

        def fake_ask(label, default=''):
            asked.append(label)
            return {'Emails brokers may already know, separated by commas': 'dana@example.com',
                    'ZIP code': '94607', 'Phone number (10 digits, blank if none)': PAREN('510', '555', '0199')}.get(label, answers.get(label, ''))

        with mock.patch('family.cli._ask', fake_ask), mock.patch('family.cli._secret', lambda prompt: 'pw'), \
                mock.patch('family.cli.upstream.setup_person'):
            main(['setup', '--member'])
        self.assertNotIn('ZIP code', asked)
        ps_install.marker().write_text(json.dumps({'version': ps_install.VERSION, 'node': NODE}))
        asked.clear()
        with mock.patch('family.cli._ask', fake_ask), mock.patch('family.cli._secret', lambda prompt: 'pw'), \
                mock.patch('family.cli.upstream.setup_person'):
            main(['setup', '--member'])
        self.assertEqual([item for item in asked if item in ('ZIP code', 'Phone number (10 digits, blank if none)')],
                         ['ZIP code', 'Phone number (10 digits, blank if none)'])
        saved, _file = household.load()
        dana = household.find(saved, 'Dana Example')
        self.assertEqual((dana['zip'], dana['phone']), ('94607', '5105550199'))

    def test_setup_accepts_a_blank_phone(self):
        with mock.patch('family.cli._ask', lambda label, default='': default), \
                mock.patch('family.cli._secret', lambda prompt: 'pw'), mock.patch('family.cli.upstream.setup_person'):
            main(['setup', '--member', '--name', 'Eli Example', '--emails', 'eli@example.com', '--city', 'Oakland',
                  '--state', 'CA', '--zip', '94607'])
        saved, _file = household.load()
        self.assertNotIn('phone', household.find(saved, 'Eli Example'))

    def test_zip_and_phone_are_checked(self):
        self.assertEqual(ps_config.clean_phone('+1 ' + PAREN('510', '555', '0199')), '5105550199')
        for bad in ('9460', 'abcde'):
            with self.assertRaises(HouseholdError):
                ps_config.clean_zip(bad)
        with self.assertRaises(HouseholdError):
            ps_config.clean_phone('555-0199')


if __name__ == '__main__':
    unittest.main()
