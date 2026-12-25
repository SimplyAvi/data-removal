"""What the weekly run card says the run covers and did.

Intent (the approved plan, piece 2: the weekly run as one counted sentence; and the review finding that its numbers must be true):
the card counts the letters and reminders stamped inside the last run's window and the people they went for, names the pace the
run passes to the letters tool, and counts only the people the run covers (household.eligible), not everyone the administrator sees.
"""

import datetime
import json
import tempfile
import unittest
from pathlib import Path

from family_site.portal import weekly

LAST = datetime.datetime(2026, 12, 21, 9, 5, tzinfo=datetime.timezone.utc)
INSIDE = LAST.timestamp() - 600
OUTSIDE = LAST.timestamp() - 3 * 86400


def person(folder, slug, requests, mail=None, **fields):
    home = Path(folder) / slug
    home.mkdir()
    (home / 'state.json').write_text(json.dumps({'requests': requests, 'mail': mail or []}), encoding='utf-8')
    return dict({'slug': slug, 'name': slug.title() + ' Rivera', 'home': str(home)}, **fields)


class Covered(unittest.TestCase):
    def test_counts_this_runs_letters_and_reminders_for_the_people_the_run_covers_at_the_pace_set(self):
        with tempfile.TemporaryDirectory() as folder:
            operator = person(folder, 'sam', {'a': {'sent_at': INSIDE}, 'b': {'sent_at': INSIDE}, 'c': {'sent_at': OUTSIDE, 'reminded': INSIDE}}, role='captain')
            signed = person(folder, 'maria', {'d': {'sent_at': OUTSIDE}, 'e': {'sent_at': OUTSIDE}}, signed_on='2026-11-18')
            held = person(folder, 'ana', {'h': {'ref': 'h', 'state': 'form', 'sent_at': OUTSIDE, 'reminded': INSIDE},
                                          'q': {'ref': 'q', 'state': 'sent', 'sent_at': OUTSIDE, 'reminded': INSIDE}},
                          signed_on='2026-11-18', mail=[{'ref': 'q', 'label': 'reminder'}])
            unsigned = person(folder, 'tom', {'f': {'sent_at': INSIDE}})
            withdrawn = person(folder, 'leo', {'g': {'sent_at': INSIDE}}, signed_on='2026-11-18', withdrawn='2026-12-01')
            data = {'people': [operator, signed, unsigned, withdrawn, held], 'pace': 'first-50'}
            found = weekly.covered(data, LAST)
        self.assertEqual(found['people'], 3, 'the operator and the signed relatives; not the unsigned or the withdrawn')
        self.assertEqual(found['pace'], 50)
        self.assertEqual(found['sent'], {'letters': 2, 'reminders': 1, 'people': 1})

    def test_a_run_that_never_ran_has_nothing_counted(self):
        with tempfile.TemporaryDirectory() as folder:
            found = weekly.covered({'people': [person(folder, 'sam', {}, role='captain')]}, None)
        self.assertEqual((found['sent'], found['pace']), (None, 20))
