"""The five status chips and the company card facts, as plain-language unit checks.

Intent (the approved plan for the friendlier family site, piece 1): every state the letters tool records for a request and every
state the listing check records for a listing lands on one of five chips, one set of words for the whole site; each row gets
one dated plain sentence; a company card shows what the company's own record and the California data broker registry say and
never invents a fact for a company the registry does not list. This file owns the state-to-chip map.
"""

import unittest
from datetime import date, datetime, time

from family_site.portal import chips, companies

# The plan card's map, typed from it.
LETTER_MAP = {
    'draft': 'Not sent yet', 'form_followup': 'Not sent yet', 'sent': 'Requested',
    'acknowledged': 'In progress', 'answered': 'In progress', 'answer_waiting': 'In progress', 'suppressed': 'In progress',
    'done': 'Deleted', 'no_record': 'Deleted',
    'form': 'Needs you', 'id_wall': 'Needs you', 'bounced': 'Needs you', 'refused': 'Needs you', 'form_blocked': 'Needs you',
}
LISTING_MAP = {'found': 'Not sent yet', 'sent': 'Requested', 'still_listed': 'In progress', 'gone': 'Deleted', 'needs_person': 'Needs you'}


def stamp(year, month, day):
    return int(datetime.combine(date(year, month, day), time(12)).timestamp())


class ChipMapTests(unittest.TestCase):
    def test_each_letters_tool_state_reads_as_the_plan_cards_chip(self):
        self.assertEqual({state: chips.WORDS[chips.letter_chip(state)] for state in LETTER_MAP}, LETTER_MAP)

    def test_each_listing_state_reads_as_the_plan_cards_chip(self):
        self.assertEqual({state: chips.WORDS[chips.listing_chip(state)] for state in LISTING_MAP}, LISTING_MAP)

    def test_the_site_has_exactly_five_chips_in_reading_order(self):
        self.assertEqual([words for _, words, _ in chips.CHIPS], ['Not sent yet', 'Requested', 'In progress', 'Deleted', 'Needs you'])

    def test_a_form_sheet_written_but_not_submitted_needs_you_and_a_state_the_tool_adds_later_reads_as_in_progress(self):
        self.assertEqual(chips.WORDS[chips.letter_chip('draft', 'form')], 'Needs you')
        self.assertEqual(chips.WORDS[chips.letter_chip('a_state_from_a_later_tool')], 'In progress')


class PathAndDueTests(unittest.TestCase):
    """The look the captain picked (Tracker): each row has a path of Requested, In progress and Deleted and the date the company answers by."""

    def test_each_chip_lights_the_dots_of_the_path_the_tracker_drawing_shows(self):
        self.assertEqual({words: chips.chip(key)['steps'] for key, words, _ in chips.CHIPS},
                         {'Not sent yet': 0, 'Requested': 1, 'In progress': 2, 'Deleted': 3, 'Needs you': 1})

    def test_a_requested_letter_shows_the_day_the_company_must_answer_by(self):
        request = {'state': 'sent', 'due_at': stamp(2027, 1, 21)}
        self.assertEqual(chips.letter_due(request, chips.REQUESTED), {'when': 'Jan 21', 'label': 'answer due'})

    def test_a_deleted_letter_shows_the_day_the_company_wrote_back(self):
        request = {'state': 'done', 'log': ['2026-12-12  Reply: deleted.']}
        self.assertEqual(chips.letter_due(request, chips.DELETED), {'when': 'Dec 12', 'label': 'deleted'})

    def test_a_row_that_needs_a_person_says_it_is_their_turn(self):
        self.assertEqual(chips.letter_due({'state': 'form'}, chips.NEEDS)['when'], 'Your turn')


