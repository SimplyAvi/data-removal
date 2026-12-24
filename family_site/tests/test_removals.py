"""From found to gone: every listing the broker search finds gets a removal, and a recheck proves how it ended.

Intent (the approved plan, part found-to-gone): each found listing shows its route (the people-search pass's form, a
letter already sent, or a form sheet with the site's own opt-out link that a member records as submitted, as the forms
page records a company's form); thirty days after a removal the site is searched again; a listing no longer shown is
gone, with the date and a saved search in the history; one still shown is sent again at most twice and then needs a
person; the person's page counts found, removal sent, gone and still listed.

The people and sites are made up. A search's record is written the way the search writes it, so what the removal logic
reads is what a real search leaves behind.
"""

import contextlib
import json
import os
import threading
import unittest
from datetime import date, datetime, time, timedelta
from pathlib import Path
from unittest import mock

from family import household, paths
from family_site.portal import brokers, removals, searches
from family_site.portal.models import Removal

from .test_contacts import ContactCase

TODAY = date(2026, 12, 22)
LETTERS_TO = 'privacy@whitepages.example'
SITE = {'whitepages': 'whitepages.example', 'spokeo': 'spokeo.example', 'fastbackgroundcheck': 'fastbackgroundcheck.example',
        'fastpeoplesearch': 'fastpeoplesearch.example', 'radaris': 'radaris.example'}


def search_id(day, number=1):
    return day.strftime('%Y%m%d') + '-10%02d00-%04x' % (number, number)


def record_of(slug, day, number=1, **found):
    """A finished search's record for the person with that folder name: each keyword is a site key and what the search found there."""
    results = []
    for key, outcome in found.items():
        listing = [{'name': 'Maria Rivera', 'link': 'https://www.' + SITE[key] + '/maria-rivera/' + key, 'likely': True, 'why_likely': 'lists Sampleville, CA'}]
        results.append({'broker': key, 'broker_name': brokers.by_key(key).name, 'kind': 'name', 'outcome': outcome,
                        'listings': listing if outcome == 'listed' else [], 'why': 'The site said it found nobody.' if outcome == 'not_listed' else '',
                        'shot': key + '-name.jpg', 'page': key + '-name.html'})
    return {'id': search_id(day, number), 'slug': slug, 'state': 'done', 'results': results, 'purpose': 'search', 'only': None}


def keep(record):
    """Save the record where the search keeps it, so the person's history shows it."""
    folder = paths.private_dir(searches._folder(record['slug']) / record['id'])
    paths.private_file(folder / 'record.json', json.dumps(record))
    for result in record['results']:
        paths.private_file(folder / result['shot'], 'picture')
        paths.private_file(folder / result['page'], '<html>copy</html>')


class RemovalCase(ContactCase):
    def setUp(self):
        super().setUp()
        self.sign_wider()
        today = mock.patch('family.household.today', side_effect=lambda: self.today.isoformat())
        self.today = TODAY
        today.start()
        self.addCleanup(today.stop)
        self.maria = self.person('Maria Rivera')

    def write_letter(self, days_ago, state='sent', email=LETTERS_TO, name='Whitepages, Inc'):
        """The letters tool's record of a letter to Whitepages sent that many days ago, with the tool's own broker shape."""
        file = Path(self.maria['home']) / 'state.json'
        saved = json.loads(file.read_text()) if file.exists() else {}
        sent = int(datetime.combine(TODAY - timedelta(days=days_ago), time(12)).timestamp())
        saved.setdefault('brokers', {})['wp'] = {'name': name, 'email': email}
        saved.setdefault('requests', {})['req-1'] = {'ref': 'req-1', 'broker': 'wp', 'state': state, 'sent_at': sent, 'body': 'Please delete'}
        file.write_text(json.dumps(saved))

    def pass_state(self, days_ago):
        """The people-search tool's own state file in her own folder, where her pass runs with a config holding only her:
        it last filled in Spokeo's form for her that many days ago."""
        stamp = (TODAY - timedelta(days=days_ago)).isoformat() + 'T10:06:00Z'
        folder = removals.ps_install.person_home(self.maria_slug)
        paths.private_file(folder / 'state.json', json.dumps({'optOuts': {'Spokeo': {'lastSuccess': stamp}}}))

    def pass_installed(self, aidr):
        """The pass's install and run, with the run replaced by `aidr`, and its config written with a stand-in
        passphrase so no test reads this Mac's Keychain."""
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(removals.ps_install, 'require', return_value={'node': 'node'}))
        stack.enter_context(mock.patch.object(removals.ps_install, 'is_installed', return_value=True))
        self.prepare = stack.enter_context(mock.patch.object(removals.ps_config, 'prepare', return_value=('made-up-passphrase', [])))
        stack.enter_context(mock.patch.object(removals.ps_run, 'aidr', side_effect=aidr))
        self.addCleanup(stack.close)

    def found(self, day=TODAY, number=1, **sites):
        record = record_of(self.maria_slug, day, number, **sites)
        keep(record)
        removals.after_search(self.maria, record)
        return record

    def row(self, key):
        return Removal.objects.get(person_slug=self.maria_slug, site_key=key)

    def later(self, days):
        self.today = TODAY + timedelta(days=days)
        return self.today


