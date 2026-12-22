"""What counts as a scam, what a stop request says, and the monthly counts, for the unwanted-contact log.

Intent: the stop-sender brief. A contact that asks for money, gift cards or codes, threatens, or claims to be a
government agency gets nothing written. Any other company gets a stop request in the person's name that asks the four
things in the brief. The counts per month by kind are what shows the household whether calls and mail drop.
"""

import json
import unittest
from datetime import date

import tests.test_family_support as support
from family import contacts, sender


class ScamTests(unittest.TestCase):
    def test_each_ticked_reason_is_kept(self):
        self.assertEqual(contacts.scam_reasons(['money', 'agency'], 'Anyone'), ['money', 'agency'])

    def test_words_in_the_note_give_the_same_reasons_away(self):
        cases = {
            'Said I must buy gift cards today': ['money'],
            'Wanted the six digit verification code': ['code'],
            'Threatened a warrant for my arrest': ['threat'],
            'Said this is the IRS about back taxes': ['agency'],
            'Social Security number suspended': ['code', 'agency'],
        }
        for note, expected in cases.items():
            self.assertEqual(sorted(contacts.scam_reasons([], 'Caller', note)), sorted(expected), note)

    def test_a_government_name_in_the_company_field_counts(self):
        self.assertEqual(contacts.scam_reasons([], 'U.S. Treasury Department'), ['agency'])

    def test_an_ordinary_sales_call_has_no_reason(self):
        self.assertEqual(contacts.scam_reasons([], 'Brightline Home Services', 'Offered a window quote and a free estimate'), [])

    def test_the_report_sites_are_the_ftc_and_donotcall(self):
        self.assertEqual([url for _name, url, _why in contacts.REPORT_SITES], ['https://reportfraud.ftc.gov', 'https://www.donotcall.gov/report.html'])


class RequestTests(unittest.TestCase):
    PERSON = {'name': 'Maria Rivera', 'city': 'Sampleville', 'state': 'California', 'zip': '90210', 'phone': '3105550123',
              'emails': ['maria.known@example.com'], 'aliases': ['Maria K Rivera']}

    def test_the_request_asks_the_four_things_in_the_persons_name(self):
        body = contacts.request_body(self.PERSON, 'Brightline Home Services', 'call', '2026-12-20', '555 010 0199')
        for words in ('To Brightline Home Services:', 'On 2026-12-20 I received a call from 555 010 0199', '1. Stop calling me', 'company-specific do-not-call',
                      'within 10 business days', '2. Stop texting me', '3. Stop mailing me', '4. Stop selling, renting or sharing',
                      'Name: Maria Rivera', 'City, state and ZIP: Sampleville, California 90210', 'Phone number on file with you, if any: 3105550123', 'Thank you,\nMaria Rivera'):
            self.assertIn(words, body)

    def test_the_request_carries_no_other_email_or_name_of_the_person(self):
        # The captain chose to send a company only name, phone and place, so another email or alias must not go out.
        body = contacts.request_body(self.PERSON, 'Brightline Home Services', 'call', '2026-12-20')
        self.assertNotIn('maria.known@example.com', body)
        self.assertNotIn('Maria K Rivera', body)

    def test_the_permission_sentence_is_added_when_given(self):
        sentence = sender.sentence('Sam Rivera', 'sam@example.com')
        body = contacts.request_body(self.PERSON, 'Brightline', 'text', '2026-12-20', permission_sentence=sentence)
        self.assertIn('Sam Rivera is sending this request for me, with my signed permission, from sam@example.com.', body)

    def test_a_company_name_cannot_carry_a_line_break_into_the_subject(self):
        self.assertEqual(contacts.subject('Evil\r\nBcc: x@example.net'), 'Stop calling, texting and mailing me: Evil Bcc: x@example.net')

    def test_the_follow_up_is_thirty_days_on(self):
        self.assertEqual(contacts.follow_up_on(date(2026, 12, 22)), date(2027, 1, 21))


class MonthTests(unittest.TestCase):
    def test_counts_by_month_and_kind_with_the_change_from_the_month_before(self):
        rows = [(date(2026, 10, 5), 'call'), (date(2026, 10, 20), 'call'), (date(2026, 11, 10), 'text'), (date(2026, 12, 2), 'letter')]
        table = contacts.months(rows)
        self.assertEqual([(row['label'], [cell['count'] for cell in row['cells']], row['total']) for row in table],
                         [('December 2026', [0, 0, 1], 1), ('November 2026', [0, 1, 0], 1), ('October 2026', [2, 0, 0], 2)])
        self.assertEqual([cell['change'] for cell in table[0]['cells']], ['', 'down 1', 'up 1'])

    def test_a_quiet_month_between_two_busy_ones_reads_as_zero(self):
        table = contacts.months([(date(2026, 1, 3), 'call'), (date(2026, 3, 9), 'call')])
        self.assertEqual([(row['label'], row['total']) for row in table], [('March 2026', 1), ('February 2026', 0), ('January 2026', 1)])

    def test_the_year_rolls_over(self):
        table = contacts.months([(date(2025, 12, 30), 'text'), (date(2026, 1, 2), 'text')])
        self.assertEqual([row['label'] for row in table], ['January 2026', 'December 2025'])

    def test_no_contacts_gives_no_rows(self):
        self.assertEqual(contacts.months([]), [])


class BrokerMatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        shipped = support.ROOT / 'src' / 'fuck_data_brokers' / 'data' / 'brokers.json'
        listed = json.loads(shipped.read_text(encoding='utf-8'))['brokers']
        # The second Wiland listing comes first, so only the same_as skip keeps the match on the first one.
        cls.brokers = {key: listed[key] for key in ('tx-20240127', 'ca-1222', 'ca-1175')}

    def test_the_same_name_without_its_legal_ending_or_punctuation_matches_the_listing(self):
        for name in ('Wiland, Inc.', 'wiland inc', 'WILAND', 'The Wiland Company'):
            self.assertEqual(contacts.broker_key(name, self.brokers), 'ca-1222', name)

    def test_one_word_of_a_longer_name_does_not_match(self):
        self.assertIsNone(contacts.broker_key('Data', self.brokers))
        self.assertIsNone(contacts.broker_key('Wiland Windows', self.brokers))

    def test_a_second_listing_of_the_same_company_points_at_the_first(self):
        self.assertEqual(self.brokers['tx-20240127']['same_as'], 'ca-1222')
        self.assertEqual(contacts.broker_key('Wiland, Inc.', self.brokers), 'ca-1222')
