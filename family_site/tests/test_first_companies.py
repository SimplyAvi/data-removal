"""The phone-and-mail companies page and the pace.

Intent: the request that the family-layer list of about 80 companies is shown on the site, with the pace
answer first-20 or first-50 that decides how many new letters each weekly run writes.
"""

import json
from pathlib import Path

from family import household

from .support import SiteCase


class FirstCompaniesTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com')
        self.page = '/people/%s/first/' % self.slug('Maria Rivera')

    def write_state(self, brokers, requests):
        home = self.person('Maria Rivera')['home']
        (Path(home) / 'state.json').write_text(json.dumps({'brokers': brokers, 'requests': requests}))

    def test_the_page_names_each_group_and_says_which_companies_are_not_on_the_tools_list(self):
        self.write_state({'a': {'name': 'ACXIOM LLC', 'email': 'a@example.com'}}, {})
        html = self.sam.get(self.page).content.decode()
        for words in ('Marketing list sellers', 'Lead generators', 'Caller-ID and reverse-phone sites', 'Home and car data sellers',
                      'Political data firms', 'Acxiom', 'nothing written yet', 'not on the letters tool’s list',
                      'added at the next weekly run', 'DPO' + '@hiya.com', 'privacy' + '@instabridge.com', 'first-20: 20 new letters a week'):
            self.assertIn(words, html)

    def test_a_written_letter_shows_its_state_in_the_tools_words(self):
        self.write_state({'a': {'name': 'ACXIOM LLC', 'email': 'a@example.com'}},
                         {'r1': {'ref': 'r1', 'broker': 'a', 'state': 'sent', 'sent_at': 5}})
        self.assertContains(self.sam.get(self.page), 'sent, waiting for an answer')

    def test_only_the_operator_sets_the_pace_and_it_is_saved_in_the_household_record(self):
        self.assertEqual(self.sam.post('/people/%s/first/pace/' % self.slug('Maria Rivera'), {'pace': 'first-50'}).status_code, 404)
        self.assertNotIn('pace', self.household())
        operator = self.sign_in('avery.letters@example.com')
        operator.post('/people/%s/first/pace/' % self.slug('Maria Rivera'), {'pace': 'first-50'})
        self.assertEqual(self.household()['pace'], 'first-50')
        # A household that has not shared is closed to the administrator, so they read the pace on their own page.
        self.assertEqual(operator.get(self.page).status_code, 404)
        self.assertContains(operator.get('/people/avery-example/first/'), 'first-50: 50 new letters a week')

    def test_an_unknown_pace_changes_nothing(self):
        operator = self.sign_in('avery.letters@example.com')
        operator.post('/people/%s/first/pace/' % self.slug('Maria Rivera'), {'pace': 'all-of-them'})
        self.assertNotIn('pace', household.load()[0])

    def test_a_person_the_visitor_cannot_see_has_no_page(self):
        other = self.make_member('jo@example.com', 'Jo Kim')
        self.assertEqual(other.get(self.page).status_code, 404)
