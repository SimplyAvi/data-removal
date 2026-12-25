"""The broker search walked through the live site in a real browser, the way a person uses it, start to finish.

Intent: a person can search the people-search sites for someone in their household, see what each site
lists, answer a site's "are you a person" check by hand, keep the addresses and names found, and look
back at where and when each listing was found, with a saved picture and copy of each page as proof.
Every change to a workflow is proven by such a walk before it merges. The site, Chrome and stand-in sites
come from journey.py.
"""

import urllib.parse

from family_site.standins.brokers import PHONE_SHOWN

from .journey import Journey

LISTED = ['FastPeopleSearch', 'SearchPeopleFree', 'Spokeo', 'TruePeopleSearch', 'Whitepages (411.com)']
CHECK_NOTE = 'TruePeopleSearch asks you to confirm you are a person.'
STREET = '1208 S Walnut St, Springfield, IL 62704'
OTHER_NAME = 'Maria L Rivera'


class BrokerSearchJourney(Journey):
    def test_search_answer_a_check_keep_what_was_found_and_look_back(self):
        sam = self.sign_in('sam.rivera@example.com')
        sam.goto(self.sim.base + self.path())
        self.open_step(sam, 3)
        self.assertIn('Not searched yet', sam.inner_text('body'))

        # The search stops at TruePeopleSearch's check and says so on the page and in a notification.
        self.search(sam)
        self.wait_for(sam, CHECK_NOTE)
        # The chips count only the answers so far, one listing by name, and none of them reads zero.
        self.assertEqual(sam.locator('.found .chip').all_inner_texts(), ['Listed on 1'])
        self.brokers.answer_check()
        self.wait_for(sam, 'Finished.')
        # Each site is one tile; the one that asked for a person check says how the check ended.
        self.assertIn('Thank you, the check was answered.', sam.inner_text('.board .site:has-text("TruePeopleSearch")'))
        self.assertEqual(sam.locator('.board .site').count(), 8)
        # The notification is sent just after the page's line, so it is read once the search is over.
        self.assertIn(CHECK_NOTE, self.notes.read_text())
        sam.click('text=See what each site lists')

        # What each site showed, where and when, with a picture and a copy of each page.
        text = sam.inner_text('body')
        self.assertIn('Listed on ' + ', '.join(LISTED) + '.', text)
        self.assertIn('Not listed on FastBackgroundCheck.', text)
        # Intent (approved plan, piece 2): a person reads links and chips, never a web address.
        self.assertIn('See the listing', text)
        self.assertEqual(sam.eval_on_selector_all('a', "links => links.filter(link => /https?:/.test(link.textContent)).length"), 0)
        self.assertGreaterEqual(sam.locator('.chip').count(), 1)
        self.assertIn('Could not tell on Radaris, USPhonebook.', text)
        self.assertIn('Searched ', text)
        self.assertIn('See the search page', text)
        hrefs = sam.eval_on_selector_all('a', 'links => links.map(link => link.href)')
        self.assertIn('https://www.fastpeoplesearch.com/name/maria-rivera_springfield-il', hrefs)
        self.assertIn('https://www.whitepages.com/name/Maria-Rivera/Springfield-IL', hrefs)
        self.assertIn('See what the site showed', text)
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
        self.open_step(sam, 3)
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
        self.assertEqual(viewer.post(self.path('listings/search/')).status, 404)
        dana = self.sim.sign_in('dana.cole@aol.example')
        self.assertEqual(dana.get(search_path).status, 404)
        self.assertEqual(dana.get(urllib.parse.urlparse(urllib.parse.urljoin(results_url, copy_link)).path).status, 404)
        self.assertNotIn('77 Elm Ct, Peoria, IL 61602', self.person()['past_addresses'])
