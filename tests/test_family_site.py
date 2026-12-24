"""The family site's launcher: install guard, the launchd job and the loopback-only rule.

Intent: the captain's brief. The site runs under a launchd job that the person starts, stops and reads
with family.py site, serves on 127.0.0.1 only, and publishes nothing. These tests need no Django.
"""

import os
import plistlib
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

import tests.test_family_support as support  # installs the family package finder; keep it above the family imports
from family import site
from family.cli import main
from family.errors import HouseholdError


class SiteCommandTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        calls = self.root / 'launchctl.log'
        stand_in = self.root / 'launchctl'
        stand_in.write_text(textwrap.dedent('''\
            #!/bin/sh
            echo "$@" >> "%s"
            [ "$1" = print ] && ! grep -q "^bootstrap" "%s" && exit 1
            exit 0
            ''' % (calls, calls)))
        stand_in.chmod(0o755)
        self.calls = calls
        patch = mock.patch.dict(os.environ, {
            'FAMILY_DATA_HOME': str(self.root / 'home'), 'FAMILY_LAUNCH_AGENTS': str(self.root / 'agents'),
            'FAMILY_LAUNCHCTL': str(stand_in), 'FAMILY_SITE_PORT': '8799'})
        patch.start()
        self.addCleanup(patch.stop)
        (self.root / 'home' / 'site-venv' / 'bin').mkdir(parents=True)
        (self.root / 'home' / 'site-venv' / 'bin' / 'python').write_text('')
        site.requirements_stamp().write_text(site.requirements_digest() + '\n')

    def test_the_job_runs_waitress_through_the_site_virtualenv_and_keeps_itself_alive(self):
        job = site.job()
        self.assertEqual(job['ProgramArguments'], [str(self.root / 'home' / 'site-venv' / 'bin' / 'python'), '-m', 'family_site.serve'])
        self.assertEqual(job['WorkingDirectory'], str(support.ROOT))
        self.assertTrue(job['KeepAlive'] and job['RunAtLoad'])
        self.assertEqual(job['EnvironmentVariables']['FAMILY_SITE_PORT'], '8799')

    @unittest.skipIf(os.name == 'nt', 'the family site is a launchd job, and launchd is macOS only')
    def test_start_writes_the_plist_and_loads_it_and_stop_unloads_and_removes_it(self):
        self.assertEqual(main(['site', 'start']), 0)
        plist = self.root / 'agents' / (site.LABEL + '.plist')
        self.assertEqual(plistlib.loads(plist.read_bytes())['Label'], site.LABEL)
        self.assertIn('bootstrap', self.calls.read_text())
        self.assertEqual(main(['site', 'stop']), 0)
        self.assertFalse(plist.exists())
        self.assertIn('bootout', self.calls.read_text().splitlines()[-1])

    @unittest.skipIf(os.name == 'nt', 'the family site is a launchd job, and launchd is macOS only')
    def test_status_says_not_running_until_started_and_names_the_local_address(self):
        self.assertEqual(site.status_lines()[1], 'Site job: not running. Run: python3 family.py site start')
        main(['site', 'start'])
        lines = site.status_lines()
        self.assertEqual(lines[1], 'Site job: loaded')
        self.assertIn('http://127.0.0.1:8799/', lines[2])
        self.assertIn('Nothing is published to the internet.', lines[3])

    def test_start_without_install_says_to_install(self):
        (self.root / 'home' / 'site-venv' / 'bin' / 'python').unlink()
        with self.assertRaises(HouseholdError):
            site.job()

    @unittest.skipIf(os.name == 'nt', 'the stand-in older Python is a shell script')
    def test_install_refuses_a_python_older_than_the_site_needs(self):
        old = self.root / 'old-python'
        old.write_text('#!/bin/sh\necho 3 9\n')
        old.chmod(0o755)
        with self.assertRaises(HouseholdError) as caught:
            site.install(str(old))
        self.assertIn('3.10', str(caught.exception))

    def test_a_port_outside_the_allowed_range_is_refused(self):
        with mock.patch.dict(os.environ, {'FAMILY_SITE_PORT': '80'}):
            with self.assertRaises(HouseholdError):
                site.port()

    def test_the_requirements_are_pinned_and_name_only_the_five_packages(self):
        lines = [line for line in site.REQUIREMENTS.read_text().splitlines() if line and not line.startswith('#')]
        self.assertEqual(sorted(line.split('==')[0] for line in lines), ['Django', 'argon2-cffi', 'django-allauth', 'playwright', 'waitress'])
        self.assertTrue(all('==' in line for line in lines))

    def test_the_server_refuses_any_address_but_loopback(self):
        result = subprocess.run([sys.executable, '-m', 'family_site.serve'], cwd=str(support.ROOT), capture_output=True,
                                text=True, env=dict(os.environ, FAMILY_SITE_HOST='0.0.0.0'))
        self.assertEqual(result.returncode, 2)
        self.assertIn('127.0.0.1 only', result.stderr)


if __name__ == '__main__':
    unittest.main()
