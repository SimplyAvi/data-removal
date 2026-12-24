"""The shared start of the browser journeys: the site as it runs at home, a headless Chrome, and the stand-in people-search sites.

The site runs as it does at home (waitress on 127.0.0.1), set up by the simulation's made-up households. Its Chrome
is pointed at the stand-in people-search sites (family_site/standins/brokers.py), so nothing leaves this computer.
Needs the site's packages and Google Chrome; without them a journey is skipped.

Set FAMILY_JOURNEY_VIDEO to a folder to record each page the journey opens.
"""

import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

try:
    from playwright.sync_api import Error as BrowserError, sync_playwright
except ImportError:
    sync_playwright = None

from family import household
from family_site import simulate
from family_site.standins.brokers import StandInBrokers


@unittest.skipIf(sync_playwright is None, 'The site packages are not installed here. Run: python3 family.py site install')
class Journey(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)
        self.brokers = StandInBrokers(str(self.out))
        self.addCleanup(self.brokers.close)
        self.notes = self.out / 'notifications.txt'
        notifier = self.out / 'notify.sh'
        notifier.write_text('#!/bin/sh\nprintf "%s\\n" "$2" >> "' + str(self.notes) + '"\n')
        notifier.chmod(notifier.stat().st_mode | stat.S_IXUSR)
        environment = mock.patch.dict(os.environ, {
            'FAMILY_SEARCH_STANDIN': self.brokers.hostport, 'FAMILY_SEARCH_HEADLESS': '1', 'FAMILY_SEARCH_CHECK_WAIT': '90',
            'FAMILY_SEARCH_SETTLE_MS': '300', 'FAMILY_NOTIFIER': str(notifier)})
        environment.start()
        self.addCleanup(environment.stop)
        self.playwright = sync_playwright().start()
        self.addCleanup(self.playwright.stop)
        try:
            self.chrome = self.playwright.chromium.launch(channel='chrome', headless=True)
        except BrowserError:
            self.skipTest('Google Chrome is not installed here.')
        self.addCleanup(self.chrome.close)
        self.sim = simulate.Simulation(self.out / 'simulation')
        self.addCleanup(self.sim.stop)
        self.sim.start(self.out / 'home')
        with mock.patch('builtins.print'):
            self.sim.play()
        self.assertEqual(self.sim.failures, 0, 'the made-up households were not set up: ' + '\n'.join(self.sim.lines[-20:]))
        # People added on the site have a random tail in their folder name, and a name change keeps the folder.
        self.maria_slug = self.person()['slug']

    def person(self):
        return household.find(household.load()[0], 'Maria Rivera')

    def path(self, rest=''):
        """A page of Maria's."""
        return '/people/' + self.maria_slug + '/' + rest

    def sign_in(self, address):
        """The person types their email and password in their browser. An invited person who has not chosen one yet opens their mailed link first."""
        if address not in self.sim.chosen:
            self.sim.sign_in(address)
        video = os.environ.get('FAMILY_JOURNEY_VIDEO')
        if video:
            # A recording is finished only when its context closes.
            context = self.chrome.new_context(record_video_dir=video, record_video_size={'width': 1280, 'height': 800},
                                              viewport={'width': 1280, 'height': 800})
            self.addCleanup(context.close)
            page = context.new_page()
        else:
            page = self.chrome.new_page()
        page.goto(self.sim.base + '/sign-in/')
        page.fill('input[name=login]', address)
        page.fill('input[name=password]', simulate.SITE_PASSWORD)
        page.click('button[type=submit]')
        page.wait_for_selector('text=Sign out')
        return page

    def wait_for(self, page, words, seconds=120):
        """The job page refreshes itself; the person reads it until the words appear."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if words in page.inner_text('body'):
                return
            page.wait_for_timeout(1000)
            page.reload()
        self.fail('"' + words + '" never appeared at ' + page.url + '. The page started:\n' + page.inner_text('body')[:500] + '\nand ended:\n' + page.inner_text('body')[-1000:])

    def open_step(self, page, number):
        """A person's page folds its five steps; the one that is next starts open, and a person opens another by pressing its title."""
        step = page.locator('#step-%d' % number)
        if step.get_attribute('open') is None:
            step.locator('> summary').click()

    def search(self, page):
        page.goto(self.sim.base + self.path())
        self.open_step(page, 3)
        page.click('text=Search the brokers now')
        return page

