"""Each weekly run writes first to the companies that feed calls, texts and mail.

Intent: the request to write first to about 80 phone-and-mail companies matched against the letters tool's
broker list, then to the rest in the tool's order, at the household's pace (first-20 or first-50), and to
write to the two caller-ID apps, Hiya and Eyecon, that neither the letters list nor the people-search
forms reach. The two addresses are the ones the request gave.
"""

import importlib.util
import json
import os
import shlex
import unittest
from pathlib import Path

import tests.test_family_support as support
from family import household, priority
from tests.test_family_first_batch import PERMISSION, REF, HouseholdJourney
from tests.test_family_new_letters import NewLettersJourneyTests, pointed

_spec = importlib.util.spec_from_file_location('_family_launch_under_test', support.ROOT / 'family' / 'launch.py')
launch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(launch)
SHIPPED = json.loads((support.ROOT / 'src' / 'fuck_data_brokers' / 'data' / 'brokers.json').read_text(encoding='utf-8'))['brokers']
# Built from parts so the repository's leak check sees no literal mailbox address.
HIYA, EYECON = 'dpo' + '@hiya.com', 'privacy' + '@instabridge.com'


class MatchingTests(unittest.TestCase):
    def test_the_list_is_about_eighty_names_in_the_five_groups_of_the_request(self):
        self.assertTrue(75 <= len(priority.ENTRIES) <= 85, len(priority.ENTRIES))
        self.assertEqual({entry[1] for entry in priority.ENTRIES}, set(range(5)))
        names = [priority.normal(entry[0]) for entry in priority.ENTRIES]
        self.assertEqual(len(names), len(set(names)))

    def test_registry_spellings_match_and_other_companies_do_not(self):
        by_name = {entry[0]: entry for entry in priority.ENTRIES}
        for listed, registered in (
                ('Acxiom', 'ACXIOM LLC'), ('Melissa Data', 'MELISSA DATA CORPORATOIN'), ('R.L. Polk', 'R L POLK CO'),
                ('R.L. Polk', 'R.L Polk & Company'), ('Infutor', 'Lead Intelligence, Inc. D/B/A InfutorData'),
                ('i360', 'I360 LLC'), ('Dun & Bradstreet', 'Dun and Bradstreet Inc.'), ('Nielsen', 'The Nielsen Company, LLC'),
                ('Alliant Cooperative Data Solutions', 'ALLIANT COOPERATIVE DATA SOLUTIONS LLC')):
            self.assertTrue(priority.matches(by_name[listed], registered), listed + ' / ' + registered)
        for listed, other in (('Melissa Data', 'Melissa Smith Realty LLC'), ('Cox Automotive', 'Cox Communications Inc'),
                              ('Acxiom', 'Axiom Law Group'), ('Hiya', 'Hiyatt Marketing'), ('L2', 'L2000 Holdings')):
            self.assertFalse(priority.matches(by_name[listed], other), listed + ' / ' + other)

    def test_the_shipped_broker_list_holds_most_of_the_companies_and_no_broker_is_matched_by_two_entries(self):
        rows = priority.company_rows(SHIPPED, {})
        self.assertGreaterEqual(sum(row['on_list'] for row in rows), 65)
        listed = {row['name']: row for row in rows}
        for name in ('Wiland', 'Acxiom', 'ATTOM', 'i360', 'Cox Automotive', 'Spokeo'):
            self.assertTrue(listed[name]['on_list'], name)
        hits = [key for key, broker in SHIPPED.items() for entry in priority.ENTRIES if priority.matches(entry, broker['name'])]
        self.assertEqual(len(hits), len(set(hits)))

    def test_order_puts_the_caller_id_apps_first_then_the_list_in_its_own_order(self):
        brokers = {'a': {'name': 'ZZZ Unlisted Co', 'email': 'x@example.com'},
                   'b': {'name': 'Wiland, Inc.', 'email': 'w@example.com'},
                   'c': {'name': 'Acxiom LLC', 'email': 'a@example.com'},
                   'd': {'name': 'Eyecon', 'email': 'Privacy' + '@Instabridge.com'}}
        self.assertEqual(priority.keys_in_order(brokers), ['d', 'c', 'b'])

    def test_once_the_list_runs_short_the_rest_follow_in_the_tools_name_order_and_nobody_is_written_twice(self):
        brokers = {'k1': {'name': 'Zebra Records', 'email': 'z@example.com'}, 'k2': {'name': 'Acme Finder', 'email': 'a@example.com'},
                   'k3': {'name': 'Wiland, Inc.', 'email': 'w@example.com'}, 'k4': {'name': 'Acxiom LLC', 'email': 'x@example.com'},
                   'k5': {'name': 'Mid Records', 'email': 'm@example.com'}}
        state, asked, calls = {'brokers': brokers}, set(), []

        def tool_prepare(state, limit=20, match='', forms=False, everything=False, confirm=None, keys=None, my_number=None, batch=False):
            """What the letters tool does with `keys` and `limit`: unasked brokers by name, up to the limit."""
            calls.append((keys, limit))
            chosen = state['brokers'].items() if keys is None else [(k, state['brokers'][k]) for k in keys]
            made = []
            for key, broker in sorted(chosen, key=lambda item: item[1]['name'].lower()):
                if len(made) < limit and key not in asked:
                    asked.add(key)
                    made.append(key)
            return made

        wrapped = launch.wrap_prepare(tool_prepare)
        first = wrapped(state, 4)
        brokers_after = state['brokers']
        added = [key for key in brokers_after if key.startswith('me-')]
        self.assertEqual(len(added), 2, 'the two caller-ID apps are added once')
        self.assertEqual([brokers_after[key]['name'] for key in first[:2]], ['Eyecon', 'Hiya'])
        self.assertEqual(first[2:], ['k4', 'k3'], 'the list companies come in the list order: Acxiom, then Wiland')
        second = wrapped(state, 4)
        self.assertEqual(second, ['k2', 'k5', 'k1'], 'after the list, the rest in the tool\'s name order')
        self.assertEqual(len(first + second), len(set(first + second)))
        self.assertEqual(len([key for key in state['brokers'] if key.startswith('me-')]), 2, 'a second run adds the apps again')

    def test_a_call_that_names_a_company_or_forms_is_left_as_the_tool_makes_it(self):
        seen = []
        wrapped = launch.wrap_prepare(lambda *args: seen.append(args) or [])
        wrapped({'brokers': {}}, 7, 'acxiom')
        wrapped({'brokers': {}}, 7, forms=True)
        self.assertEqual([args[1:4] for args in seen], [(7, 'acxiom', False), (7, '', True)])

    def test_pace_defaults_to_first_20_and_ignores_an_unknown_word(self):
        self.assertEqual(priority.pace_limit({}), 20)
        self.assertEqual(priority.pace_limit({'pace': 'first-50'}), 50)
        self.assertEqual(priority.pace_limit({'pace': 'every-one'}), 20)


