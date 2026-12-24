"""Stop and delete beside the two launchd jobs: the weekly run and the monthly people-search pass.

Intent: a defect. Both jobs run outside the family site's Job rows, so Stop and delete could remove a household while
either was working for it, and each worked from what it had read when it began: the weekly run ran the letters tool
for people already deleted, and the tool wrote their state.json back into a new folder; the pass wrote their config
and counted them again. Now each job skips or waits for a household while its stop removes it, and a stop is refused
while either job works for that household.

Each job is started here as launchd starts it, with `family.py run` or `family.py people-search run` in a process of
its own and its output appended to the two log files its launchd job names. The site's stop is stood in by
holds.stopping, the call it makes, followed by the removals it makes, the lines naming the people in those logs among
them. The letters tool is the site's stand-in (family_site/standins/letters.py) and the people-search tool the stand-in
from test_family_people_search; each can be held in one person's turn. Made-up people only.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import tests.test_family_support as support
from family import holds, household, job_logs, ps_install, ps_run
from tests.test_family_people_search import AIDR, BROKERS, JOURNALS, NODE, STATES, WATCHER

STAND_IN_LETTERS = support.ROOT / 'family_site' / 'standins' / 'letters.py'
SKIPPED_GONE = 'Skipped one person who is no longer in the household record.'
# Waits on a file named after this person's folder before the stand-in tool's own run, like the letters stand-in.
AIDR_HOLD = """{
const fs = require('fs'), path = require('path');
const hold = process.env.STAND_IN_HOLD, name = path.basename(process.env.AIDR_HOME);
if (hold && fs.existsSync(path.join(hold, name))) {
  fs.writeFileSync(path.join(hold, name + '.waiting'), '');
  while (fs.existsSync(path.join(hold, name))) Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 100);
}
}
"""


class Jobs(unittest.TestCase):
    """The operator Avery, Dana's household (Dana and her relative Ben, who signed) and Priya's, in that order."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.hold = self.root / 'hold'
        self.hold.mkdir()
        self.env = {'FAMILY_DATA_HOME': str(self.root / 'home'), 'FAMILY_UPSTREAM_SCRIPT': str(STAND_IN_LETTERS),
                    'STAND_IN_HOLD': str(self.hold), 'FAMILY_KEYSTORE_FILE': str(self.root / 'keys.json'),
                    'FAMILY_NOTIFIER': '/usr/bin/true'}
        patch = mock.patch.dict(os.environ, self.env)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop('FDB_HOME', None)
        data, file = household.load()
        self.avery = self.add(data, 'Avery Example', you=True, zip_code='94105')
        self.dana = self.add(data, 'Dana Cole', own=True, zip_code='78701')
        self.ben = self.add(data, 'Ben Cole', sender=self.dana, zip_code='78702')
        self.ben.update(added_by=self.dana['slug'], signed_on='2026-12-01')
        self.priya = self.add(data, 'Priya Nair', own=True, zip_code='97201')
        household.save(data, file)

    def add(self, data, name, you=False, own=False, sender=None, **extra):
        first = name.split()[0].lower()
        mailbox = '' if sender else first + '.letters' + support.GMAIL
        return household.add_or_edit(data, name=name, emails=[first + '@example.com'], city='Austin', state='Texas',
                                     mailbox=mailbox, you=you, own=own, sender=sender, child=False, guardian='', **extra)

    def start(self, *command):
        """A job as launchd starts it: the command in a process of its own, its output appended to the job's two logs."""
        printed, problems = job_logs.WEEKLY if command[0] == 'run' else job_logs.PEOPLE_SEARCH
        job_logs.folder().mkdir(parents=True, exist_ok=True)
        out, err = open(str(job_logs.folder() / printed), 'a'), open(str(job_logs.folder() / problems), 'a')
        self.addCleanup(out.close)
        self.addCleanup(err.close)
        job = subprocess.Popen([sys.executable, str(support.ROOT / 'family.py'), *command], cwd=str(support.ROOT),
                               env=dict(os.environ), stdout=out, stderr=err)
        self.addCleanup(lambda: job.poll() is None and job.kill())
        return job

    def printed(self):
        """Everything in both jobs' logs."""
        files = [job_logs.folder() / name for name in job_logs.WEEKLY + job_logs.PEOPLE_SEARCH]
        return ''.join(file.read_text(encoding='utf-8') for file in files if file.exists())

    def assert_names_none_of(self, printed, *people):
        for person in people:
            self.assertNotIn(person['name'], printed)
            self.assertNotIn(person['slug'], printed)

    def until(self, done, job, what, seconds=60):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if done():
                return
            if job.poll() is not None:
                self.fail('The job ended before ' + what + '. It printed:\n' + self.printed())
            time.sleep(0.1)
        self.fail('The job never reached ' + what + '. It printed:\n' + self.printed())

    def hold_turn(self, person):
        (self.hold / person['slug']).write_text('')

    def held_in_turn(self, person):
        return (self.hold / (person['slug'] + '.waiting')).exists()

    def let_go(self, person):
        (self.hold / person['slug']).unlink()

    def remove_household(self, *people):
        """What Stop and delete removes of these people: their entries in the household record, their folders and the
        lines naming them in the jobs' logs."""
        slugs = {person['slug'] for person in people}
        with household.edit() as data:
            data['people'] = [person for person in data['people'] if person['slug'] not in slugs]
        for person in people:
            for folder in (Path(person['home']), ps_install.person_home_path(person['slug'])):
                if folder.exists():
                    shutil.rmtree(folder)
        self.assertEqual(job_logs.forget(people), [])

    def finished(self, job):
        self.assertIsNotNone(job.wait(timeout=120))
        return self.printed()