class RoutePerListing(RemovalCase):
    def test_each_listing_gets_the_route_its_site_has(self):
        self.write_letter(days_ago=5)
        self.found(whitepages='listed', spokeo='listed', fastbackgroundcheck='listed')
        self.assertEqual([(row.site_key, row.route) for row in Removal.objects.order_by('site_key')],
                         [('fastbackgroundcheck', 'form'), ('spokeo', 'pass'), ('whitepages', 'letter')])

    def test_a_letter_already_sent_counts_as_the_removal_and_starts_the_thirty_days_from_its_day(self):
        self.write_letter(days_ago=5)
        self.found(whitepages='listed')
        row = self.row('whitepages')
        self.assertEqual((row.state, row.sends, row.sent_on, row.recheck_on), ('sent', 1, TODAY - timedelta(days=5), TODAY + timedelta(days=25)))

    def test_a_letter_that_never_reached_them_is_no_removal(self):
        self.write_letter(days_ago=5, state='bounced')
        self.found(whitepages='listed')
        self.assertEqual((self.row('whitepages').route, self.row('whitepages').state), ('pass', 'found'))

    def test_the_pass_that_filled_in_a_site_starts_the_thirty_days_from_its_day(self):
        self.found(spokeo='listed')
        self.assertEqual(self.row('spokeo').state, 'found')
        stamp = (TODAY - timedelta(days=3)).isoformat() + 'T10:06:00Z'
        # The state file everyone shared before each person had a folder (DAR-68): the page reads Maria's share of it
        # until the next pass hands it out.
        folder = paths.private_dir(paths.data_root() / 'people-search' / 'home')
        paths.private_file(folder / 'state.json', json.dumps({'optOuts': {'Spokeo|Maria Rivera': {'lastSuccess': stamp}}}))
        removals.refresh(self.maria)
        row = self.row('spokeo')
        self.assertEqual((row.state, row.sent_on, row.recheck_on), ('sent', TODAY - timedelta(days=3), TODAY + timedelta(days=27)))

    def test_a_letter_to_the_company_that_runs_a_site_counts_for_that_site(self):
        # The letters tool lists FastBackgroundCheck and its sister sites only under their operator.
        self.write_letter(days_ago=5, name='Mississippi Tornado Alley, LLC')
        self.found(fastbackgroundcheck='listed', fastpeoplesearch='listed', whitepages='listed')
        self.assertEqual([(row.site_key, row.route) for row in Removal.objects.order_by('site_key')],
                         [('fastbackgroundcheck', 'letter'), ('fastpeoplesearch', 'letter'), ('whitepages', 'pass')])

    def test_a_letter_sent_after_the_listing_was_found_starts_its_thirty_days(self):
        self.found(fastbackgroundcheck='listed')
        self.assertEqual((self.row('fastbackgroundcheck').route, self.row('fastbackgroundcheck').state), ('form', 'found'))
        self.write_letter(days_ago=2, name='Mississippi Tornado Alley, LLC')
        removals.refresh(self.maria)
        row = self.row('fastbackgroundcheck')
        self.assertEqual((row.route, row.state, row.sent_on), ('letter', 'sent', TODAY - timedelta(days=2)))

    def test_a_site_could_not_be_told_on_is_no_listing(self):
        self.found(spokeo='unclear', fastbackgroundcheck='others', radaris='not_listed')
        self.assertEqual(Removal.objects.count(), 0)

    def test_every_site_the_search_visits_has_a_route(self):
        self.assertEqual(sorted(removals.SITES), sorted(broker.key for broker in brokers.BROKERS))

    def test_a_site_neither_tool_reaches_shows_its_own_opt_out_link_and_a_form_sheet(self):
        self.found(fastbackgroundcheck='listed')
        page = self.sam.get('/people/%s/' % self.maria_slug).content.decode()
        for words in ('FastBackgroundCheck', 'Not sent yet', 'https://www.fastbackgroundcheck.com/optout',
                      'I submitted it', 'Name: Maria Rivera', 'https://www.fastbackgroundcheck.example/maria-rivera/fastbackgroundcheck'):
            self.assertIn(words, page)


