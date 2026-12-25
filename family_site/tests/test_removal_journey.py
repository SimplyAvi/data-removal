"""From found to gone, walked through the live site in a real browser the way a member uses it, start to finish.

Intent (the approved plan, part found-to-gone): after the broker search, each found listing on Maria's page shows
its route; a member records the form sheet's form as submitted; thirty days later the site searches that site again,
a listing that is no longer shown is gone with a saved snapshot in the search history, and one still shown has its
removal sent again, at most twice, and then needs a person; the page counts found, removal sent, gone and still
listed. The thirty days pass in the site's database, because a walk cannot wait. The stand-in sites change between
the searches the way real ones do: FastBackgroundCheck lists her at first and stops after her form is recorded.
"""

import contextlib
import json
import os
import re
import sqlite3
import urllib.parse
from datetime import date, datetime, time, timedelta
from pathlib import Path
from unittest import mock

from .journey import Journey

LETTERS_TO = 'privacy@whitepages.example'
FBC, WHITEPAGES = '#removal-fastbackgroundcheck', '#removal-whitepages'


class RemovalJourney(Journey):
    def write_whitepages_letter(self):
        """The letters tool's record of a letter to Whitepages sent 40 days ago, which Maria's first letters would have written."""
        file = Path(self.person()['home']) / 'state.json'
        state = json.loads(file.read_text())
        sent = int(datetime.combine(date.today() - timedelta(days=40), time(12)).timestamp())
        state.setdefault('brokers', {})['wp'] = {'name': 'Whitepages, Inc', 'email': LETTERS_TO}
        state.setdefault('requests', {})['req-wp'] = {'ref': 'req-wp', 'broker': 'wp', 'state': 'sent', 'sent_at': sent, 'body': 'Please delete'}
        file.write_text(json.dumps(state))

    def letters_sent(self):
        return len([message for message in self.sim.mail.messages if LETTERS_TO in message['to']])

    def thirty_days_pass(self, *sites):
        """The site's own clock, moved: the removal's recheck date is now past."""
        with contextlib.closing(sqlite3.connect(str(self.sim.home / 'site' / 'db.sqlite3'))) as db, db:
            for site in sites:
                db.execute('update portal_removal set recheck_on = ? where site_key = ? and person_slug = ?',
                           ((date.today() - timedelta(days=1)).isoformat(), site, self.maria_slug))

    def counts(self, page):
        self.open_step(page, 4)
        found = re.search(r'(\d+) of (\d+) gone\. \d+ listings? found, (\d+) removals? sent, (\d+) still listed',
                          page.locator('#removals').inner_text())
        gone, listed, sent, still = (int(number) for number in found.groups())
        return {'Found': listed, 'Removal sent': sent, 'Gone': gone, 'Still listed': still}

    def search_again_due(self, page, listings):
        page.goto(self.sim.base + self.path())
        self.open_step(page, 4)
        page.click('button:has-text("Search again the ' + listings + ' due now")')
        self.wait_for(page, 'Finished.')
        page.goto(self.sim.base + self.path())
        self.open_step(page, 4)

    def test_found_to_gone_and_still_listed_to_needs_a_person(self):
        self.write_whitepages_letter()
        self.brokers.list_fastbackgroundcheck()
        sam = self.sign_in('sam.rivera@example.com')
        self.search(sam)
        self.wait_for(sam, 'TruePeopleSearch asks you to confirm you are a person.')
        self.brokers.answer_check()
        self.wait_for(sam, 'Finished.')
        sam.goto(self.sim.base + self.path())

        # Every listing shows one chip and one dated sentence, never its route; a letter sent 40 days ago was still shown, so it went again at once.
        card = sam.locator('#removals')
        self.assertEqual(self.counts(sam), {'Found': 6, 'Removal sent': 1, 'Gone': 0, 'Still listed': 1})
        self.assertIn('In progress', sam.locator(WHITEPAGES).inner_text())
        self.assertIn('This is try 2 of 3.', sam.locator(WHITEPAGES).inner_text())
        self.assertNotIn('Route:', card.inner_text())
        self.assertEqual(self.letters_sent(), 1)
        self.assertIn('Not sent yet', sam.locator('#removal-spokeo').inner_text())
        self.assertIn('Not sent yet', sam.locator(FBC).inner_text())
        self.assertEqual(card.locator('li[id^=removal-]').count(), 6)

        # Step 4 names each company on a card that opens on hover with its website and its opt-out page.
        sam.locator(WHITEPAGES + ' .co-name').hover()
        co_card = sam.locator(WHITEPAGES + ' .co-card')
        self.assertTrue(co_card.is_visible())
        self.assertEqual(co_card.locator('a').evaluate_all('(links) => links.map(a => a.href)'),
                         ['https://www.whitepages.com/', 'https://www.whitepages.com/suppression-requests'])
        sam.mouse.move(0, 0)

        # The form sheet names the site's own opt-out link, and a member records the form as submitted.
        sam.click(FBC + ' summary')
        self.assertEqual(sam.get_attribute(FBC + ' details a', 'href'), 'https://www.fastbackgroundcheck.com/optout')
        sam.click(FBC + ' button:has-text("I submitted it")')
        self.assertIn('Recorded the FastBackgroundCheck form as submitted for Maria.', sam.inner_text('body'))
        self.assertEqual(self.counts(sam), {'Found': 6, 'Removal sent': 2, 'Gone': 0, 'Still listed': 1})
        self.assertEqual(sam.locator(FBC + ' form button').count(), 0)

        # Thirty days on, the site stopped listing her; only the two sites whose time is up are searched again.
        self.brokers.hide('www.fastbackgroundcheck.com')
        visits = len(self.brokers.visits)
        self.thirty_days_pass('fastbackgroundcheck', 'whitepages')
        self.search_again_due(sam, '2 listings')
        searched = {visit.split('/')[0] for visit in self.brokers.visits[visits:]}
        self.assertEqual(searched, {'www.fastbackgroundcheck.com', 'www.411.com', 'www.whitepages.com'})
        today = date.today().strftime('%B ') + str(date.today().day)
        self.assertIn('Gone on ' + today + '.', sam.locator(FBC).inner_text())
        self.assertIn('In progress', sam.locator(WHITEPAGES).inner_text())
        self.assertIn('This is try 3 of 3.', sam.locator(WHITEPAGES).inner_text())
        self.assertEqual(self.letters_sent(), 2)
        self.assertEqual(self.counts(sam), {'Found': 6, 'Removal sent': 2, 'Gone': 1, 'Still listed': 1})

        # The gone listing's proof is the search that found nothing, kept in the history with its saved page.
        sam.click(FBC + ' a:has-text("See the proof")')
        self.assertIn('This search checked a removal: it visited only fastbackgroundcheck, whitepages.', sam.inner_text('body'))
        sam.goto(sam.url.rsplit('/', 2)[0] + '/')
        self.assertIn('Recheck · Finished', sam.inner_text('body'))
        sam.go_back()
        sam.go_back()
        picture = sam.get_attribute(FBC + ' a:has-text("Picture of the page")', 'href')
        self.assertEqual(sam.context.request.get(urllib.parse.urljoin(sam.url, picture)).status, 200)

        # Still shown a third time: no third letter, and the listing now needs a person.
        self.thirty_days_pass('whitepages')
        self.search_again_due(sam, '1 listing')
        self.assertIn('Needs you', sam.locator(WHITEPAGES).inner_text())
        self.assertEqual(self.letters_sent(), 2)
        self.assertEqual(self.counts(sam), {'Found': 6, 'Removal sent': 2, 'Gone': 1, 'Still listed': 1})
        self.assertIn('1 of the still listed needs a person.', sam.locator('#removals').inner_text())

        # A viewer reads the counts and has no button; another household cannot reach the page.
        viewer = self.sim.sign_in('maria.rivera.view@example.com')
        self.assertIn('Gone on ' + today + '.', viewer.get(self.path()).text)
        self.assertNotIn('I submitted it</button>', viewer.get(self.path()).text)
        self.assertEqual(viewer.post(self.path('removals/recheck/')).status, 404)
        dana = self.sim.sign_in('dana.cole@aol.example')
        self.assertEqual(dana.post(self.path('removals/submitted/'), {'removal': '1'}).status, 404)