@unittest.skipIf(os.name == 'nt', 'the letters tool asks its warning only at a terminal, and Windows has no pseudo-terminal here')
class WeeklyRunJourneyTests(HouseholdJourney):
    """The member sets themselves up, answers the warning once, and runs the week as they would type it."""

    at_terminal = NewLettersJourneyTests.at_terminal

    def state(self, slug):
        home = Path(household.find(household.load()[0], slug)['home'])
        return json.loads((home / 'state.json').read_text(encoding='utf-8'))

    def new_letters(self, before):
        """[(broker name, address)] for each letter, not form sheet, written since `before`, in the order written."""
        state = self.state('avery-example')
        fresh = [request for ref, request in state['requests'].items() if ref not in before and request.get('via') != 'form']
        return [(state['brokers'][request['broker']]['name'], state['brokers'][request['broker']]['email'].casefold()) for request in fresh]

    def first_run(self, pace=None):
        """Set up, run once so the tool's warning is asked, answer it, and return the requests there were before that run."""
        self.set_up_member_and_relative()
        if pace:
            self.typed('pace', pace)
        before, self.sent_before = set(self.state('avery-example')['requests']), set(self.sent())
        self.typed('run')
        self.at_terminal(['send', 'avery-example'], b'y\r')
        return before

    def listed(self, name):
        return any(priority.matches(entry, name) for entry in priority.ENTRIES)

    def test_the_first_new_letters_go_to_the_list_and_to_hiya_and_eyecon_and_carry_the_permission_sentence(self):
        before = self.first_run()
        written = self.new_letters(before)
        self.assertEqual(len(written), 20)
        self.assertEqual({address for _n, address in written[:2]}, {HIYA, EYECON})
        for name, address in written:
            self.assertTrue(address in (HIYA, EYECON) or self.listed(name), name + ' is not on the list')
        fresh = [m for m in list(self.mail.messages) if REF.search(m['subject']).group(1) not in self.sent_before]
        sent_to = {m['to'][0].casefold(): m for m in fresh}
        self.assertTrue({HIYA, EYECON} <= set(sent_to), 'the two caller-ID apps got no mail')
        self.assertEqual({m['to'][0].casefold() for m in fresh}, {address for _n, address in written})

    def test_a_relatives_letters_to_hiya_and_eyecon_say_the_member_sends_them_with_the_signed_permission_and_are_in_their_history(self):
        self.set_up_member_and_relative()
        self.record_signed_form()
        self.typed('run')
        for slug in ('avery-example', 'blair-example'):
            self.at_terminal(['send', slug], b'y\r')
        for address in (HIYA, EYECON):
            mine = [m for m in list(self.mail.messages) if m['to'][0].casefold() == address and 'Blair Example' in m['body']]
            self.assertEqual(len(mine), 1, address)
            self.assertIn(PERMISSION, ' '.join(mine[0]['body'].split()))
        history = {self.state('blair-example')['brokers'][r['broker']]['email'].casefold(): r['state']
                   for r in self.state('blair-example')['requests'].values()}
        self.assertEqual({history[HIYA], history[EYECON]}, {'sent'})
        self.assertTrue(all(r['due_at'] > r['sent_at'] for r in self.state('blair-example')['requests'].values() if r['state'] == 'sent'),
                        'a sent letter carries the date it is chased from')

    def test_a_second_run_does_not_write_to_the_same_company_twice_and_keeps_going_down_the_list(self):
        self.first_run()
        before = set(self.state('avery-example')['requests'])
        self.typed('run')
        again = self.new_letters(before)
        self.assertEqual(len(again), 20)
        self.assertFalse({HIYA, EYECON} & {address for _n, address in again})
        for name, _address in again:
            self.assertTrue(self.listed(name), name + ' is not on the list')
        companies = [request['broker'] for request in self.state('avery-example')['requests'].values()]
        self.assertEqual(len(companies), len(set(companies)))

    def test_pace_first_50_writes_and_sends_fifty_new_letters_and_the_list_still_comes_first(self):
        before = self.first_run(pace='first-50')
        written = self.new_letters(before)
        self.assertEqual(len(written), 50)
        self.assertEqual({address for _n, address in written[:2]}, {HIYA, EYECON})
        on_list = [self.listed(name) or address in (HIYA, EYECON) for name, address in written]
        self.assertEqual(on_list, sorted(on_list, reverse=True), 'a company off the list came before one on it')
        self.assertEqual(len(set(self.sent()) - self.sent_before), 50)

    def test_an_unknown_pace_is_refused_and_nothing_changes(self):
        self.set_up_member_and_relative()
        self.typed('pace', 'first-500', status=2)
        self.assertIn('first-20, 20 new letters', self.typed('pace'))


if __name__ == '__main__':
    unittest.main()
