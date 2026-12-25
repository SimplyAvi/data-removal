"""The guided home and person pages, walked in a real browser the way a family member uses them.

Intent (the approved plan for the redesign, direction A, guided steps): the home page says what the project is for,
explains four steps (Find, Ask, Check, Stop) with this family's live counts, says what needs the person, and shows
each person with a five-stage track; a person's page opens with the one next step over five steps with the current
one open, each step reachable and readable; recording a form as submitted still works and moves the page along. Words
are plain: no ISO dates, and the operator reads "you, who run this site". The site stays script-free, so every press
here is a fold-out, a tab or a link.

Intent (the later request to simplify the home page and make the whole site more engaging, built as the chosen design,
Friendly progress): the home page leads with one next box that names the first thing waiting and lists the rest under
it, shows one card per person with a five-part bar and marks the ones who need the person, and opens no explanation
until one of the four steps is pressed; the administrator's per-person cards sit in a fold-out.

Intent (the approved plan for the friendlier family site, piece 1, and the captain's words "it looks a lot like a computer
text ... the box where stuff is being recorded that it's being deleted or requested ... needs to look better", and "hover over
it and just get a link to the companies"): a member who sends a made-up person's letters reads a plain count that moves while
letters go out, three named steps and one chip per company; a stopped send says why beside a fix button; a finished send says
what happens next; What was sent filters by chip and shows each letter on paper; no code box shows outside Technical details;
and every company name opens a script-free card on hover and on keyboard focus.
"""

import contextlib
import json
import re
import sqlite3
import time as clock
from datetime import date, datetime, timedelta
from pathlib import Path

from family_site.simulate import MAILBOX

from .journey import Journey

FBC = '#removal-fastbackgroundcheck'
ISO_DATE = re.compile(r'\b\d{4}-\d{2}-\d{2}\b')