class FormRecordedLikeTheFormsPage(RemovalCase):
    def test_a_member_records_the_form_as_submitted_and_the_thirty_days_start(self):
        self.found(fastbackgroundcheck='listed')
        reply = self.sam.post('/people/%s/removals/submitted/' % self.maria_slug, {'removal': self.row('fastbackgroundcheck').pk}, follow=True)
        row = self.row('fastbackgroundcheck')
        self.assertEqual((row.state, row.sends, row.sent_on, row.recheck_on), ('sent', 1, TODAY, TODAY + timedelta(days=30)))
        self.assertContains(reply, 'Recorded the FastBackgroundCheck form as submitted for Maria. FastBackgroundCheck is searched again on January 21.')
        self.assertNotContains(reply, '<button>I submitted it</button>')

    def test_someone_who_may_not_manage_her_page_changes_nothing(self):
        self.found(fastbackgroundcheck='listed')
        dana = self.make_member('dana@example.com', 'Dana Cole')
        reply = dana.post('/people/%s/removals/submitted/' % self.maria_slug, {'removal': self.row('fastbackgroundcheck').pk})
        self.assertEqual(reply.status_code, 404)
        self.assertEqual(self.row('fastbackgroundcheck').state, 'found')

    def test_a_form_sheet_cannot_be_recorded_for_a_letter_listing(self):
        self.write_letter(days_ago=5)
        self.found(whitepages='listed')
        reply = self.sam.post('/people/%s/removals/submitted/' % self.maria_slug, {'removal': self.row('whitepages').pk}, follow=True)
        self.assertContains(reply, 'That listing is not waiting for its form. Nothing was changed.')
        self.assertEqual(self.row('whitepages').sends, 1)

    def test_nothing_is_recorded_for_a_relative_who_has_not_signed(self):
        self.found(fastbackgroundcheck='listed')
        with household.edit() as data:
            household.find(data, 'Maria Rivera').pop('signed_on')
        reply = self.sam.post('/people/%s/removals/submitted/' % self.maria_slug, {'removal': self.row('fastbackgroundcheck').pk}, follow=True)
        self.assertContains(reply, 'Nothing runs for this person until they sign.')
        self.assertEqual(self.row('fastbackgroundcheck').state, 'found')


