"""After a household's Stop and delete, the Chrome profile every broker search shares holds nothing of its searches,
walked in a real browser against the live site.

Intent: this change's goal. The broker search opens one Chrome profile, broker-search/browser in the household folder,
for every person's search in every household, and its history, cache and cookies keep the addresses it visited, which
carry the searched person's name. Stop and delete left that profile, so a deleted person's searches stayed in it. Now
a stop clears the profile, a search for another household that has Chrome open at that moment clears it as its Chrome
closes, and the next search for someone who stays starts a fresh profile and still finds their listings. Made-up
people only; the people-search sites are the stand-ins (family_site/standins/brokers.py).
"""

from family import household, paths

from . import test_broker_search_journey as broker_search
from .journey import Journey

# How the search addresses write each name (portal/brokers.py), lowercased: dana-cole_austin-tx, Dana-Cole/Texas,
# results?name=Dana%20Cole, p/Dana/Cole.
DANA = (b'dana-cole', b'dana%20cole', b'dana/cole')
MARIA = (b'maria-rivera', b'maria%20rivera', b'maria/rivera')


def profile():
    return paths.data_root() / 'broker-search' / 'browser'


def naming(words):
    """The files of the search's Chrome profile whose bytes hold any of the words, matched without case."""
    folder = profile()
    found = []
    for file in sorted(folder.rglob('*')) if folder.is_dir() else []:
        if file.is_file() and not file.is_symlink() and any(word in file.read_bytes().lower() for word in words):
            found.append(str(file.relative_to(folder)))
    return found


class StopClearsTheSearchProfile(Journey):
    def search_for(self, page, name):
        slug = household.find(household.load()[0], name)['slug']
        page.goto(self.sim.base + '/people/' + slug + '/')
        self.open_step(page, 3)
        page.click('text=Search the brokers now')

    def stop(self, page):
        page.click('nav.side >> text=Stop and delete')
        page.check('input[name=confirm]')
        page.click('button:has-text("Stop and delete everything")')
        page.wait_for_selector('text=Every request is stopped and your household\'s records are deleted.')

    def sees_maria_listed(self, sam):
        sam.click('text=See what each site lists')
        self.assertIn('Listed on ' + ', '.join(broker_search.LISTED) + '.', sam.inner_text('body'))

    def test_a_stop_clears_the_profile_and_the_next_search_still_works(self):
        dana = self.sign_in('dana.cole@aol.example')
        self.brokers.answer_check()
        self.search_for(dana, 'Dana Cole')
        self.wait_for(dana, 'Finished.')
        self.assertTrue(naming(DANA), 'her search did not leave her name in the profile, so this test could not see it go')

        self.stop(dana)
        self.assertFalse(profile().exists())

        sam = self.sign_in('sam.rivera@example.com')
        self.search(sam)
        self.wait_for(sam, 'Finished.')
        self.sees_maria_listed(sam)
        self.assertTrue(naming(MARIA))
        self.assertEqual(naming(DANA), [])

    def test_a_stop_during_another_households_search_clears_the_profile_when_that_search_ends(self):
        dana = self.sign_in('dana.cole@aol.example')
        self.brokers.answer_check()
        self.search_for(dana, 'Dana Cole')
        self.wait_for(dana, 'Finished.')
        self.assertTrue(naming(DANA))

        # Sam's search holds Chrome open while it waits for him to answer TruePeopleSearch's check.
        self.brokers.ask_again()
        sam = self.sign_in('sam.rivera@example.com')
        self.search(sam)
        self.wait_for(sam, broker_search.CHECK_NOTE)
        self.stop(dana)

        self.brokers.answer_check()
        self.wait_for(sam, 'Finished.')
        self.sees_maria_listed(sam)
        self.assertEqual(naming(DANA), [])
        self.assertFalse(profile().exists())