class WeeklyRunTests(Jobs):
    def weekly_runs(self, person):
        """How many weekly turns the letters tool recorded in this person's folder, or None when it has no state."""
        state = Path(person['home']) / 'state.json'
        return json.loads(state.read_text())['weekly_runs'] if state.exists() else None

    def test_a_weekly_run_waits_for_a_stop_and_then_skips_the_household_it_removed(self):
        with holds.stopping(self.dana['slug']):
            job = self.start('run')
            self.until(lambda: holds.WAITING in self.printed(), job, 'Dana Cole\'s household')
            self.assertIsNone(job.poll())
            self.assertEqual(self.weekly_runs(self.avery), 1)
            self.assertIsNone(self.weekly_runs(self.dana))
            self.remove_household(self.dana, self.ben)
        printed = self.finished(job)
        self.assertEqual(printed.count(SKIPPED_GONE), 2, printed)
        self.assertNotIn('Dana Cole', printed)
        self.assertNotIn('Ben Cole', printed)
        self.assertFalse(Path(self.dana['home']).exists())
        self.assertFalse(Path(self.ben['home']).exists())
        self.assertEqual(self.weekly_runs(self.priya), 1)
        # No file is left named after the deleted household.
        self.assertEqual(sorted(path.name for path in (self.root / 'home' / 'holds').iterdir()),
                         sorted([self.avery['slug'] + '.lock', self.priya['slug'] + '.lock']))

    def test_the_weekly_run_holds_a_household_only_while_it_works_for_one_of_its_people(self):
        self.hold_turn(self.ben)
        job = self.start('run')
        self.until(lambda: self.held_in_turn(self.ben), job, 'Ben Cole\'s turn')
        with self.assertRaises(holds.Busy):
            with holds.stopping(self.dana['slug']):
                self.fail('the stop ran while the letters tool worked for Ben Cole')
        self.assertTrue(holds.busy(self.dana['slug']))
        self.assertFalse(holds.busy(self.avery['slug']), 'Avery\'s turn is over')
        self.assertFalse(holds.busy(self.priya['slug']), 'Priya\'s turn has not begun')
        self.let_go(self.ben)
        self.finished(job)
        self.assertEqual(self.weekly_runs(self.ben), 1)
        with holds.stopping(self.dana['slug']):
            pass

    def test_a_household_stopped_while_the_run_works_for_another_is_left_out_of_the_runs_log(self):
        # Intent (this task's goal): after Stop and delete, the Monday run's logs no longer name the deleted people. The
        # run skips Ruth, who has not signed. A skip line printed from the record the run read as it began, or left in
        # its buffer while it works for Avery, reaches the log after the stop has cleaned it.
        data, file = household.load()
        ruth = self.add(data, 'Ruth Cole', sender=self.dana, zip_code='78703')
        ruth.update(added_by=self.dana['slug'])
        household.save(data, file)
        self.hold_turn(self.avery)
        job = self.start('run')
        self.until(lambda: self.held_in_turn(self.avery), job, 'Avery Example\'s turn')
        with holds.stopping(self.dana['slug']):
            self.remove_household(self.dana, self.ben, ruth)
        self.let_go(self.avery)
        printed = self.finished(job)
        self.assert_names_none_of(printed, self.dana, self.ben, ruth)
        self.assertIn('Running for Avery Example.', printed)
        self.assertIn('Running for Priya Nair.', printed)


