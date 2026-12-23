"""Writing only to brokers on a government registry: the "registered" switch and the --registered flag."""

import contextlib
import io
from unittest import mock

from fuck_data_brokers import batch, cli, commands, mcp_server, menu, prompts, roster, storage, tracker

from .support import FdbCase


def broker(name, source, email=True, **more):
    host = name.lower().replace(' ', '') + '.example.com'
    return {'name': name, 'email': 'privacy@' + host if email else '', 'website': 'https://' + host, 'rights_url': 'https://' + host + '/privacy', 'source': source, **more}


class RegisteredTests(FdbCase):
    def setUp(self):
        super().setUp()
        self.person('california')
        self.state['brokers'] = {
            'ca-1': broker('Signed Up', 'california registry'),
            'tx-2': broker('Texas Form', 'texas registry', email=False),
            'more-reported': broker('Reported Only', 'reported, with evidence'),
            'more-form': broker('Reported Form', 'reported, with evidence', email=False),
            'more-twin': broker('Twin', 'reported, with evidence'),
            'or-3': broker('Twin LLC', 'oregon registry', same_as='more-twin'),
            'app-shop': broker('Shop', 'platform, read on its own pages'),
        }

    def run_cli(self, *args):
        storage.save(self.state)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(prompts, 'ask', return_value='y'):
            self.assertEqual(cli.main(list(args)), 0)
        self.state = storage.load()
        return out.getvalue()

    def asked(self):
        return {r['broker'] for r in self.state['requests'].values()}

    def test_everyone_gets_a_letter_until_you_choose(self):
        tracker.prepare(self.state)
        tracker.prepare_forms(self.state)
        self.assertEqual(self.asked(), {'ca-1', 'tx-2', 'more-reported', 'more-form', 'more-twin'})
        self.assertFalse(roster.registered(self.state)['registered_only'])

    def test_the_flag_counts_for_one_run_only(self):
        tracker.prepare(self.state, registered=True)
        tracker.prepare_forms(self.state, registered=True)
        self.assertEqual(self.asked(), {'ca-1', 'tx-2', 'more-twin'}, 'a company registered under a second entry is registered')
        tracker.prepare(self.state)
        self.assertIn('more-reported', self.asked())

    def test_the_switch_stays_on_and_drops_only_unsent_requests(self):
        tracker.prepare(self.state)
        tracker.prepare_forms(self.state)
        self.state['brokers']['more-sent'] = broker('Already Asked', 'reported, with evidence')
        tracker.mark_sent(self.state, [tracker.prepare(self.state, keys={'more-sent'})[0]['ref']])
        app = tracker.prepare(self.state, match='shop')[0]
        done = roster.registered(self.state, True)
        self.assertEqual((done['registered'], done['removed_drafts']), (3, 2))
        self.assertEqual(self.asked(), {'ca-1', 'tx-2', 'more-twin', 'more-sent', 'app-shop'})
        self.assertIn(app['ref'], self.state['requests'])
        self.assertEqual(tracker.prepare(self.state) + tracker.prepare_forms(self.state), [])
        self.assertIn('registered off', tracker.status(self.state)['who_gets_letters'])
        roster.registered(self.state, False)
        self.assertEqual([r['broker'] for r in tracker.prepare(self.state)], ['more-reported'])

    def test_a_broker_you_name_in_full_still_gets_its_letter(self):
        roster.registered(self.state, True)
        self.assertEqual(tracker.prepare(self.state, match='reported'), [])
        self.assertEqual([r['broker'] for r in tracker.prepare(self.state, match='Reported Only')], ['more-reported'])

    def test_your_own_phone_company_still_gets_its_letter(self):
        self.state['brokers']['tel-carrier'] = broker('Carrier', 'phone company, read on its own pages')
        roster.registered(self.state, True)
        with mock.patch.object(tracker.telecom, 'tel_ok', return_value=True):
            self.assertEqual(tracker.telecom_letter(self.state, 'tel-carrier')['broker'], 'tel-carrier')

    def test_the_region_batch_respects_the_switch(self):
        rows = {key: dict(self.state['brokers'][key], evidence='https://example.com/list') for key in ('ca-1', 'more-reported')}
        with mock.patch.object(batch, 'load_rows', return_value=('us-ca', rows)), mock.patch.object(batch.coverage, 'same_route', return_value=True), \
                mock.patch.object(batch.coverage, 'covers', return_value=True):
            self.assertEqual([item['key'] for item in batch.plan(self.state)['letters']], ['more-reported', 'ca-1'])
            roster.registered(self.state, True)
            plan = batch.plan(self.state)
        self.assertEqual(([item['key'] for item in plan['letters']], plan['skipped']), (['ca-1'], ['Reported Only']))

    def test_command_line(self):
        shown = self.run_cli('find', '--registered')
        self.assertIn('Signed Up  <privacy@signedup.example.com>  not asked yet  (registered)', shown)
        self.assertNotIn('Reported', shown)
        self.assertIn('Reported Only', self.run_cli('find'))
        self.run_cli('letters', '--registered')
        self.run_cli('forms', '--registered')
        self.assertEqual(self.asked(), {'ca-1', 'tx-2', 'more-twin'})
        self.assertIn('all of them', self.run_cli('registered'))
        self.assertIn('registered brokers only', self.run_cli('registered', 'on'))
        self.assertTrue(self.state['registered'])
        self.assertIn('not on a registry', self.run_cli('find', 'Reported Only'))
        self.run_cli('registered', 'off')
        self.assertFalse(self.state['registered'])

    def test_before_the_list_is_downloaded_it_says_so(self):
        self.state['brokers'] = {}
        shown = self.run_cli('registered', 'on')
        self.assertIn('You have no broker list yet. Run "brokers" to download it. You write to registered brokers only.', shown)
        self.assertNotIn('0 of the 0', shown)
        self.assertTrue(self.state['registered'])

    def test_menu_and_mcp(self):
        self.assertIn('registered', [key for key, _, _ in menu.MENU])
        for answer, expected in (('y', True), ('', True), ('n', False)):
            with mock.patch.object(prompts, 'ask', return_value=answer), contextlib.redirect_stdout(io.StringIO()):
                commands.do_registered(self.state)
            self.assertEqual(self.state['registered'], expected)
        storage.save(self.state)
        self.assertFalse(mcp_server.call_tool('fdb_registered', {})['registered_only'])
        self.assertTrue(mcp_server.call_tool('fdb_registered', {'on': 'yes'})['registered_only'])
        self.assertTrue(storage.load()['registered'])
