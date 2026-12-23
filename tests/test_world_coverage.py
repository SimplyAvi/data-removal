"""Check positive evidence, geographic boundaries and one-time delivery outside the Chinese-language lists."""

import contextlib
import io
import os
import unittest
from pathlib import Path
from unittest import mock

from fuck_data_brokers import (addresses, batch, cli, coverage, errors, laws, mcp_server,
                               person, prompts, records, regions, roster, storage, tracker)
from .support import FdbCase


def profile(place, country='', region=''):
    return {'place': place, 'country': country, 'region': region, 'city': '', 'name': 'Test Example', 'email': 'test@example.com'}


class WorldEvidenceTests(unittest.TestCase):
    def test_every_setup_choice_has_evidence_and_no_global_fallback(self):
        cached = {'custom': {'name': 'Unknown', 'only': list(laws.PLACES), 'email': 'fake@example.com'}}
        for place in laws.PLACES:
            with self.subTest(place=place):
                state = dict(brokers=cached.copy(), profile=profile(place, 'Nigeria' if place == 'other' else ''), requests={})
                review = batch.plan(state)
                items = review['letters'] + review['forms']
                eligible = {row['key'] for row in items}
                self.assertTrue(items)
                self.assertEqual(len(eligible), len(items))
                self.assertTrue(all(row['evidence'].startswith('https://') for row in items))
                self.assertFalse(any(k.startswith(('app-', 'tel-', 'custom')) for k in eligible))
                self.assertFalse(state['requests'])
                self.assertFalse(state.get('business'))
                if place not in regions.PLACES:
                    self.assertEqual(eligible, set(coverage.reviewed(review['market'])))
                    self.assertFalse(any(row.get('number_required') for row in items))
                    self.assertFalse(any(k.startswith('step-') for k in eligible))
                    self.assertFalse(review['controls'])

    def test_registry_ids_are_state_specific_even_for_secondary_registrations(self):
        raw, usable, excluded = coverage.catalog()
        for code, prefix in coverage.REGISTRIES.items():
            by_state = coverage.reviewed(code)
            original = {n for n in raw if n.startswith(prefix + '-') and n not in excluded}
            expected = {raw[n].get('same_as', n) for n in original} & set(usable)
            self.assertEqual({k for k in by_state if not k.startswith('more-')}, expected)
            for key in expected:
                number = by_state[key]['proof']
                self.assertIn(number, original)
                self.assertEqual(raw[number].get('same_as', number), key)
            self.assertFalse(expected & set(coverage.reviewed('US-VA')))
        self.assertGreater(len(coverage.reviewed('US-OR')), 300)
        self.assertGreater(len(coverage.reviewed('US-TX')), 400)
        self.assertGreater(len(coverage.reviewed('US-CA')), 600)
        self.assertFalse(coverage.reviewed('US-CA')['ca-1151']['email'])
        self.assertIn('optout.speedeondata.com', coverage.reviewed('US-CA')['ca-1151']['rights_url'])

    def test_every_market_has_positive_links_and_an_actionable_route(self):
        raw, usable, blocked = coverage.catalog()
        markets = coverage.markets()
        self.assertFalse(set(regions.PLACES.values()) & {k.lower() for k in markets['countries']})
        for key, proof in markets['providers'].items():
            self.assertEqual(usable[key]['name'], proof['name'])
            for source in proof['sources']:
                self.assertTrue(source['url'].startswith('https://'))
                self.assertTrue(source['markets'])
                for code in source['markets']:
                    self.assertIn(key, coverage.reviewed(code))
                    self.assertTrue(code in markets['countries'] or code == 'CA-QC' or
                                    (code.startswith('US-') and code[3:] in coverage.STATES))
        for code in list(markets['countries']) + ['US-' + k for k in coverage.STATES] + ['CA-QC', 'EEA']:
            rows = coverage.reviewed(code)
            self.assertTrue(rows, code)
            self.assertFalse(set(rows) & blocked)
            for key, row in rows.items():
                self.assertIn(key, usable)
                self.assertFalse(row.get('same_as'))
                self.assertTrue(row['email'] or addresses.form_url(row).startswith('https://'))
                self.assertTrue(row['evidence'].startswith('https://'))

    def test_state_and_country_boundaries(self):
        def names(where):
            return {row['name'] for row in coverage.reviewed(where).values()}
        for code, name in [('US-OH', 'Ohio Resident Database'), ('US-CO', 'Colorado Resident Directory'),
                           ('US-FL', 'FloridaParcels.com'), ('US-MA', 'BayParcels.com')]:
            for other in ['US', 'US-TX', 'US-CO', 'US-OH', 'US-FL', 'US-MA', 'CA', 'GB']:
                self.assertEqual(name in names(other), other == code)
        self.assertIn('RecentlyBooked.com', names('US-TX'))
        self.assertNotIn('RecentlyBooked.com', names('US-RI'))
        self.assertIn('AZ Direct Österreich GmbH', names('AT'))
        self.assertNotIn('AZ Direct Österreich GmbH', names('DE') | names('EEA') | names('ES'))
        self.assertIn('Acxiom Deutschland GmbH', names('DE'))
        self.assertNotIn('Acxiom Deutschland GmbH', names('AT') | names('FR') | names('EEA'))
        self.assertTrue(all(names('EEA') <= names(country) for country in coverage.EEA))
        self.assertIn('TodosBiz', names('BZ'))
        self.assertNotIn('TodosBiz', names('BR'))
        self.assertIn('AroundDeal', names('PH'))
        self.assertNotIn('AroundDeal', names('GB'))

    def test_ambiguous_or_conflicting_profiles_are_never_guessed(self):
        for p in [profile('other'), profile('other', 'Atlantis'), profile('california', 'United Kingdom'),
                  profile('texas', 'USA', 'Oregon'), profile('us_other', 'USA', 'CA'), profile('quebec', 'Canada', 'Ontario'),
                  profile('eu', 'Brazil'), profile('spain', 'France'), profile('other', '香港'), profile('bogus')]:
            with self.subTest(p=p), self.assertRaises(errors.Oops):
                batch.plan(dict(profile=p, brokers={}, requests={}))
        self.assertEqual(coverage.market(profile('eu', 'Österreich')), 'AT')
        self.assertEqual(coverage.market(profile('us_other', 'USA', 'MO')), 'US-MO')
        self.assertEqual(coverage.market(profile('us_other', 'USA', 'MA')), 'US-MA')
        self.assertEqual(coverage.market(profile('uk', 'England')), 'GB')
        self.assertEqual(coverage.market(profile('eu')), 'EEA')
        self.assertFalse(coverage.reviewed('US-invalid'))
        self.assertNotIn('more-batchdata-entree', coverage.reviewed('US-DC'))