@unittest.skipUnless(NODE, 'node is needed for the stand-in people-search tool')
class PeopleSearchPassTests(Jobs):
    def setUp(self):
        super().setUp()
        app = ps_install.app_dir()
        (app / 'bin').mkdir(parents=True)
        (app / 'watcher.js').write_text(WATCHER)
        (app / 'brokers.js').write_text(BROKERS)
        (app / 'bin' / 'aidr.js').write_text('')
        (app / 'LICENSE').write_text('MIT License\n')
        ps_install.marker().write_text(json.dumps({'version': ps_install.VERSION, 'node': NODE}))
        aidr = self.root / 'aidr.js'
        aidr.write_text(AIDR_HOLD + AIDR)
        fixtures = self.root / 'fixtures'
        fixtures.mkdir()
        os.environ.update(FAMILY_AIDR_SCRIPT=str(aidr), STAND_IN_LOG=str(self.root / 'calls.log'), STAND_IN_FIXTURES=str(fixtures))
        # The monthly job runs without --first, once the operator has run the first pass at the terminal.
        ps_run.save_results({'first_run_on': '2026-12-01', 'first_submit_on': '2026-12-01', 'last_run_on': '2026-12-01',
                             'people': {}, 'failed_steps': []})

    def tool_leaves(self, person, state, journal):
        """What the stand-in tool's run leaves in this person's people-search folder."""
        fixtures = Path(os.environ['STAND_IN_FIXTURES'])
        (fixtures / (person['slug'] + '.state.json')).write_text(json.dumps(state))
        (fixtures / (person['slug'] + '.journal.jsonl')).write_text(''.join(json.dumps(line) + '\n' for line in journal))

    def asked(self):
        """The people the stand-in tool ran for, in order."""
        file = self.root / 'calls.log'
        lines = file.read_text().splitlines() if file.exists() else []
        return [call['person'] for call in map(json.loads, lines) if call['file'] == 'aidr']

    def test_the_pass_waits_for_a_stop_and_gives_the_removed_household_no_config_run_or_count(self):
        with holds.stopping(self.dana['slug']):
            job = self.start('people-search', 'run')
            self.until(lambda: holds.WAITING in self.printed(), job, 'Dana Cole\'s household')
            self.assertIsNone(job.poll())
            self.assertEqual(self.asked(), ['Avery Example'])
            self.assertFalse((ps_install.person_home_path(self.dana['slug']) / 'config.json.enc').exists())
            self.remove_household(self.dana, self.ben)
        self.finished(job)
        self.assertEqual(self.asked(), ['Avery Example', 'Priya Nair'])
        self.assertFalse(ps_install.person_home_path(self.dana['slug']).exists())
        self.assertFalse(ps_install.person_home_path(self.ben['slug']).exists())
        self.assertEqual(sorted(ps_run.load_results()['people']), sorted([self.avery['slug'], self.priya['slug']]))

    def test_the_pass_holds_each_household_from_its_first_turn_until_the_results_are_saved(self):
        self.hold_turn(self.ben)
        self.hold_turn(self.priya)
        job = self.start('people-search', 'run')
        self.until(lambda: self.held_in_turn(self.ben), job, 'Ben Cole\'s turn')
        self.assertTrue(holds.busy(self.dana['slug']))
        self.assertFalse(holds.busy(self.priya['slug']), 'the pass has not reached Priya')
        self.let_go(self.ben)
        self.until(lambda: self.held_in_turn(self.priya), job, 'Priya Nair\'s turn')
        # Dana's household has had its turns, but the results that count its people are not saved yet.
        with self.assertRaises(holds.Busy):
            with holds.stopping(self.dana['slug']):
                self.fail('the stop ran before the pass saved the results that count Dana and Ben')
        self.let_go(self.priya)
        self.finished(job)
        self.assertEqual(sorted(ps_run.load_results()['people']),
                         sorted(person['slug'] for person in (self.avery, self.dana, self.ben, self.priya)))
        with holds.stopping(self.dana['slug']):
            pass

    def test_a_household_stopped_before_the_pass_reaches_it_is_left_out_of_the_pass_log(self):
        # Intent (this task's goal): after Stop and delete, the pass's logs no longer name the deleted people. The pass
        # opened with a line naming everyone in the record, and the stop came while it worked for Avery, before it
        # held Dana's household. That line reached the log only as the pass ended, after the stop.
        self.hold_turn(self.avery)
        job = self.start('people-search', 'run')
        self.until(lambda: self.held_in_turn(self.avery), job, 'Avery Example\'s turn')
        with holds.stopping(self.dana['slug']):
            self.remove_household(self.dana, self.ben)
        self.let_go(self.avery)
        printed = self.finished(job)
        self.assert_names_none_of(printed, self.dana, self.ben)
        self.assertIn('Avery Example: found', printed)
        self.assertIn('Priya Nair: found', printed)

    @unittest.skipIf(os.name == 'nt', 'the pass notifies through macOS, and the stand-in notifier is a shell script')
    def test_a_household_stopped_as_soon_as_the_pass_lets_it_go_is_left_out_of_the_pass_log(self):
        # Intent (this task's goal), as above. The pass printed each person's counts after letting the households go,
        # and the stop came while its notification that Avery's results need a person was still showing, before it ended.
        self.tool_leaves(self.avery, STATES['avery-example'], JOURNALS['avery-example'])
        notifier = self.root / 'notify.sh'
        notifier.write_text('#!/bin/sh\ntouch "$STAND_IN_HOLD/notify.waiting"\n'
                            'while [ -e "$STAND_IN_HOLD/notify" ]; do sleep 0.1; done\n')
        notifier.chmod(0o755)
        os.environ['FAMILY_NOTIFIER'] = str(notifier)
        (self.hold / 'notify').write_text('')
        job = self.start('people-search', 'run')
        self.until(lambda: (self.hold / 'notify.waiting').exists(), job, 'its notification')
        with holds.stopping(self.dana['slug']):
            self.remove_household(self.dana, self.ben)
        (self.hold / 'notify').unlink()
        printed = self.finished(job)
        self.assert_names_none_of(printed, self.dana, self.ben)
        self.assertIn('Avery Example: found 2, submitted 2, confirmed 1, needs you 1.', printed)


if __name__ == '__main__':
    unittest.main()