class SentenceTests(unittest.TestCase):
    def test_a_sent_letter_says_when_it_went_and_how_long_they_have(self):
        request = {'state': 'sent', 'sent_at': stamp(2026, 12, 1), 'due_at': stamp(2027, 1, 15)}
        self.assertEqual(chips.letter_sentence(request, 'Sam'), 'Asked on December 1. No reply yet. They have until January 15 to answer.')

    def test_a_deletion_reply_is_dated_from_the_requests_own_log_and_names_the_person(self):
        request = {'state': 'done', 'log': ['2026-11-18  Sent.', '2026-12-03  Reply: deleted.']}
        self.assertEqual(chips.letter_sentence(request, 'Sam'), "They wrote on December 3 that Sam's details are deleted.")

    def test_no_sentence_holds_a_web_address_or_a_terminal_command(self):
        for state in LETTER_MAP:
            sentence = chips.letter_sentence({'state': state, 'sent_at': stamp(2026, 12, 1), 'due_at': stamp(2027, 1, 15),
                                              'log': ['2026-12-03  Reply.']}, 'Sam')
            self.assertNotRegex(sentence, r'https?://|run "|sent REF')


class CompanyCardTests(unittest.TestCase):
    def test_a_company_in_the_registry_shows_where_it_is_based_and_what_the_state_lists(self):
        # Registry row 1001 (Swarm Holdings, Inc.) as published in the CPPA data broker registry CSV.
        card = companies.card('Swarm Holdings, Inc.', 'ca-1001', 'https://www.theswarm.com')
        self.assertEqual(card['based'], 'San Francisco, California')
        self.assertEqual(card['registry'], {'collects': ['account logins'], 'shared': ['makers of generative AI'], 'asked': 18, 'whole': 18,
                                            'part': 0, 'denied': 0, 'median_days': 15})
        self.assertEqual((card['website'], card['host'], card['privacy']), ('https://www.theswarm.com', 'theswarm.com', 'https://www.theswarm.com/privacy'))

    def test_a_company_the_registry_does_not_list_shows_only_what_the_tool_recorded(self):
        card = companies.card('Example Data Co', 'app-example', 'example.com', 'https://example.com/privacy')
        self.assertEqual((card['website'], card['privacy'], card['based'], card['others'], card['registry']),
                         ('https://example.com', 'https://example.com/privacy', '', [], None))

    def test_a_known_company_says_in_one_line_what_it_does_and_an_unknown_one_says_nothing_it_cannot_know(self):
        self.assertEqual(companies.card('Radaris')['does'], 'A people-search website with profiles built from public records.')
        self.assertEqual(companies.card('Nobody Ever Heard Of Ltd')['does'], '')

    def test_a_registry_cell_that_lists_several_addresses_links_the_first_one(self):
        # Registry rows 1009 (privacy) and 1020 (website) list several addresses in one cell.
        self.assertEqual(companies.web_address('https://privacy.deepsync.com; https://deepsync.com/privacy-policy/'), 'https://privacy.deepsync.com')
        self.assertEqual(companies.web_address('infopay.com; infotracer.com'), 'https://infopay.com')

    def test_a_platform_or_phone_company_is_not_called_a_data_broker(self):
        # roster.APP_PLATFORMS says platforms "are not data brokers"; the letters tool marks each company's kind in its source.
        self.assertEqual(companies.card('Verizon', 'tel-verizon', source='phone company, read on its own pages')['does'], 'A phone company.')
        self.assertEqual(companies.card('Airbnb', 'app-airbnb', source='platform, read on its own pages')['does'],
                         'A company whose service you may have an account with. It is not a data broker.')
        self.assertIn('data broker', companies.card('Example Data Co', 'more-example', source='reported, with evidence')['does'])
        self.assertEqual(companies.card('Added By Hand', 'x-added', source='added by you')['does'], '')

    def test_a_link_that_is_not_http_is_never_offered(self):
        card = companies.card('Example Data Co', '', 'javascript:alert(1)', 'data:text/html,x')
        self.assertEqual((card['website'], card['privacy']), ('', ''))

    def test_a_company_without_a_registry_key_is_found_by_its_name_and_the_name_it_trades_under_is_listed(self):
        # Registry row 1004: Bachmanity, Inc. does business as Aviato, in Carmel, Indiana.
        card = companies.card('Bachmanity')
        self.assertEqual((card['based'], card['others']), ('Carmel, Indiana', ['Aviato']))


if __name__ == '__main__':
    unittest.main()
