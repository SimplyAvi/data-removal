"""Telling what a people-search site's page is: a check a person can answer, or the site's own "no results".

Intent: the search marks a site "could not tell" whenever it cannot be sure, and asks a person to answer a
site's check by hand. These pages were read on the real sites in December 2026, searching for a made-up
person; a site's check page that went unrecognised was counted as an ordinary page, and a page that moved
on to its check page while it was read was recorded as an error, so nobody was asked to answer the check.
"""

import unittest

from playwright.sync_api import Error

from family_site.portal import brokers, browse

FASTPEOPLESEARCH_CHECK_TITLE = 'Quick check - FastPeopleSearch.com'
FASTPEOPLESEARCH_CHECK_TEXT = '''Fast PeopleSearch
Are you human?
We've seen an unusual number of requests from your network. Please complete the check below to continue.
Sorry for the inconvenience.
Continue
FastPeopleSearch.com is not a Consumer Reporting Agency (CRA) as defined by the Fair Credit Reporting Act (FCRA).'''
FASTPEOPLESEARCH_CHECK_URL = 'https://www.fastpeoplesearch.com/bot-check?redirect=%2Fname%2Fzebulon-quorvath_denver-co'

TRUEPEOPLESEARCH_SEARCH_URL = 'https://www.truepeoplesearch.com/results?name=Zebulon%20Quorvath&citystatezip=Denver%2C%20CO'
TRUEPEOPLESEARCH_CHECK_URL = ('https://www.truepeoplesearch.com/more/check?r=%2Fresults%3Fname%3DZebulon%2520Quorvath'
                              '%26citystatezip%3DDenver%252C%2520CO%26bft%3Dt16b2a21f7I6X5LWsL8sXCmMNIk7FqbeInpkjw')
TRUEPEOPLESEARCH_CHECK_TITLE = 'TruePeopleSearch | One moment'
TRUEPEOPLESEARCH_CHECK_TEXT = '''TruePeopleSearch
One quick check
Confirm you are a person to continue.
Step 2 of 2
We ask this when a browser or network sends more requests than people usually do. It takes a few seconds, and then you go on to the page you asked for.'''
MOVED_WHILE_READ = 'Page.query_selector: Execution context was destroyed, most likely because of a navigation'

USPHONEBOOK_NONE_TITLE = '0 Public Records Found for Zebulon Quorvath in Denver, CO - USPhonebook'
USPHONEBOOK_NONE_TEXT = '''Search
Search by:
Phone
Name
Address
Safeguard yourself from potential scams and identify suspicious numbers.
WOW!
Searching billions of names we did not return a valid result for
Zebulon Quorvath
Search By Another Name'''


class ReadingPages(unittest.TestCase):
    def test_a_quick_check_page_is_a_check_a_person_can_answer(self):
        self.assertEqual(browse.state_of(FASTPEOPLESEARCH_CHECK_TITLE, FASTPEOPLESEARCH_CHECK_TEXT, FASTPEOPLESEARCH_CHECK_URL), 'check')

    def test_a_no_results_page_is_not_listed(self):
        self.assertTrue(brokers.by_key('usphonebook').says_not_found(404, USPHONEBOOK_NONE_TITLE, USPHONEBOOK_NONE_TEXT))

    def test_a_page_that_moves_to_its_check_while_read_is_read_where_it_lands(self):
        page = MovingPage()
        visit = browse.Visit(TRUEPEOPLESEARCH_SEARCH_URL)
        self.assertEqual(browse.Session()._look(page, visit), 'check')
        self.assertEqual(visit.final_url, TRUEPEOPLESEARCH_CHECK_URL)


class MovingPage:
    """TruePeopleSearch's search page, which sent itself on to its check page as the search read it."""

    def __init__(self):
        self.moved = False

    @property
    def url(self):
        return TRUEPEOPLESEARCH_CHECK_URL if self.moved else TRUEPEOPLESEARCH_SEARCH_URL

    def title(self):
        return TRUEPEOPLESEARCH_CHECK_TITLE if self.moved else ''

    def query_selector(self, selector):
        if not self.moved:
            self.moved = True
            raise Error(MOVED_WHILE_READ)
        return object()

    def inner_text(self, selector):
        return TRUEPEOPLESEARCH_CHECK_TEXT

    def wait_for_load_state(self, state, timeout):
        pass

    def wait_for_timeout(self, milliseconds):
        pass
