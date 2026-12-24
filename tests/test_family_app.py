"""The double-click Family Removal app and `family.py site open`.

Intent: the captain's brief, missing-functions part 4: a double-click app installs the site software, starts the
site and opens its setup page, with `python3 family.py site install` kept as the fallback. Scratch home folder,
a stand-in launchctl, a stand-in browser opener and a stand-in site that answers its health check.
"""

import http.server
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import tests.test_family_support as support  # installs the family package finder; keep it above the family imports
from family import site
from family.errors import HouseholdError

APP = support.ROOT / 'Family Removal.app'
LAUNCHER = APP / 'Contents' / 'MacOS' / 'FamilyRemoval'


class Health(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.path == '/health/' else 404)
        self.end_headers()
        self.wfile.write(b'ok')

    def log_message(self, *args):
        pass


@unittest.skipIf(os.name == 'nt', 'Family Removal.app is a macOS app, and its launcher and stand-ins are shell scripts')
class AppTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.home = self.root / 'home'
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Health)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = str(self.server.server_address[1])
        self.calls = self.root / 'launchctl.log'
        launchctl = self.root / 'launchctl'
        launchctl.write_text('#!/bin/sh\necho "$@" >> "%s"\n[ "$1" = print ] && ! grep -q "^bootstrap" "%s" && exit 1\nexit 0\n' % (self.calls, self.calls))
        launchctl.chmod(0o755)
        self.opened = self.root / 'opened.log'
        opener = self.root / 'open'
        opener.write_text('#!/bin/sh\necho "$1" >> "%s"\n' % self.opened)
        opener.chmod(0o755)
        self.env = {'FAMILY_DATA_HOME': str(self.home), 'FAMILY_LAUNCH_AGENTS': str(self.root / 'agents'), 'FAMILY_LAUNCHCTL': str(launchctl),
                    'FAMILY_OPEN': str(opener), 'FAMILY_SITE_PORT': self.port, 'FAMILY_APP_QUIET': '1', 'FAMILY_APP_PYTHON': sys.executable}
        patch = mock.patch.dict(os.environ, self.env)
        patch.start()
        self.addCleanup(patch.stop)

    def installed_site(self):
        """The site software as `site install` leaves it, so a run does not need the network."""
        python = self.home / 'site-venv' / 'bin' / 'python'
        python.parent.mkdir(parents=True)
        python.symlink_to(sys.executable)
        site.requirements_stamp().write_text(site.requirements_digest() + '\n')

    def double_click(self, app=LAUNCHER):
        return subprocess.run([str(app)], env=dict(os.environ, **self.env), capture_output=True, text=True, timeout=120)

    def test_the_app_is_a_runnable_bundle_for_macos(self):
        self.assertTrue(LAUNCHER.stat().st_mode & stat.S_IXUSR)
        import plistlib
        info = plistlib.loads((APP / 'Contents' / 'Info.plist').read_bytes())
        self.assertEqual((info['CFBundleExecutable'], info['CFBundlePackageType'], info['CFBundleName']), ('FamilyRemoval', 'APPL', 'Family Removal'))

    def test_a_double_click_starts_the_site_and_opens_its_page(self):
        self.installed_site()
        done = self.double_click()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((self.root / 'agents' / (site.LABEL + '.plist')).is_file())
        self.assertIn('bootstrap', self.calls.read_text())
        self.assertEqual(self.opened.read_text().split(), ['http://127.0.0.1:' + self.port + '/'])

    def test_the_page_opened_before_anyone_is_set_up_is_the_one_time_setup_link(self):
        self.installed_site()
        token = self.home / 'site' / 'setup-token'
        token.parent.mkdir(parents=True)
        token.write_text('made-up-token\n')
        self.assertEqual(self.double_click().returncode, 0)
        self.assertEqual(self.opened.read_text().split(), ['http://127.0.0.1:' + self.port + '/start/made-up-token/'])

    def test_without_the_site_software_the_app_installs_it_first_with_a_python_the_site_can_use(self):
        order = []
        with mock.patch.object(site, 'install', side_effect=lambda python: order.append(('install', python))), \
                mock.patch.object(site, 'start', side_effect=lambda: order.append(('start',))):
            link = site.open_setup(say=lambda text: order.append(('say', text.split('.')[0])))
        self.assertEqual([step[0] for step in order], ['say', 'install', 'say', 'start', 'say'])
        self.assertEqual(subprocess.run([order[1][1], '-c', 'import sys; sys.exit(sys.version_info < (3, 10))']).returncode, 0)
        self.assertEqual(link, site.url())

    def test_a_site_installed_before_the_requirements_changed_is_installed_again_before_it_starts(self):
        self.installed_site()
        site.requirements_stamp().write_text('digest-of-an-older-requirements-file\n')
        order = []
        with mock.patch.object(site, 'install', side_effect=lambda python: order.append('install')), \
                mock.patch.object(site, 'start', side_effect=lambda: order.append('start')):
            site.open_setup(say=lambda text: None)
        self.assertEqual(order, ['install', 'start'])

    def test_a_site_whose_requirements_have_not_changed_is_not_installed_again(self):
        self.installed_site()
        order = []
        with mock.patch.object(site, 'install', side_effect=lambda python: order.append('install')), \
                mock.patch.object(site, 'start', side_effect=lambda: order.append('start')):
            site.open_setup(say=lambda text: None)
        self.assertEqual(order, ['start'])

    def test_site_start_installs_what_changed_first_so_every_start_path_has_the_new_package(self):
        self.installed_site()
        site.requirements_stamp().write_text('digest-of-an-older-requirements-file\n')
        order = []
        with mock.patch.object(site, 'install', side_effect=lambda python: order.append('install')), \
                mock.patch.object(site.schedule, 'install', side_effect=lambda job: order.append('launchd')):
            site.start()
        self.assertEqual(order, ['install', 'launchd'])

    def test_a_site_restarted_by_launchd_installs_what_changed_before_it_serves(self):
        self.installed_site()
        site.requirements_stamp().write_text('digest-of-an-older-requirements-file\n')
        calls, said = [], []
        with mock.patch.object(site.sys, 'prefix', str(site.venv_dir())), \
                mock.patch.object(site, '_run', side_effect=lambda command, problem: calls.append(command)):
            site.refresh_running_venv(said.append)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1:4], ['-m', 'pip', 'install'])
        self.assertTrue(site.current())

    def test_a_failed_update_is_said_and_the_site_still_starts(self):
        self.installed_site()
        site.requirements_stamp().write_text('digest-of-an-older-requirements-file\n')
        said = []
        with mock.patch.object(site.sys, 'prefix', str(site.venv_dir())), \
                mock.patch.object(site, '_run', side_effect=site.HouseholdError('Could not install the site requirements: offline')):
            site.refresh_running_venv(said.append)
        self.assertIn('could not be updated', said[-1])
        self.assertFalse(site.current())

    def test_a_site_run_from_another_python_is_left_alone(self):
        self.installed_site()
        site.requirements_stamp().write_text('digest-of-an-older-requirements-file\n')
        with mock.patch.object(site, '_run', side_effect=AssertionError('installed into the wrong python')):
            site.refresh_running_venv(lambda text: None)

    def test_a_failed_start_says_so_in_the_log_and_the_app_fails(self):
        self.installed_site()
        self.env['FAMILY_SITE_PORT'] = '1'  # a port site.port() refuses
        done = self.double_click()
        self.assertEqual(done.returncode, 1)
        self.assertIn('FAMILY_SITE_PORT', (self.home / 'logs' / 'app.log').read_text())
        self.assertFalse(self.opened.exists())

    def test_an_app_moved_out_of_the_folder_with_family_py_says_where_it_belongs(self):
        moved = self.root / 'Elsewhere' / 'Family Removal.app'
        shutil.copytree(APP, moved)
        self.assertEqual(self.double_click(moved / 'Contents' / 'MacOS' / 'FamilyRemoval').returncode, 1)
        self.assertIn('has to stay in the folder with family.py', (self.home / 'logs' / 'app.log').read_text())


class FindPythonTests(unittest.TestCase):
    def test_a_python_older_than_the_site_needs_is_never_chosen(self):
        old = Path(tempfile.mkdtemp()) / 'python3'
        self.addCleanup(shutil.rmtree, str(old.parent))
        old.write_text('#!/bin/sh\necho 3 9\n')
        old.chmod(0o755)
        with mock.patch.object(sys, 'version_info', (3, 9, 0)), mock.patch.dict(os.environ, {'PATH': str(old.parent)}), \
                mock.patch('family.site.shutil.which', side_effect=lambda name, path=None: str(old) if name == 'python3' else None):
            with self.assertRaises(HouseholdError) as caught:
                site.find_python()
        self.assertIn('python.org', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