class RecheckAfterThirtyDays(RemovalCase):
    def submit(self, key='fastbackgroundcheck'):
        self.sam.post('/people/%s/removals/submitted/' % self.maria_slug, {'removal': self.row(key).pk})

    def test_a_listing_no_longer_shown_is_gone_with_the_day_and_the_search_that_proved_it(self):
        self.found(fastbackgroundcheck='listed')
        self.submit()
        self.later(30)
        again = self.found(self.today, 2, fastbackgroundcheck='not_listed')
        row = self.row('fastbackgroundcheck')
        self.assertEqual((row.state, row.gone_on, row.gone_search, row.recheck_on), ('gone', self.today, again['id'], None))
        page = self.sam.get('/people/%s/' % self.maria_slug).content.decode()
        self.assertIn('Gone on January 21.', page)
        self.assertIn('/people/%s/listings/' % self.maria_slug + again['id'] + '/copy/fastbackgroundcheck-name.jpg', page)

    def test_a_site_that_shows_only_other_people_with_the_name_counts_as_not_showing_them(self):
        self.found(fastbackgroundcheck='listed')
        self.submit()
        self.later(30)
        self.found(self.today, 2, fastbackgroundcheck='others')
        self.assertEqual(self.row('fastbackgroundcheck').state, 'gone')

    def test_a_site_that_could_not_be_read_is_never_marked_gone(self):
        self.found(fastbackgroundcheck='listed')
        self.submit()
        self.later(30)
        self.found(self.today, 2, fastbackgroundcheck='unclear')
        row = self.row('fastbackgroundcheck')
        self.assertEqual((row.state, row.gone_on, row.tried_on), ('sent', None, self.today))

    def test_a_site_showing_other_people_on_one_page_and_an_unreadable_one_on_another_is_not_gone(self):
        # One page that could not be read must keep the site from being marked gone.
        self.found(fastbackgroundcheck='listed')
        self.submit()
        self.later(30)
        record = record_of(self.maria_slug, self.today, 2, fastbackgroundcheck='others')
        record['results'].append(dict(record['results'][0], kind='phone', outcome='unclear', listings=[], why='The site asked for a check.'))
        keep(record)
        removals.after_search(self.maria, record)
        self.assertEqual((self.row('fastbackgroundcheck').state, self.row('fastbackgroundcheck').gone_on), ('sent', None))

    def test_a_listing_waiting_for_its_removal_is_gone_when_a_search_shows_nobody(self):
        # Rows that are not due (found, still listed and waiting, needing a person) are still judged by any search that shows nobody.
        self.found(fastbackgroundcheck='listed', radaris='listed')
        self.found(self.today, 2, fastbackgroundcheck='not_listed')
        self.assertEqual(self.row('fastbackgroundcheck').state, 'gone')
        self.assertEqual(self.row('radaris').state, 'found')
        self.submit('radaris')
        self.later(30)
        self.found(self.today, 3, radaris='listed')
        self.assertEqual(self.row('radaris').state, 'still_listed')
        self.found(self.today, 4, radaris='others')
        self.assertEqual(self.row('radaris').state, 'gone')

    def test_a_row_that_needs_a_person_is_gone_when_a_search_shows_nobody_and_shows_the_sites_own_link_until_then(self):
        self.found(radaris='listed')
        for round_ in range(1, 4):
            self.submit('radaris')
            self.later(30 * round_)
            self.found(self.today, round_ + 1, radaris='listed')
        self.assertEqual(self.row('radaris').state, 'needs_person')
        self.assertContains(self.sam.get('/people/%s/' % self.maria_slug), 'Open its opt-out page</a>')
        self.assertContains(self.sam.get('/people/%s/' % self.maria_slug), '<a href="https://radaris.com/control-privacy"')
        self.found(self.today, 9, radaris='not_listed')
        self.assertEqual(self.row('radaris').state, 'gone')

    def test_before_the_thirty_days_a_search_does_not_judge_the_removal(self):
        self.found(fastbackgroundcheck='listed')
        self.submit()
        self.later(29)
        self.found(self.today, 2, fastbackgroundcheck='not_listed')
        self.assertEqual(self.row('fastbackgroundcheck').state, 'sent')

    def test_a_form_listing_still_shown_waits_for_the_member_to_fill_it_in_again(self):
        self.found(fastbackgroundcheck='listed')
        self.submit()
        self.later(30)
        self.found(self.today, 2, fastbackgroundcheck='listed')
        row = self.row('fastbackgroundcheck')
        self.assertEqual((row.state, row.sends), ('still_listed', 1))
        self.assertContains(self.sam.get('/people/%s/' % self.maria_slug), '<button>I submitted it</button>')

    def test_a_form_listing_still_shown_after_two_more_submissions_needs_a_person(self):
        self.found(fastbackgroundcheck='listed')
        for round_ in range(1, 4):
            self.submit()
            self.later(30 * round_)
            self.found(self.today, round_ + 1, fastbackgroundcheck='listed')
        row = self.row('fastbackgroundcheck')
        self.assertEqual((row.state, row.sends, row.recheck_on), ('needs_person', 3, None))
        self.assertNotContains(self.sam.get('/people/%s/' % self.maria_slug), '<button>I submitted it</button>')

    def test_a_listing_that_came_back_after_it_was_gone_is_found_again(self):
        self.found(fastbackgroundcheck='listed')
        self.submit()
        self.later(30)
        self.found(self.today, 2, fastbackgroundcheck='not_listed')
        self.later(60)
        self.found(self.today, 3, fastbackgroundcheck='listed')
        row = self.row('fastbackgroundcheck')
        self.assertEqual((row.state, row.sends, row.gone_on), ('found', 0, None))