class WorldBatchTests(FdbCase):
    def setUp(self):
        super().setUp()
        for target in ['socket.socket', 'webbrowser.open_new_tab']:
            blocked = mock.patch(target, side_effect=AssertionError(target))
            blocked.start()
            self.addCleanup(blocked.stop)

    def run_cli(self, *answers, preview=False, code=0):
        with mock.patch.object(prompts, 'read_prompt', side_effect=answers) as ask, contextlib.redirect_stdout(io.StringIO()) as out:
            args = ['optout-all'] + (['--preview'] if preview else [])
            self.assertEqual(cli.main(args), code, out.getvalue()[-200:])
            self.assertEqual(ask.call_count, len(answers))
        return out.getvalue()

    def test_fresh_state_preview_and_decline_are_local_and_read_only(self):
        for args in [('US', 'Ohio'), ('Canada', 'y'), ('Germany',), ('Uganda',), ('eu', 'Portugal')]:
            self.assertIn('https://', self.run_cli(*args, preview=True))
        self.run_cli('Atlantis', code=1)
        self.run_cli('France', '')
        self.assertFalse(storage.load()['profile'])
        self.assertFalse((storage.home() / 'outbox').exists())

    def test_only_missing_location_is_asked_and_reused_without_adding_to_letters(self):
        self.state['profile'] = profile('eu')
        storage.save(self.state)
        self.run_cli('Germany', 'd')
        state = storage.load()
        self.assertEqual(state['profile']['batch_country'], 'DE')
        self.assertEqual(state['profile']['country'], '')
        self.assertEqual({r['broker'] for r in state['requests'].values()}, set(coverage.reviewed('DE')))
        self.run_cli('d')
        self.assertEqual(set(storage.load()['requests']), set(state['requests']))
        self.assertFalse(tracker.send_queue(state, 100, scheduled=True))
        self.assertFalse(state.get('business'))

    def test_large_group_sends_all_and_never_releases_the_rest_of_the_queue(self):
        self.state['profile'] = profile('uk')
        self.state['brokers']['outside'] = dict(name='Not reviewed', email='wrong@example.com', website='https://example.com')
        unrelated, = tracker.prepare(self.state)
        storage.save(self.state)
        seen, server, no_wait = self.mail_server()
        with server, no_wait, mock.patch.dict(os.environ, {'FDB_SMTP_HOST': 'smtp.example.com', 'FDB_SMTP_PASS': 'app-password-for-test'}):
            self.run_cli('s')
            self.run_cli()
        expected = [b['email'] for b in coverage.reviewed('GB').values() if b['email']]
        self.assertGreater(len(expected), 20)
        self.assertCountEqual([str(msg['To']) for msg in seen['messages']], expected)
        self.assertEqual([r['ref'] for r in records.unsent(storage.load())], [unrelated['ref']])
        self.assertNotIn('wrong@example.com', (storage.home() / 'outbox' / 'optout-send.html').read_text(encoding='utf-8'))

    def test_old_forms_and_unseen_brokers_cannot_join_a_batch(self):
        self.state['profile'] = profile('australia')
        self.state['brokers']['outside'] = dict(name='Forbidden', email='', website='https://example.com/', rights_url='https://example.com/remove')
        tracker.prepare_forms(self.state)
        key, broker = next((k, r) for k, r in coverage.reviewed('AU').items() if r['email'])
        self.state['brokers'][key] = dict(broker, unseen=True)
        review = batch.plan(self.state)
        self.assertIn(broker['name'], review['unchanged'])
        result = batch.prepare(self.state, review)
        self.assertNotIn('Forbidden', Path(result['forms_page']).read_text(encoding='utf-8'))
        self.assertFalse(set(result['first_refs']) & {ref for ref, r in self.state['requests'].items() if r['broker'] == key})

    def test_revalidation_after_a_move_and_tampered_destination(self):
        self.run_cli('US-OH', 'd', 'Example Person', 'test@example.com')
        state = storage.load()
        self.assertEqual(coverage.market(state['profile']), 'US-OH')
        item = records.unsent(state)[0]
        request = state['requests'][item['ref']]
        state['brokers'][request['broker']]['email'] = 'other@example.com'
        self.assertFalse(regions.allowed(state, request))
        state['profile']['batch_state'] = 'FL'
        self.assertFalse(records.unsent(state))
        self.assertFalse(records.forms_waiting(state))
        tracker.redraft(state)
        self.assertFalse(state['requests'])

    def test_named_country_on_an_older_general_profile_retains_general_wording(self):
        self.state['profile'] = profile('other', 'France')
        review = batch.plan(self.state)
        self.assertFalse(review['unchanged'])
        batch.prepare(self.state, review)
        tracker.redraft(self.state)
        self.assertEqual({r['broker'] for r in self.state['requests'].values()}, set(coverage.reviewed('FR')))
        self.assertTrue(all(r['law'] == 'policy' for r in self.state['requests'].values()))
        self.assertEqual(len(records.unsent(self.state)), len(review['letters']))
        self.assertFalse(laws.covers('other', {'only': ['eu']}))

    def test_skip_before_drafting_and_refresh_afterwards(self):
        self.state['profile'] = profile('new_zealand')
        roster.skip_brokers(self.state, 'MoltSets')
        review = batch.plan(self.state)
        self.assertIn('MoltSets', review['skipped'])
        batch.prepare(self.state, review)
        before = set(self.state['requests'])
        roster.unwanted_business(self.state, refresh=True)
        self.assertEqual(set(self.state['requests']), before)
        self.assertFalse(tracker.prepare(self.state))

    def test_mcp_approval_is_bound_to_current_market(self):
        self.state['profile'] = profile('eu', 'Germany')
        storage.save(self.state)
        first = mcp_server.call_tool('fdb_optout_all', {})
        self.assertEqual(first['market'], 'DE')
        self.state['profile']['country'] = 'France'
        storage.save(self.state)
        with self.assertRaises(errors.Oops):
            mcp_server.call_tool('fdb_optout_all', {'action': 'draft', 'approved': first['review_code']})
        self.assertFalse(storage.load()['requests'])

    def test_set_profile_preserves_batch_market_when_place_is_unchanged(self):
        self.run_cli('Germany', 'd', 'Example Person', 'test@example.com')
        state = storage.load()
        self.assertEqual(state['profile'].get('batch_country'), 'DE')
        sent_ref = records.unsent(state)[0]['ref']
        tracker.mark_sent(state, [sent_ref])
        before_refs = set(state['requests'])
        person.set_profile(state, 'Example Person', 'test@example.com', '', '', '', 'eu', email2='other@example.com')
        self.assertEqual(state['profile'].get('batch_country'), 'DE')
        tracker.redraft(state)
        self.assertEqual(set(state['requests']), before_refs)
        self.assertTrue(regions.allowed(state, state['requests'][sent_ref]))
        # Explicitly setting a different country or changing place clears batch_country
        person.set_profile(state, 'Example Person', 'test@example.com', '', '', 'France', 'eu')
        self.assertNotIn('batch_country', state['profile'])
        self.assertEqual(coverage.market(state['profile']), 'FR')

    def test_set_profile_preserves_batch_state_when_place_is_unchanged(self):
        self.run_cli('US-OH', 'd', 'Example Person', 'test@example.com')
        state = storage.load()
        self.assertEqual(state['profile'].get('batch_state'), 'OH')
        before_refs = set(state['requests'])
        person.set_profile(state, 'Example Person', 'test@example.com', '', '', '', 'us_other')
        self.assertEqual(state['profile'].get('batch_state'), 'OH')
        tracker.redraft(state)
        self.assertEqual(set(state['requests']), before_refs)
        person.set_profile(state, 'Example Person', 'test@example.com', '', '', '', 'california')
        self.assertNotIn('batch_state', state['profile'])