class GuidedJourney(Journey):
    def test_home_then_a_person_then_each_step_then_a_form_recorded_as_submitted(self):
        self.brokers.list_fastbackgroundcheck()
        sam = self.sign_in('sam.rivera@example.com')

        # Home: what the project is for, four steps with live numbers, and one card a person with five stages.
        self.assertIn('asks every data broker to delete your family', sam.inner_text('.hero'))
        self.assertEqual(sam.locator('.how label.tab').count(), 4)
        self.assertEqual(sam.locator('.how .panel:visible').count(), 0, 'no explanation is open until a step is pressed')
        self.assertEqual(sam.locator('.member').count(), 4)
        self.assertEqual(sam.locator('.member ol.track li').count(), 4 * 5)

        # Each of the four steps opens its own panel, and only that one.
        for number, words in ((2, 'The letters tool writes a real deletion'), (3, 'A broker saying deleted is not proof'),
                              (4, 'Each person gets a checklist'), (1, 'looks them up on 8 people-search sites')):
            sam.click('label[for=how-%d]' % number)
            self.assertIn(words, sam.inner_text('#panel-%d' % number))
            self.assertEqual(sam.locator('.how .panel:visible').count(), 1)
        self.assertIn('0 of 4 people searched so far', sam.inner_text('#panel-1'))

        # The next box names the one thing waiting, Tom's wider permission, and the person it waits on is marked on their card.
        self.assertIn('Mail Tom a new approval link', sam.inner_text('.next'))
        self.assertIn('Nothing runs for Tom until they sign.', sam.inner_text('.next'))
        self.assertEqual(sam.locator('.next .needs li').count(), 0, 'nothing else waits, so no list follows the box')
        self.assertEqual(sam.locator('.member.wants .name').all_inner_texts(), ['Tom Rivera'])
        self.assertIsNone(ISO_DATE.search(sam.inner_text('body')), 'a date reads as an ISO date')

        # A person: the one next step, five steps, the next one open.
        sam.click('a.name:has-text("Maria Rivera")')
        self.assertIn('next for maria', sam.inner_text('.next').lower())
        self.assertEqual(sam.locator('details.step').count(), 5)
        self.assertEqual(sam.locator('details.step[open]').count(), 1)
        self.assertTrue(sam.locator('details.step.now[open]').count() == 1, 'the current step starts open')
        self.assertIsNone(ISO_DATE.search(sam.inner_text('body')))

        # Each step opens and says its own thing; the steps reach the other pages.
        self.open_step(sam, 1)
        self.assertIn('Signed ', sam.inner_text('#step-1'))
        self.open_step(sam, 2)
        self.assertIn('Letters to brokers', sam.inner_text('#step-2 summary'))
        self.open_step(sam, 3)
        self.assertIn('Not searched yet', sam.inner_text('#step-3'))
        self.open_step(sam, 5)
        sam.click('#step-5 a:has-text("Open the steps")')
        self.assertIn('Stop calls, texts and mail', sam.inner_text('h1'))

        # Step 3 searches; the found listings appear in step 4, and the home page counts them.
        self.search(sam)
        self.wait_for(sam, 'TruePeopleSearch asks you to confirm you are a person.')
        self.brokers.answer_check()
        self.wait_for(sam, 'Finished.')
        sam.goto(self.sim.base + self.path())
        self.open_step(sam, 4)
        self.assertIn('0 of 6 gone.', sam.locator('#removals').inner_text())

        # Recording a form as submitted: the form sheet opens, the button records it, and the page says so.
        sam.click(FBC + ' summary')
        sam.click(FBC + ' button:has-text("I submitted it")')
        self.assertIn('Recorded the FastBackgroundCheck form as submitted for Maria.', sam.inner_text('body'))
        self.open_step(sam, 4)
        self.assertIn('Removal sent ' + date.today().strftime('%B ') + str(date.today().day), sam.locator(FBC).inner_text())
        self.assertIsNone(ISO_DATE.search(sam.inner_text('body')))
        sam.goto(self.sim.base + '/')
        self.assertIn('6 listings found', sam.inner_text('label[for=how-1]'))

    def test_the_operator_reads_you_who_run_this_site_and_the_weekly_run_line(self):
        avery = self.sign_in(MAILBOX)
        avery.click('.family details.fold > summary')
        text = avery.inner_text('body')
        self.assertIn('you, who run this site', text)
        self.assertNotIn('operator', text.lower())
        self.assertIn('Weekly run', text)
        self.assertRegex(avery.inner_text('#weekly-run'), r'The weekly run is off\. No new letters or reminders go out and no replies are read for the \d+ people it covers\. Once on, it runs every Monday at 9:00 AM\.')
        self.assertIsNone(ISO_DATE.search(text))
        self.assertGreaterEqual(avery.locator('.member').count(), 10)


NOW = int(clock.time())
BROKERS = {
    'ca-1001': {'name': 'Swarm Holdings, Inc.', 'email': 'privacy@swarm.example', 'website': 'https://www.theswarm.com',
                'rights_url': 'https://www.theswarm.com/privacy'},
    'b-acme': {'name': 'Acme People Finder', 'email': 'optout@acme.example', 'website': 'https://acme.example', 'rights_url': 'https://acme.example/optout'},
    'b-zed': {'name': 'Zed Records', 'email': 'zed@zed.example', 'website': 'https://zed.example', 'rights_url': ''},
    'b-old': {'name': 'Old Ledger', 'email': 'old@ledger.example', 'website': 'https://ledger.example', 'rights_url': ''},
    'b-form': {'name': 'FormOnly Data', 'email': '', 'website': 'https://formonly.example', 'rights_url': ''},
}


def request(ref, broker, state, sent_days_ago=None, **more):
    sent = NOW - sent_days_ago * 86400 if sent_days_ago is not None else 0
    return {'ref': ref, 'broker': broker, 'law': 'ccpa', 'state': state, 'subject': 'Deletion request', 'body': 'Please delete everything about Maria Rivera.',
            'sent_at': sent, 'due_at': sent + 45 * 86400 if sent else 0, 'answers': [], **more}