class UnattendedRecheckJourney(RemovalJourney):
    """The site's own clock, left on and looking every two seconds: nobody presses Search again."""

    def setUp(self):
        clock = mock.patch.dict(os.environ, {'SIM_RECHECK_EVERY': '2'})
        clock.start()
        self.addCleanup(clock.stop)
        super().setUp()

    test_found_to_gone_and_still_listed_to_needs_a_person = None

    def test_a_due_listing_is_searched_again_and_marked_gone_with_nobody_pressing_a_button(self):
        self.brokers.list_fastbackgroundcheck()
        sam = self.sign_in('sam.rivera@example.com')
        self.search(sam)
        self.wait_for(sam, 'TruePeopleSearch asks you to confirm you are a person.')
        self.brokers.answer_check()
        self.wait_for(sam, 'Finished.')
        sam.goto(self.sim.base + self.path())
        self.open_step(sam, 4)
        sam.click(FBC + ' summary')
        sam.click(FBC + ' button:has-text("I submitted it")')
        self.assertNotIn('Gone on', sam.locator(FBC).inner_text())
        self.brokers.hide('www.fastbackgroundcheck.com')
        self.thirty_days_pass('fastbackgroundcheck')
        for _ in range(60):
            sam.wait_for_timeout(2000)
            sam.goto(self.sim.base + self.path())
            self.open_step(sam, 4)
            if 'Gone on' in sam.locator(FBC).inner_text():
                break
        self.assertIn('Gone on ' + date.today().strftime('%B ') + str(date.today().day) + '.', sam.locator(FBC).inner_text())
        sam.goto(self.sim.base + self.path('listings/'))
        self.assertIn('Recheck · Finished', sam.inner_text('body'))