class SentAgainAtMostTwice(RemovalCase):
    def setUp(self):
        super().setUp()
        self.server.messages.clear()

    def test_a_letter_listing_still_shown_is_written_again_twice_then_needs_a_person(self):
        self.write_letter(days_ago=40)
        self.found(whitepages='listed')
        first = self.row('whitepages')
        self.assertEqual((first.state, first.sends, first.recheck_on), ('still_listed', 2, TODAY + timedelta(days=30)))
        self.assertEqual(len(self.server.messages), 1)
        self.later(30)
        self.found(self.today, 2, whitepages='listed')
        self.assertEqual((self.row('whitepages').state, self.row('whitepages').sends, len(self.server.messages)), ('still_listed', 3, 2))
        self.later(60)
        self.found(self.today, 3, whitepages='listed')
        row = self.row('whitepages')
        self.assertEqual((row.state, row.sends, len(self.server.messages)), ('needs_person', 3, 2))

    def test_the_second_letter_names_the_first_day_and_the_listing_and_nothing_else_about_them(self):
        self.write_letter(days_ago=40)
        self.found(whitepages='listed')
        body = self.server.messages[0]['body']
        for words in ('On 2026-11-12 I asked Whitepages, Inc to remove', 'https://www.whitepages.example/maria-rivera/whitepages',
                      'Name: Maria Rivera', 'Place: Sampleville, California'):
            self.assertIn(words, body)
        self.assertNotIn('.known@', body)

    def test_a_company_with_no_email_address_needs_a_person_at_once(self):
        self.write_letter(days_ago=40, email='')
        self.found(whitepages='listed')
        row = self.row('whitepages')
        self.assertEqual((row.state, row.sends, len(self.server.messages)), ('needs_person', 1, 0))
        self.assertIn('has no email address', row.detail)

    def test_a_removal_that_could_not_go_out_is_not_counted_as_sent(self):
        self.write_letter(days_ago=40)
        with mock.patch.dict(os.environ, {'FDB_SMTP_PASS': 'wrong-password'}):
            self.found(whitepages='listed')
        row = self.row('whitepages')
        self.assertEqual((row.state, row.sends, len(self.server.messages)), ('still_listed', 1, 0))
        self.assertIn('could not be sent again', row.detail)

    def test_a_pass_listing_still_shown_runs_the_pass_for_that_site_and_that_person_only(self):
        self.pass_state(40)
        ran = []

        def filled_in(node, env, argv):
            ran.append((env['AIDR_HOME'], argv))
            self.pass_state(0)
            return 0
        self.pass_installed(filled_in)
        self.found(spokeo='listed')
        folder = str(removals.ps_install.person_home_path(self.maria_slug))
        self.assertEqual(ran, [(folder, ['run', '--only', 'Spokeo', '--no-capsolver'])])
        self.assertEqual(self.prepare.call_args.kwargs['only'], self.maria_slug)
        row = self.row('spokeo')
        self.assertEqual((row.state, row.sends), ('still_listed', 2))

    def test_a_pass_that_stopped_is_not_counted_as_a_removal_sent(self):
        self.pass_state(40)
        self.pass_installed(lambda node, env, argv: 3)
        self.found(spokeo='listed')
        row = self.row('spokeo')
        self.assertEqual((row.state, row.sends), ('still_listed', 1))
        self.assertIn('stopped before it finished', row.detail)

    def test_a_pass_that_exited_cleanly_without_recording_a_removal_is_not_counted_as_sent(self):
        # The tool exits 0 when a CAPTCHA went unanswered, with no new success on record.
        self.pass_state(40)
        self.pass_installed(lambda node, env, argv: 0)
        self.found(spokeo='listed')
        row = self.row('spokeo')
        self.assertEqual((row.state, row.sends), ('still_listed', 1))
        self.assertIn('did not record a removal sent', row.detail)

    def test_the_pass_button_runs_the_pass_as_a_job_and_counts_the_removal_only_when_it_was_recorded(self):
        self.found(spokeo='listed')
        self.pass_installed(lambda node, env, argv: 0)
        self.sam.post('/people/%s/removals/pass/' % self.maria_slug, {'removal': self.row('spokeo').pk})
        self.assertEqual((self.row('spokeo').state, self.row('spokeo').sends), ('found', 0))
        self.pass_installed(lambda node, env, argv: self.pass_state(0) or 0)
        reply = self.sam.post('/people/%s/removals/pass/' % self.maria_slug, {'removal': self.row('spokeo').pk})
        self.assertEqual(reply.status_code, 302)
        self.assertRegex(reply['Location'], r'/jobs/\d+/')
        row = self.row('spokeo')
        self.assertEqual((row.state, row.sends, row.sent_on), ('sent', 1, TODAY))

    def test_a_removal_is_sent_again_with_the_lock_free_for_the_page(self):
        # Mail and the pass are slow, so the lock the person's page waits on is not held while they run.
        self.write_letter(days_ago=40)
        send = removals._resend_letter
        free = []

        def probe(*args):
            taken = []

            def try_lock():
                taken.append(removals._ONE_AT_A_TIME.acquire(timeout=0.5))
                if taken[0]:
                    removals._ONE_AT_A_TIME.release()
            other = threading.Thread(target=try_lock)
            other.start()
            other.join()
            free.append(taken[0])
            return send(*args)
        with mock.patch.object(removals, '_resend_letter', probe):
            self.found(whitepages='listed')
        self.assertEqual(free, [True])
        self.assertEqual(self.row('whitepages').sends, 2)