class SendingJourney(Journey):
    """Maria's first letters, with the letters tool's state file written the way the tool saves it after each letter."""

    def write_state(self, *requests):
        file = Path(self.person()['home']) / 'state.json'
        state = json.loads(file.read_text()) if file.exists() else {}
        state['brokers'], state['requests'] = BROKERS, {item['ref']: item for item in requests}
        file.write_text(json.dumps(state))

    @contextlib.contextmanager
    def database(self):
        with contextlib.closing(sqlite3.connect(str(self.sim.home / 'site' / 'db.sqlite3'))) as connection, connection:
            yield connection

    def make_job(self, state, step, reason='', log='Step 3 of 3: Writing and sending the first letters\nSent 2 letters.\n', kind='first_letters',
                 labels=('Saving the details in the letters tool', 'Saving the mailbox password in the Keychain', 'Writing and sending the first letters')):
        started = (datetime.utcnow() - timedelta(minutes=10)).strftime('%Y-%m-%d %H:%M:%S')
        with self.database() as db:
            cursor = db.execute('insert into portal_job (kind, person_slug, state, log, step, step_count, step_labels, reason, created) '
                                'values (?, ?, ?, ?, ?, ?, ?, ?, ?)', (kind, self.maria_slug, state, log, step, len(labels), json.dumps(list(labels)), reason, started))
            return cursor.lastrowid

    def finish_job(self, job, state, reason=''):
        with self.database() as db:
            db.execute('update portal_job set state = ?, step = 3, reason = ?, finished = datetime(?, ?) where id = ?',
                       (state, reason, 'now', 'utc', job))

    def code_boxes_outside_technical_details(self, page):
        return page.evaluate("() => [...document.querySelectorAll('pre, code')].filter(e => !e.closest('details.tech')).length")

    def test_the_count_moves_while_letters_go_out_then_the_page_says_what_happens_next(self):
        sam = self.sign_in('sam.rivera@example.com')
        self.write_state(request('r1', 'ca-1001', 'sent', 0), request('r2', 'b-acme', 'sent', 0), request('r3', 'b-zed', 'draft'),
                         request('r4', 'b-form', 'form', via='form'), request('r5', 'b-old', 'done', 30, log=['2026-12-03  Reply: deleted.']))
        job = self.make_job('running', 3)
        sam.goto(self.sim.base + '/jobs/%d/' % job)

        # Mid-send: a count of letters out of letters, a meter, three named steps and one tile per company.
        self.assertEqual(sam.inner_text('.progress .count b'), '2 of 3')
        self.assertIn('letters sent', sam.inner_text('.progress .count'))
        self.assertEqual(sam.locator('.meter span').get_attribute('style').replace(' ', ''), 'width:67%')
        steps = sam.locator('ol.stages').first.locator('li')
        self.assertEqual(steps.all_inner_texts()[0].split('\n')[1], 'Saved the details')
        self.assertIn('Locked the mailbox password away', steps.all_inner_texts()[1])
        self.assertIn('Writing and sending the letters', steps.all_inner_texts()[2])
        self.assertEqual(sam.locator('ul.tiles > li').count(), 3, 'a letter sent before this send and a form sheet are not part of it')
        self.assertIn('Sending now', sam.inner_text('ul.tiles'))
        self.assertEqual(sam.locator('ul.tiles > li.sent').count(), 2)
        self.assertIn('Working.', sam.inner_text('.stateline'))
        self.assertEqual(sam.locator('meta[http-equiv=refresh]').count(), 1)
        self.assertEqual(self.code_boxes_outside_technical_details(sam), 0)
        self.assertEqual(sam.locator('details.tech[open]').count(), 0)
        self.assertEqual(sam.locator('script').count(), 0)

        # The tool saves its state after each accepted letter, so the third letter moves the count on the next refresh.
        self.write_state(request('r1', 'ca-1001', 'sent', 0), request('r2', 'b-acme', 'sent', 0), request('r3', 'b-zed', 'sent', 0),
                         request('r4', 'b-form', 'form', via='form'))
        sam.reload()
        self.assertEqual(sam.inner_text('.progress .count b'), '3 of 3')

        # Finished: what happens next, from the law table's 45 days, and no printout in view.
        self.finish_job(job, 'done')
        sam.reload()
        self.assertIn('Finished.', sam.inner_text('.stateline'))
        self.assertIn("Maria's first letters are on their way", sam.inner_text('h1'))
        self.assertIn('within 45 days, by about ' + (date.today() + timedelta(days=45)).strftime('%B ') + str((date.today() + timedelta(days=45)).day), sam.inner_text('body'))
        self.assertIn('Replies are read every Monday', sam.inner_text('body'))
        self.assertNotIn('the site is working', sam.inner_text('.hero').lower())
        self.assertIn('1 company only takes their own form', sam.inner_text('.callout'))
        self.assertEqual(sam.locator('meta[http-equiv=refresh]').count(), 0)
        self.assertEqual(self.code_boxes_outside_technical_details(sam), 0)
        sam.click('details.tech summary')
        self.assertIn('Sent 2 letters.', sam.inner_text('details.tech pre'))

    def test_a_finished_send_with_a_letter_still_waiting_does_not_say_all_sent(self):
        sam = self.sign_in('sam.rivera@example.com')
        self.write_state(request('r1', 'ca-1001', 'sent', 0), request('r2', 'b-zed', 'draft'))
        job = self.make_job('done', 3)
        self.finish_job(job, 'done')
        sam.goto(self.sim.base + '/jobs/%d/' % job)
        self.assertEqual(sam.inner_text('.progress .count b'), '1 of 2')
        self.assertIn('Finished', sam.inner_text('.progress .count .chip'))
        self.assertNotIn('All sent', sam.inner_text('body'))
        self.assertIn('1 more letter waits for the weekly run', sam.inner_text('.progress'))
        self.assertIn('1 company now has Maria\'s request in writing. 1 more waits', sam.inner_text('.hero'))
        self.assertEqual(sam.locator('ul.tiles > li.stop').inner_text().splitlines()[-1], 'Not sent')

    def test_a_send_that_stopped_before_writing_any_letter_says_no_letters_were_sent(self):
        sam = self.sign_in('sam.rivera@example.com')
        self.write_state()
        job = self.make_job('failed', 1, reason='Could not start the letters tool: no such file', log='')
        self.finish_job(job, 'failed', 'Could not start the letters tool: no such file')
        sam.goto(self.sim.base + '/jobs/%d/' % job)
        self.assertEqual(sam.inner_text('.progress .count b'), 'No letters sent')
        self.assertNotIn('Getting ready', sam.inner_text('body'))

    def test_a_search_that_stopped_points_at_the_reason_shown_below_it(self):
        sam = self.sign_in('sam.rivera@example.com')
        job = self.make_job('failed', 1, reason='Chrome would not start', log='', kind='broker_search')
        self.finish_job(job, 'failed', 'Chrome would not start')
        sam.goto(self.sim.base + '/jobs/%d/' % job)
        self.assertIn('Fix what the reason below says, then search again.', sam.inner_text('.stateline'))
        self.assertIn('Chrome would not start', sam.inner_text('.plainbox'))

    def test_a_search_saving_what_it_found_names_that_step_instead_of_still_searching(self):
        # Intent (the request that the run pages read well, and the walkthrough, which showed Searching for twenty seconds
        # after the last site and a recheck of one site as 1 sites): while a search is on a site the page says Searching, and
        # once it is saving, it says so; a one-site search counts 1 site.
        sam = self.sign_in('sam.rivera@example.com')
        job = self.make_job('running', 2, log='', kind='broker_search', labels=('Opening Chrome on this Mac', 'Spokeo by name', 'Saving what was found'))
        sam.goto(self.sim.base + '/jobs/%d/' % job)
        self.assertEqual(sam.inner_text('.stateline strong'), 'Searching.')
        self.assertEqual(sam.inner_text('.ring span'), 'of 1 site checked')
        with self.database() as db:
            db.execute('update portal_job set step = 3 where id = ?', (job,))
        sam.reload()
        self.assertEqual(sam.inner_text('.stateline strong'), 'Saving what was found.')

    def test_a_send_the_mailbox_refused_says_why_beside_the_fix_and_try_again(self):
        sam = self.sign_in('sam.rivera@example.com')
        self.write_state(request('r1', 'ca-1001', 'sent', 0), request('r2', 'b-acme', 'draft'), request('r3', 'b-zed', 'draft'))
        refusal = 'Your email provider refused that password. It wants an app password, not your normal one.'
        job = self.make_job('failed', 3, reason='The letters tool failed (send): Company list: 60 companies', log='Step 3 of 3: Writing and sending the first letters\nSent 1 letter.\n' + refusal + '\n')
        sam.goto(self.sim.base + '/jobs/%d/' % job)
        self.assertIn("Maria's letters paused part way", sam.inner_text('h1'))
        self.assertEqual(sam.inner_text('.progress .count b'), '1 of 3')
        self.assertIn('The mailbox turned the password down.', sam.inner_text('.plainbox'))
        self.assertIn('Nothing will be sent twice', sam.inner_text('.plainbox'))
        self.assertIn('Try again', sam.inner_text('.plainbox'))
        self.assertEqual(sam.locator('ul.tiles > li.stop').count(), 2)
        self.assertIn('Not sent', sam.inner_text('ul.tiles'))
        self.assertEqual(self.code_boxes_outside_technical_details(sam), 0)

    def test_what_was_sent_filters_by_chip_and_shows_the_letter_on_paper(self):
        sam = self.sign_in('sam.rivera@example.com')
        self.write_state(request('r1', 'ca-1001', 'sent', 3), request('r2', 'b-acme', 'sent', 3), request('r3', 'b-old', 'done', 30, log=['2026-12-03  Reply: deleted.']),
                         request('r4', 'b-zed', 'acknowledged', 20, log=['2026-12-05  Reply: received.']), request('r5', 'b-form', 'form', via='form'))
        sam.goto(self.sim.base + self.path('history/'))
        self.assertEqual(sam.inner_text('.headline'), '1 of 5 say deleted')
        self.assertEqual(sam.locator('li.r').count(), 5)
        self.assertEqual(sam.locator('li.r .trk').count(), 5, 'every row has its Requested, In progress, Deleted path')
        self.assertIn('answer due', sam.inner_text('ul.cos'))
        sam.click('label[for=fc-requested]')
        self.assertEqual(sam.locator('li.r:visible').count(), 2)
        self.assertEqual(sam.locator('li.r:visible .chip').all_inner_texts(), ['Requested', 'Requested'])
        sam.click('label[for=fc-needs]')
        self.assertIn('FormOnly Data', sam.inner_text('li.r:visible'))
        self.assertEqual(sam.locator('li.r:visible').count(), 1)
        sam.click('label[for=fc-all]')
        self.assertEqual(sam.locator('li.r:visible').count(), 5)
        sam.locator('.co-name:has-text("Old Ledger")').hover()
        self.assertIn("Not on California's data broker registry", sam.locator('.co:has-text("Old Ledger") .co-card').inner_text())
        self.assertIn('They wrote on December 3 that Maria\'s details are deleted.', sam.inner_text('body'))
        sam.locator('li.r:has-text("Old Ledger") summary').click()
        self.assertIn('Please delete everything about Maria Rivera.', sam.inner_text('li.r:has-text("Old Ledger") .paper'))
        self.assertEqual(sam.evaluate("() => getComputedStyle(document.querySelector('.paper')).fontFamily.includes('Georgia')"), True)
        self.assertEqual(self.code_boxes_outside_technical_details(sam), 0)

    def test_the_tracker_groups_companies_by_status_and_each_company_has_its_own_page(self):
        """Intent (the approved Tracker direction, DAR-88): home shows a count card per person that opens a tracker grouped by
        status, and each company opens a page with its chip, the date it must answer by, dated history and an About card. Another
        household's member cannot open it.

        Intent (the chosen whole-site design, Friendly progress): the home page's ring counts the same companies as the people's
        cards, and each company that deleted someone shows under Wins so far, opening its own page."""
        sam = self.sign_in('sam.rivera@example.com')
        self.write_state(request('r1', 'ca-1001', 'sent', 3), request('r3', 'b-old', 'done', 30, log=['2026-12-03  Reply: deleted.']),
                         request('r4', 'b-zed', 'acknowledged', 20, log=['2026-12-05  Reply: acknowledged.']), request('r5', 'b-form', 'form', via='form'))
        sam.goto(self.sim.base + '/')
        self.assertIn('Next date:', sam.inner_text('.datebar'))
        card = sam.locator('.member:has-text("Maria Rivera")')
        self.assertIn('1/4', card.locator('.mring').inner_text())
        self.assertIn('1 of 4 companies', card.locator('.mring').get_attribute('aria-label'))
        counts = [re.match(r'(\d+) of (\d+) ', label).groups() for label in sam.eval_on_selector_all('.member .mring', 'rings => rings.map(ring => ring.getAttribute("aria-label"))')]
        deleted, total = sum(int(done) for done, _ in counts), sum(int(all_) for _, all_ in counts)
        self.assertEqual(sam.locator('.hero .ring').get_attribute('aria-label'), '%d of %d companies have deleted what they held' % (deleted, total))
        win = sam.locator('a.win:has-text("Old Ledger")')
        self.assertIn('for Maria', win.inner_text())
        self.assertIn("They wrote on December 3 that Maria's details are deleted.", win.inner_text())
        self.assertEqual(sam.locator('a.win').count(), 1)
        card.locator('a:has-text("tracker")').click()
        self.assertEqual(sam.locator('.ghead').all_inner_texts()[:4], ['Needs you\n1', 'In progress\n1', 'Requested\n1', 'Deleted\n1'])
        sam.locator('a.coname:has-text("Old Ledger")').click()
        body = sam.inner_text('.body')
        self.assertIn('Deleted', sam.inner_text('.statusline'))
        self.assertIn('They wrote on December 3 that Maria\'s details are deleted.', sam.inner_text('.hero'))
        self.assertIn('wrote that Maria\'s details are deleted', sam.inner_text('ol.history'))
        self.assertIn('About this company', body)
        self.assertEqual(self.code_boxes_outside_technical_details(sam), 0)
        outsider = self.sign_in('priya.nair@proton.example')
        self.assertEqual(outsider.goto(self.sim.base + self.path('tracker/')).status, 404)
        self.assertEqual(outsider.goto(self.sim.base + sam.url.replace(self.sim.base, '')).status, 404)

    def test_the_next_date_skips_a_missed_deadline_and_the_company_history_reads_in_plain_words_with_one_sent_day(self):
        """Intent (review of the tracker: the banner must be true, no computer text, one day for one send): a request whose answer date
        has passed is not the next date; a form recorded as submitted reads as a form, with no tool lines or ISO dates; the hero, the
        path and the history give the same sent day."""
        sam = self.sign_in('sam.rivera@example.com')
        day = (date.today() - timedelta(days=1)).isoformat()  # the tool stamps an evening send with the next UTC day
        self.write_state(request('r1', 'b-zed', 'sent', 60), request('r2', 'ca-1001', 'sent', 3),
                         request('r3', 'b-form', 'sent', 2, via='form', log=[day + '  Form submitted. They have until 2027-02-07.', day + '  Kept as no_record: a later reply read as deleted changes nothing.',
                                                                               day + '  Answer written (use_form).']))
        sam.goto(self.sim.base + '/')
        banner = sam.inner_text('.datebar')
        self.assertIn('Swarm Holdings', banner)
        self.assertNotIn('Zed Records', banner, 'its answer date passed 15 days ago')
        sam.goto(self.sim.base + self.path('company/letter/r3/'))
        history = sam.inner_text('ol.history')
        self.assertIn('Form submitted for Maria', history)
        self.assertIn('The site answered for Maria', history)
        for raw in ('Kept as', 'They have until', 'no_record', 'use_form', '2027-02-07'):
            self.assertNotIn(raw, sam.inner_text('.body'))
        self.assertIsNone(ISO_DATE.search(sam.inner_text('.body')))
        sent_day = (date.today() - timedelta(days=2)).strftime('%b ') + str((date.today() - timedelta(days=2)).day)
        self.assertEqual(sam.locator('ol.path li').first.locator('small').inner_text(), sent_day)
        self.assertIn(sent_day, sam.locator('ol.history li.sent .day').inner_text())
        log_day = (date.today() - timedelta(days=1)).strftime('%b ') + str((date.today() - timedelta(days=1)).day)
        self.assertNotIn(log_day, sam.locator('ol.history li.sent .day').inner_text(), 'the sent day comes from sent_at, not the tool\'s UTC log line')
        with self.database() as db:
            db.execute('insert into portal_removal (person_slug, site_key, site_name, route, state, found_on, found_search, listing_url, sends, sent_on, recheck_on, '
                       'tried_on, gone_on, gone_search, last_search, detail, created) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?, datetime(?))',
                       (self.maria_slug, 'spokeo', 'Spokeo', 'letter', 'sent', date.today().isoformat(), '', '', 1, date.today().isoformat(),
                        (date.today() + timedelta(days=9)).isoformat(), '', '', '', 'now'))
        sam.goto(self.sim.base + self.path('company/listing/spokeo/'))
        listing = sam.inner_text('ol.history')
        self.assertIn('Next search', listing)
        self.assertNotIn('The deadline', listing)

    def test_activity_reads_as_days_and_forms_text_sits_on_paper(self):
        """Intent (the approved plan, piece 2, and the captain's complaint that the site reads like computer text): Activity is a
        day-by-day timeline with an icon per line, and the form text to paste is shown on paper, not in a code box."""
        sam = self.sign_in('sam.rivera@example.com')
        sam.goto(self.sim.base + '/activity/')
        self.assertGreaterEqual(sam.locator('section.day').count(), 1)
        self.assertGreaterEqual(sam.locator('ol.feed .fi svg').count(), 1)
        self.assertRegex(sam.inner_text('section.day h2'), r'^(Today · |Yesterday · )?\w+day, \w+ \d+$')
        self.write_state(request('r5', 'b-form', 'form', via='form'))
        sam.goto(self.sim.base + self.path('forms/'))
        self.assertEqual(sam.locator('pre').count(), 0)
        self.assertEqual(sam.locator('details.paste .paper').count(), 1)
        self.assertEqual(sam.evaluate("() => getComputedStyle(document.querySelector('details.paste .paper')).fontFamily.includes('Georgia')"), True)

    def test_a_company_name_opens_its_card_on_hover_and_on_keyboard_focus_on_every_page_that_names_one(self):
        sam = self.sign_in('sam.rivera@example.com')
        self.write_state(request('r1', 'ca-1001', 'sent', 0), request('r2', 'b-form', 'form', via='form'))
        job = self.make_job('done', 3)
        self.finish_job(job, 'done')
        pages = ['/jobs/%d/' % job, self.path('history/'), self.path('forms/')]
        for address in pages:
            sam.goto(self.sim.base + address)
            self.assertGreater(sam.locator('.co-name').count(), 0, address + ' names no company: ' + sam.inner_text('.body')[:400])
            card = sam.locator('.co-card').first
            self.assertFalse(card.is_visible(), address + ': the card starts closed')
            sam.locator('.co-name').first.hover()
            self.assertTrue(card.is_visible(), address + ': hover opens the card')
            sam.mouse.move(0, 0)
            self.assertFalse(card.is_visible())
            sam.locator('.co-name').first.focus()
            self.assertTrue(card.is_visible(), address + ': keyboard focus opens the card')
        sam.goto(self.sim.base + pages[0])
        sam.locator('.co-name:has-text("Swarm Holdings")').hover()
        card = sam.locator('.co:has-text("Swarm Holdings") .co-card')
        text = card.inner_text()
        self.assertIn('Based in San Francisco, California', text)
        self.assertIn('Collects account logins.', text)
        self.assertIn('Shared data in the past year with makers of generative AI.', text)
        self.assertIn('In 2024 it got 18 deletion requests: 18 done in full, 0 in part, 0 denied. It took a median of 15 days.', text)
        self.assertEqual(card.locator('a').evaluate_all('(links) => links.map(a => a.href)'), ['https://www.theswarm.com/', 'https://www.theswarm.com/privacy'])
