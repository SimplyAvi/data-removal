"""A household's Stop and delete that lands while the monthly people-search pass saves its results keeps that pass's
new counts for every household that stays, walked in a real browser against the live site.

Intent: a defect. The pass and Stop and delete each read people-search/results.json, changed it and wrote it back, with
no lock between them. A stop for a household the pass had skipped could read the file just before the pass saved and
write it just after, which put the previous pass's counts back for every other household until the next month's pass.

The pass is started as launchd starts it, in a process of its own, with the stand-in people-search tool from
tests/test_family_people_search.py held in its last person's turn. The stop's moment between reading the results and
writing them is made to last: just before the member presses the button, results.json becomes a named pipe holding
the file as it was, so the stop's read waits until the test hands that over. Made-up people only.
"""

import errno
import json
import os
import time
import unittest

from family import holds, household, job_logs, ps_run
from tests.test_family_people_search import AIDR, JOURNALS, STATES
from tests.test_family_stop_during_runs import AIDR_HOLD

from .test_stop_clears_job_logs_journey import PassJourney

NAIRS = ('Priya Nair', 'Anil Nair', 'Meera Nair')
STOPPED = 'Every request is stopped and your household\'s records are deleted.'


class StopWhileThePassSaves(PassJourney):
    def setUp(self):
        super().setUp()
        data = household.load()[0]
        self.sam = household.find(data, 'Sam Rivera')
        self.ruth = household.find(data, 'Ruth Cole')
        self.nairs = {household.find(data, name)['slug'] for name in NAIRS}
        # December's pass counted everyone. Priya's household has withdrawn its permissions since, as the person page's
        # withdraw button records it, so this month's pass skips that household and never holds it.
        december = {'found': 1, 'submitted': 0, 'confirmed': 0, 'needs_you': 1, 'needs_sites': ['Radaris']}
        ps_run.save_results({'first_run_on': '2026-12-01', 'first_submit_on': '2026-12-01', 'last_run_on': '2026-12-01',
                             'people': {person['slug']: december for person in data['people']}, 'failed_steps': []})
        with household.edit() as data:
            for person in data['people']:
                if person['slug'] in self.nairs:
                    person['withdrawn'] = '2026-12-10'
                    if not household.runs_alone(person):
                        person['signed_on'] = None
        # This month the tool finds Sam on two sites, as it found Avery in the stand-in tool's own tests.
        fixtures = self.out / 'fixtures'
        (fixtures / (self.sam['slug'] + '.state.json')).write_text(json.dumps(STATES['avery-example']))
        journal = [dict(line, person='Sam Rivera') if 'person' in line else line for line in JOURNALS['avery-example']]
        (fixtures / (self.sam['slug'] + '.journal.jsonl')).write_text(''.join(json.dumps(line) + '\n' for line in journal))
        (self.out / 'aidr.js').write_text(AIDR_HOLD + AIDR)
        self.hold = self.out / 'hold'
        self.hold.mkdir()

    def until(self, done, what, seconds=60):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if done():
                return
            time.sleep(0.1)
        self.fail('Never reached ' + what + '. The logs:\n' + json.dumps(self.logs(), indent=1))

    def results_as_a_pipe(self):
        """results.json becomes a named pipe; returns the file as it was, which the pipe's first reader gets."""
        results = ps_run.results_file()
        before = results.read_bytes()
        pipe = results.with_name('results.pipe')
        os.mkfifo(str(pipe), 0o600)
        os.replace(str(pipe), str(results))
        return before

    def write_end_once_read(self, what):
        """The pipe's write end, opened as soon as something has opened results.json to read it."""
        opened = []

        def reader_waits():
            try:
                opened.append(os.open(str(ps_run.results_file()), os.O_WRONLY | os.O_NONBLOCK))
            except OSError as problem:
                if problem.errno != errno.ENXIO:
                    raise
            return bool(opened)
        self.until(reader_waits, what)
        os.set_blocking(opened[0], True)
        handle = os.fdopen(opened[0], 'wb')
        # Closing hands the reader an end of file, so a stop still waiting on the pipe ends whatever the test did.
        self.addCleanup(handle.close)
        return handle

    def test_a_stop_while_the_pass_saves_keeps_this_passes_counts_for_the_households_that_stay(self):
        (self.hold / self.ruth['slug']).write_text('')
        job = self.start(['people-search', 'run'], job_logs.PEOPLE_SEARCH, STAND_IN_HOLD=str(self.hold), **self.pass_tool())
        self.until(lambda: (self.hold / (self.ruth['slug'] + '.waiting')).exists() or job.poll() is not None,
                   'Ruth Cole\'s turn, the pass\'s last')
        self.assertIsNone(job.poll(), self.logs())

        priya = self.sign_in('priya.nair@proton.example')
        priya.click('nav.side >> text=Stop and delete')
        priya.check('input[name=confirm]')
        before = self.results_as_a_pipe()
        priya.click('button:has-text("Stop and delete everything")', no_wait_after=True)
        # The stop has read nothing yet: the results reach it only once the pass has had its chance to save.
        reading = self.write_end_once_read('the stop reading the saved results')
        (self.hold / self.ruth['slug']).unlink()
        self.until(lambda: job.poll() is not None or holds.WAITING in self.logs().get('people-search.log', ''),
                   'the pass saving its results, or waiting to')
        reading.write(before)
        reading.close()
        priya.wait_for_selector('text=' + STOPPED)
        self.assertEqual(job.wait(timeout=120), 0, self.logs())

        sam = self.sign_in('sam.rivera@example.com')
        sam.goto(self.sim.base + '/people/' + self.sam['slug'] + '/')
        card = sam.locator('.card', has=sam.locator('h3', has_text='People-search sites'))
        self.assertNotIn('Last pass 2026-12-01.', card.inner_text())
        # Found on Radaris and Whitepages, both submitted, Whitepages confirmed by email, BeenVerified's CAPTCHA unsolved.
        self.assertEqual(card.locator('td').all_inner_texts(), ['2', '2', '1', '1'])
        self.assertIn('Needs you: BeenVerified.', card.inner_text())
        self.assertEqual(self.nairs & set(ps_run.load_results()['people']), set())


if __name__ == '__main__':
    unittest.main()