class CountsAndTheClock(RemovalCase):
    def test_the_page_counts_found_removal_sent_gone_and_still_listed(self):
        self.write_letter(days_ago=40)
        self.found(whitepages='listed', fastbackgroundcheck='listed', radaris='listed')
        self.sam.post('/people/%s/removals/submitted/' % self.maria_slug, {'removal': self.row('fastbackgroundcheck').pk})
        self.later(30)
        self.found(self.today, 2, fastbackgroundcheck='not_listed')
        self.assertEqual(removals.counts(self.maria_slug), {'found': 3, 'sent': 2, 'gone': 1, 'still': 1, 'needs_person': 0})
        page = self.sam.get('/people/%s/' % self.maria_slug).content.decode()
        self.assertIn('<strong>1 of 3 gone.</strong> 3 listings found, 2 removals sent, 1 still listed.', page)

    def test_the_recheck_visits_only_the_sites_that_are_due(self):
        self.write_letter(days_ago=5)
        self.found(whitepages='listed', fastbackgroundcheck='listed', radaris='listed')
        self.sam.post('/people/%s/removals/submitted/' % self.maria_slug, {'removal': self.row('fastbackgroundcheck').pk})
        self.later(30)  # the letter's 30 days (day 25) and the form's (day 30) are up, Radaris was never removed
        captured = []
        with mock.patch.object(removals.jobs, 'start', side_effect=lambda kind, slug, steps, user, quiet=False: captured.append(steps)):
            removals.start_recheck(None, dict(self.maria, alone=False))
        labels = [label for label, _action in captured[0]]
        self.assertEqual(labels, ['Opening Chrome on this Mac', 'Whitepages (411.com) by name', 'FastBackgroundCheck by name', 'Saving what was found'])

    def test_the_clock_starts_one_recheck_and_tries_a_site_that_could_not_be_read_once_a_day(self):
        self.found(fastbackgroundcheck='listed')
        self.sam.post('/people/%s/removals/submitted/' % self.maria_slug, {'removal': self.row('fastbackgroundcheck').pk})
        self.assertEqual(removals.run_due(), [])
        self.later(30)
        with mock.patch.object(removals.jobs, 'start', return_value=object()) as start:
            self.assertEqual(len(removals.run_due()), 1)
        self.assertEqual(start.call_count, 1)
        self.found(self.today, 2, fastbackgroundcheck='unclear')
        with mock.patch.object(removals.jobs, 'start', return_value=object()) as start:
            self.assertEqual(removals.run_due(), [])
        self.later(31)
        with mock.patch.object(removals.jobs, 'start', return_value=object()) as start:
            self.assertEqual(len(removals.run_due()), 1)

    def test_a_recheck_that_stopped_is_not_started_again_the_same_day(self):
        # A stopped search leaves its sites due, and the hourly clock must not reopen Chrome each hour.
        self.found(fastbackgroundcheck='listed')
        self.sam.post('/people/%s/removals/submitted/' % self.maria_slug, {'removal': self.row('fastbackgroundcheck').pk})
        self.later(30)
        with mock.patch.object(removals.jobs, 'start', return_value=object()) as start:
            self.assertEqual(len(removals.run_due()), 1)
            self.assertEqual(removals.run_due(), [])
            self.assertEqual(removals.run_due(), [])
        self.assertEqual(start.call_count, 1)
        self.later(31)
        with mock.patch.object(removals.jobs, 'start', return_value=object()):
            self.assertEqual(len(removals.run_due()), 1)

    def test_the_sites_own_clock_thread_looks_for_due_sites_again_and_again_and_survives_a_failed_look(self):
        # The thread holds no database connection of its own here: run_due is replaced, its work is covered by the tests beside this one.
        looks, enough, stop = [], threading.Event(), threading.Event()

        def look():
            looks.append(1)
            if len(looks) == 1:
                raise RuntimeError('a look that failed')
            enough.set()
            return []
        with mock.patch.object(removals, 'run_due', look):
            clock = threading.Thread(target=removals.loop, args=(0.01, stop))
            clock.start()
            self.assertTrue(enough.wait(5))
            stop.set()
            clock.join(5)
        self.assertFalse(clock.is_alive())
        self.assertGreaterEqual(len(looks), 2)

    def test_a_removal_that_could_not_be_sent_again_is_tried_again_tomorrow_not_within_the_hour(self):
        self.write_letter(days_ago=40)
        with mock.patch.dict(os.environ, {'FDB_SMTP_PASS': 'wrong-password'}):
            self.found(whitepages='listed')
        self.assertEqual(removals.due(self.maria_slug)[0].tried_on, TODAY)
        with mock.patch.object(removals.jobs, 'start', return_value=object()) as start:
            self.assertEqual(removals.run_due(), [])
        self.assertEqual(start.call_count, 0)
        self.later(1)
        with mock.patch.object(removals.jobs, 'start', return_value=object()) as start:
            self.assertEqual(len(removals.run_due()), 1)
        self.assertEqual(start.call_count, 1)

    def test_the_pass_note_says_what_is_true_about_the_pass(self):
        self.found(spokeo='listed')
        page = lambda: self.sam.get('/people/%s/' % self.maria_slug).content.decode()
        with mock.patch.object(removals.ps_install, 'is_installed', return_value=False):
            self.assertIn('is not installed on this computer, so nothing sends this removal yet', page())
            self.assertNotIn('Send it through the pass now', page())
        with mock.patch.object(removals.ps_install, 'is_installed', return_value=True), mock.patch.object(removals.ps_run, 'load_results', return_value={}):
            self.assertIn('first run is done by hand', page())
        with mock.patch.object(removals.ps_install, 'is_installed', return_value=True), \
                mock.patch.object(removals.ps_run, 'load_results', return_value={'first_run_on': '2026-12-01'}):
            self.assertIn('sends this removal in its next run', page())

    def test_a_viewer_reads_the_counts_but_has_no_buttons(self):
        self.found(fastbackgroundcheck='listed')
        from family_site.portal import accounts
        from family_site.portal.models import Profile, ViewAccess
        viewer = accounts.create_account('maria.view@example.com', Profile.VIEWER, invited_by=self.operator)
        ViewAccess.objects.create(user=viewer, person_slug=self.maria_slug)
        page = self.sign_in('maria.view@example.com').get('/people/%s/' % self.maria_slug).content.decode()
        self.assertIn('<strong>0 of 1 gone.</strong> 1 listing found, 0 removals sent, 0 still listed.', page)
        self.assertNotIn('<button>I submitted it</button>', page)

    def test_the_recheck_search_is_kept_in_the_history_and_says_which_sites_it_visited(self):
        self.found(fastbackgroundcheck='listed')
        self.sam.post('/people/%s/removals/submitted/' % self.maria_slug, {'removal': self.row('fastbackgroundcheck').pk})
        self.later(30)
        record = record_of(self.maria_slug, self.today, 2, fastbackgroundcheck='not_listed')
        record.update(purpose='recheck', only=['fastbackgroundcheck'], started='2027-01-21T15:00:00+00:00', finished='2027-01-21T15:01:00+00:00',
                      by='the thirty-day recheck', searched_for={'name': 'Maria Rivera', 'city': 'Sampleville', 'state': 'CA', 'phone': ''}, by_hand=[])
        keep(record)
        removals.after_search(self.maria, record)
        history = self.sam.get('/people/%s/listings/' % self.maria_slug).content.decode()
        self.assertIn('Recheck · Finished', history)
        page = self.sam.get('/people/%s/listings/' % self.maria_slug + record['id'] + '/').content.decode()
        self.assertIn('This search checked a removal: it visited only fastbackgroundcheck.', page)


if __name__ == '__main__':
    unittest.main()
