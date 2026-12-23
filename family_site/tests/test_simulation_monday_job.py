"""The demo simulation's site never reads, unloads or rewrites this Mac's own Monday run.

Intent: a defect. `python -m family_site.simulate` started its site with this Mac's own LaunchAgents folder and
launchctl, so the demo's household list showed this Mac's com.familydataremoval.weekly job as its own, Turn off
unloaded and deleted that job, and Turn on replaced it with one for the made-up household.

A person runs the command from a plain shell with --hold, signs in to the demo as its operator in Chrome, and
presses Turn on and then Turn off the weekly run. This Mac is stood in: HOME is a scratch folder whose Monday run
was turned on with `family.py schedule install`, and the launchctl first on PATH records what it is given and
answers that the job is loaded. A demo that reached for either changes nothing outside the scratch folder, so the
test is safe to run on code without the fix.
"""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

try:
    from playwright.sync_api import Error as BrowserError, sync_playwright
except ImportError:
    sync_playwright = None

from family.schedule import LABEL
from family_site.simulate import MAILBOX

ROOT = Path(__file__).resolve().parents[2]
# The simulation sets up every made-up household, sending their first letters, before it holds the site.
SET_UP_SECONDS = 600


@unittest.skipIf(sync_playwright is None, 'The site packages are not installed here. Run: python3 family.py site install')
@unittest.skipUnless(shutil.which('openssl'), 'openssl is needed to make the stand-in mail server certificate')
@unittest.skipIf(os.name == 'nt', 'The Monday run is a launchd job, and the stand-in launchctl is a shell script.')
class DemoLeavesTheMacsMondayRunTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        mac_bin = self.root / 'mac-bin'
        mac_bin.mkdir()
        self.launchd = self.root / 'launchctl.log'
        launchctl = mac_bin / 'launchctl'
        launchctl.write_text('#!/bin/sh\necho "$@" >> "%s"\nexit 0\n' % self.launchd)
        launchctl.chmod(0o755)
        # A plain shell, as a person runs the command from: none of the FAMILY_ overrides this test process carries,
        # its scratch household folder among them.
        self.shell = {name: value for name, value in os.environ.items() if not name.startswith(('FAMILY_', 'DJANGO_'))}
        self.shell.update(HOME=str(self.root / 'mac-home'), PATH=str(mac_bin) + os.pathsep + os.environ.get('PATH', ''))
        subprocess.run([sys.executable, str(ROOT / 'family.py'), 'schedule', 'install'], cwd=str(ROOT), env=self.shell,
                       check=True, capture_output=True, text=True)
        self.macs_job = self.root / 'mac-home' / 'Library' / 'LaunchAgents' / (LABEL + '.plist')
        self.macs_job_saved = self.macs_job.read_bytes()
        self.launchd_calls = self.launchd.read_text()

        self.playwright = sync_playwright().start()
        self.addCleanup(self.playwright.stop)
        try:
            self.chrome = self.playwright.chromium.launch(channel='chrome', headless=True)
        except BrowserError:
            self.skipTest('Google Chrome is not installed here.')
        self.addCleanup(self.chrome.close)

    def simulate(self):
        """python -m family_site.simulate --out <folder> --hold, run as a person runs it; returns the site's address."""
        self.out = self.root / 'demo'
        log = open(str(self.root / 'simulate.log'), 'w')
        self.addCleanup(log.close)
        # Its own session, so the stop below reaches the site and mail server it starts even if it hangs.
        sim = subprocess.Popen([sys.executable, '-m', 'family_site.simulate', '--out', str(self.out), '--hold'], cwd=str(ROOT),
                               env=self.shell, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        self.addCleanup(self.stop, sim)
        held = self.out / 'base-url.txt'
        deadline = time.monotonic() + SET_UP_SECONDS
        while not (held.is_file() and held.read_text()):
            if sim.poll() is not None or time.monotonic() > deadline:
                self.fail('The simulation did not hold its site:\n' + (self.root / 'simulate.log').read_text()[-3000:])
            time.sleep(0.5)
        self.assertIn('Result: all checks passed', (self.out / 'transcript.txt').read_text())
        return held.read_text()

    def stop(self, sim):
        """Ctrl-C, which the simulation answers by stopping its site and mail server."""
        if sim.poll() is None:
            sim.send_signal(signal.SIGINT)
            try:
                sim.wait(timeout=30)
            except subprocess.TimeoutExpired:
                os.killpg(sim.pid, signal.SIGKILL)
                sim.wait()

    def mail_to(self, address, more_than=-1):
        """The messages the demo's mail server took for one address, once there are more than more_than. The held
        simulation rewrites mail.jsonl in place once a second, so a read that lands mid-rewrite is read again."""
        deadline = time.monotonic() + 30
        while True:
            try:
                messages = [json.loads(line) for line in (self.out / 'mail.jsonl').read_text().splitlines() if line]
            except ValueError:
                messages = []
            sent = [message for message in messages if address in message['to']]
            if messages and len(sent) > more_than:
                return sent
            self.assertLess(time.monotonic(), deadline, 'no new mail for ' + address)
            time.sleep(0.2)

    def sign_in(self, base, address):
        """The operator signs in in Chrome with the code the demo mailed to its stand-in mail server."""
        page = self.chrome.new_page()
        page.goto(base + '/sign-in/')
        before = len(self.mail_to(address))
        page.fill('input[name=email]', address)
        page.click('button[type=submit]')
        page.wait_for_selector('input[name=code]')
        page.fill('input[name=code]', re.search(r'\b(\d{6})\b', self.mail_to(address, before)[-1]['body']).group(1))
        page.click('button[type=submit]')
        page.wait_for_selector('text=Sign out')
        return page

    def demos_jobs(self):
        return list(self.out.rglob(LABEL + '.plist'))

    def test_the_demo_turns_its_own_monday_run_on_and_off_and_leaves_the_macs_alone(self):
        operator = self.sign_in(self.simulate(), MAILBOX)

        self.assertIn('The weekly run is off.', operator.locator('#weekly-run').inner_text(),
                      "the demo's household list shows this Mac's own Monday run")
        operator.click('#weekly-run button:has-text("Turn on the weekly run")')
        operator.wait_for_selector('text=The weekly run is on.')
        self.assertEqual(len(self.demos_jobs()), 1, "the demo's Monday run is not saved in the demo's own folder")

        operator.click('#weekly-run button:has-text("Turn off the weekly run")')
        operator.wait_for_selector('text=The weekly run is off. Nothing runs by itself each week until you turn it on again.')
        self.assertEqual(self.demos_jobs(), [])

        self.assertEqual(self.macs_job.read_bytes(), self.macs_job_saved, "this Mac's Monday run was rewritten or deleted")
        self.assertEqual(self.launchd.read_text(), self.launchd_calls, "the demo called this Mac's launchctl")


if __name__ == '__main__':
    unittest.main()
