"""Telling what a people-search site's page is: a check a person can answer, or the site's own "no results".

Intent: the search marks a site "could not tell" whenever it cannot be sure, and asks a person to answer a
site's check by hand. These pages were read on the real sites in December 2026, searching for a made-up
person; a site's check page that went unrecognised was counted as an ordinary page.
"""

import unittest

from family_site.portal import brokers, browse

FASTPEOPLESEARCH_CHECK_TITLE = 'Quick check - FastPeopleSearch.com'
FASTPEOPLESEARCH_CHECK_TEXT = '''Fast PeopleSearch
Are you human?
We've seen an unusual number of requests from your network. Please complete the check below to continue.
Sorry for the inconvenience.
Continue
FastPeopleSearch.com is not a Consumer Reporting Agency (CRA) as defined by the Fair Credit Reporting Act (FCRA).'''
FASTPEOPLESEARCH_CHECK_URL = 'https://www.fastpeoplesearch.com/bot-check?redirect=%2Fname%2Fzebulon-quorvath_denver-co'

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
