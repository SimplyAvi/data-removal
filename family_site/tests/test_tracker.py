"""The tracker's date rules.

Intent (review of the tracker): the Next date banner names only a letter whose answer date has not passed; a listing's recheck day is the
site's own search, not a company's answer, so it never makes the banner.
"""

import unittest
from datetime import date, timedelta

from family_site.portal import tracker


def item(kind, name, days):
    return {'kind': kind, 'name': name, 'due': date.today() + timedelta(days=days)}


class NextDue(unittest.TestCase):
    def test_a_passed_answer_date_and_a_listings_recheck_day_are_not_the_next_date(self):
        found = [item('letter', 'Zed Records', -15), item('listing', 'WhitePages', 2), item('letter', 'Swarm Holdings', 20), item('letter', 'Acme', 20), item('letter', 'Late One', 30)]
        self.assertEqual(tracker.next_due(found), {'day': date.today() + timedelta(days=20), 'names': ['Swarm Holdings', 'Acme']})

    def test_no_banner_when_nothing_waits_on_an_answer(self):
        self.assertIsNone(tracker.next_due([item('letter', 'Zed Records', -1), item('listing', 'WhitePages', 5)]))
