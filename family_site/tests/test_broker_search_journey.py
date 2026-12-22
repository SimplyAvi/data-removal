"""The broker search walked through the live site in a real browser, the way a person uses it, start to finish.

Intent: a person can search the people-search sites for someone in their household, see what each site
lists, answer a site's "are you a person" check by hand, keep the addresses and names found, and look
back at where and when each listing was found, with a saved picture and copy of each page as proof.
Every change to a workflow is proven by such a walk before it merges.

The site runs as it does at home (waitress on 127.0.0.1), set up by the simulation's made-up households.
Its Chrome is pointed at the stand-in people-search sites (family_site/standins/brokers.py), so nothing
leaves this computer. Needs the site's packages and Google Chrome; without them it is skipped.
"""

import os
import stat
import tempfile
import time
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

try:
    from playwright.sync_api import Error as BrowserError, sync_playwright
except ImportError:
    sync_playwright = None

from family import household
from family_site import simulate
from family_site.standins.brokers import PHONE_SHOWN, StandInBrokers

LISTED = ['FastPeopleSearch', 'SearchPeopleFree', 'Spokeo', 'TruePeopleSearch', 'Whitepages (411.com)']
CHECK_NOTE = 'TruePeopleSearch asks you to confirm you are a person.'
STREET = '1208 S Walnut St, Springfield, IL 62704'
OTHER_NAME = 'Maria L Rivera'


@unittest.skipIf(sync_playwright is None, 'The site packages are not installed here. Run: python3 family.py site install')
class BrokerSearchJourney(unittest.TestCase):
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

    def person(self):
        return household.find(household.load()[0], 'Maria Rivera')

    def sign_in(self, address):
        """The person signs in in their browser with the code mailed to them."""
        page = self.chrome.new_page()
        page.goto(self.sim.base + '/sign-in/')
        before = len(self.sim.mail.messages)
        page.fill('input[name=email]', address)
        page.click('button[type=submit]')
        page.wait_for_selector('input[name=code]')
        page.fill('input[name=code]', self.sim.code_from(address, before))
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
        self.fail('"' + words + '" never appeared. The page said:\n' + page.inner_text('body')[-1500:])

    def search(self, page):
        page.goto(self.sim.base + '/people/maria-rivera/')
        page.click('text=Search the brokers now')
        return page

    def test_search_answer_a_check_keep_what_was_found_and_look_back(self):
        sam = self.sign_in('sam.rivera@example.com')
        sam.goto(self.sim.base + '/people/maria-rivera/')
        self.assertIn('Not searched yet', sam.inner_text('body'))

        # The search stops at TruePeopleSearch's check and says so on the page and in a notification.
        self.search(sam)
        self.wait_for(sam, CHECK_NOTE)
        self.brokers.answer_check()
        self.wait_for(sam, 'Finished.')
        self.assertIn('TruePeopleSearch: thank you, the check was answered.', sam.inner_text('body'))
        # The notification is sent just after the page's line, so it is read once the search is over.
        self.assertIn(CHECK_NOTE, self.notes.read_text())
        sam.click('text=See what each site lists')

        # What each site showed, where and when, with a picture and a copy of each page.
        text = sam.inner_text('body')
        self.assertIn('Listed on ' + ', '.join(LISTED) + '.', text)
        self.assertIn('Not listed on FastBackgroundCheck.', text)
        self.assertIn('Could not tell on Radaris, USPhonebook.', text)
        self.assertIn('Searched ', text)
        self.assertIn('https://www.fastpeoplesearch.com/name/maria-rivera_springfield-il', text)
        self.assertIn('The site showed: https://www.whitepages.com/name/Maria-Rivera/Springfield-IL', text)
        self.assertIn('The site refused the visit.', text)
        self.assertIn('1 other listing on this page did not show their city, phone number or ZIP code.', text)
        self.assertIn('Phone numbers: ' + PHONE_SHOWN, text)
        self.assertIn('Addresses: 1208 S Walnut St, Springfield, IL 62704; 77 Elm Ct, Peoria, IL 61602', text)
        # The page allows no scripts, so the test cannot wait in the page; its load event waits for every picture.
        sam.wait_for_load_state('load')
        pictures = sam.eval_on_selector_all('img.shot', 'images => images.map(image => image.naturalWidth)')
        self.assertEqual(len(pictures), 14, 'one picture for each page searched')
        self.assertTrue(all(width == 1280 for width in pictures), pictures)
        results_url = sam.url
        copy_link = sam.get_attribute('a:has-text("Saved copy of the page")', 'href')
        copy = sam.context.request.get(urllib.parse.urljoin(results_url, copy_link))
        self.assertIn('sandbox', copy.headers['content-security-policy'])
        self.assertIn('Maria Rivera', copy.text())
        self.assertNotIn('<script', copy.text())

        # Ticking what is theirs saves it on their record.
        sam.check('input[name=address][value="' + STREET + '"]')
        sam.check('input[name=name][value="' + OTHER_NAME + '"]')
        sam.click('text=Save the ticked ones')
        self.assertIn('Saved 1 other name and 1 past address for Maria.', sam.inner_text('body'))
        self.assertIn('Past addresses (1)', sam.inner_text('body'))
        self.assertEqual(self.person()['past_addresses'], [STREET])
        self.assertIn(OTHER_NAME, self.person()['aliases'])

        # A second search keeps the first, and offers only what is not saved yet.
        self.search(sam)
        self.wait_for(sam, 'Finished.')
        sam.click('text=See what each site lists')
        offered = sam.eval_on_selector_all('form input[type=checkbox]', 'boxes => boxes.map(box => box.value)')
        self.assertNotIn(STREET, offered)
        self.assertNotIn(OTHER_NAME, offered)
        self.assertIn('77 Elm Ct, Peoria, IL 61602', offered)
        sam.click('text=Every broker search')
        self.assertEqual(sam.locator('.card a strong').count(), 2, 'both searches are listed')
        sam.goto(results_url)
        self.assertIn('Listed on ' + ', '.join(LISTED) + '.', sam.inner_text('body'))

        # Maria, invited to view her own results, reads them but cannot search or save; another household cannot.
        search_path = urllib.parse.urlparse(results_url).path
        viewer = self.sim.sign_in('maria.rivera.view@example.com')
        self.assertEqual(viewer.get(search_path).status, 200)
        self.assertNotIn('Save the ticked ones', viewer.get(search_path).text)
        self.assertEqual(viewer.post(search_path + 'keep/', {'address': '77 Elm Ct, Peoria, IL 61602'}).status, 404)
        self.assertEqual(viewer.post('/people/maria-rivera/listings/search/').status, 404)
        dana = self.sim.sign_in('dana.cole@aol.example')
        self.assertEqual(dana.get(search_path).status, 404)
        self.assertEqual(dana.get(urllib.parse.urlparse(urllib.parse.urljoin(results_url, copy_link)).path).status, 404)
        self.assertNotIn('77 Elm Ct, Peoria, IL 61602', self.person()['past_addresses'])
