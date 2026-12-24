"""Two members use Stop and delete while the Monday run is going, walked in a real browser against the live site.

Intent: a defect. The Monday `family.py run` is a launchd job outside the site's Job rows. Stop and delete went ahead
while it worked for the household, and the run went on from the household record it read when it began: it ran the
letters tool for people already deleted, and the tool wrote their state.json back into a new folder. Now a household
the run has not reached can be stopped and the run then skips it, and a household the run is working for cannot be
stopped until the run is done with it.

The run is started as launchd starts it, from its own process. The letters tool is the site's stand-in
(family_site/standins/letters.py), which reads a person's state when it starts, writes it when it ends, and can be held
in one person's turn. Made-up people only.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

from family import household

from .journey import Journey

ROOT = Path(__file__).resolve().parents[2]
STOPPED = 'Every request is stopped and your household\'s records are deleted.'


class StopDuringTheMondayRun(Journey):
    def setUp(self):
        super().setUp()
        data = household.load()[0]
        self.people = {name: household.find(data, name) for name in
                       ('Sam Rivera', 'Dana Cole', 'Ben Cole', 'Ruth Cole', 'Priya Nair', 'Anil Nair', 'Meera Nair')}
        self.hold = self.out / 'hold'
        self.hold.mkdir()
        self.printed = self.out / 'weekly.log'

    def monday(self):
        """What launchd does each Monday: start `family.py run` in its own process, its output to the job's log."""
        # Unbuffered, so its log can be read while a turn is held.
        env = dict(os.environ, FAMILY_UPSTREAM_SCRIPT=str(ROOT / 'family_site' / 'standins' / 'letters.py'), STAND_IN_HOLD=str(self.hold),
                   PYTHONUNBUFFERED='1')
        env.pop('FDB_HOME', None)
        log = open(str(self.printed), 'w')
        self.addCleanup(log.close)
        run = subprocess.Popen([sys.executable, str(ROOT / 'family.py'), 'run'], cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT)
        self.addCleanup(lambda: run.poll() is None and run.kill())
        return run

    def hold_turn(self, name):
        (self.hold / Path(self.people[name]['home']).name).write_text('')

    def in_turn(self, run, name):
        waiting = self.hold / (Path(self.people[name]['home']).name + '.waiting')
        deadline = time.monotonic() + 120
        while not waiting.exists():
            if run.poll() is not None or time.monotonic() > deadline:
                self.fail('The Monday run never reached ' + name + '. It printed:\n' + self.printed.read_text())
            time.sleep(0.1)

    def let_go(self, name):
        (self.hold / Path(self.people[name]['home']).name).unlink()

    def stop_and_delete(self, page):
        page.click('nav.side >> text=Stop and delete')
        page.check('input[name=confirm]')
        page.click('button:has-text("Stop and delete everything")')
        page.wait_for_selector('text=' + STOPPED)

    def test_a_household_the_run_has_not_reached_is_skipped_and_one_it_is_working_for_waits(self):
        self.hold_turn('Sam Rivera')
        self.hold_turn('Priya Nair')
        run = self.monday()
        self.in_turn(run, 'Sam Rivera')

        # The run is in Sam's turn, so Dana's household can stop.
        dana = self.sign_in('dana.cole@aol.example')
        self.stop_and_delete(dana)
        self.let_go('Sam Rivera')
        self.in_turn(run, 'Priya Nair')
        printed = self.printed.read_text()
        for name in ('Dana Cole', 'Ben Cole', 'Ruth Cole'):
            self.assertNotIn('Running for ' + name, printed)
            self.assertFalse(Path(self.people[name]['home']).exists(), name + '\'s folder came back')
        self.assertIn('Running for Leo Rivera', printed)

        # The run is in Priya's own turn: her page says so and offers no button until the run is done with them.
        priya = self.sign_in('priya.nair@proton.example')
        priya.click('nav.side >> text=Stop and delete')
        going = priya.locator('.callout:has-text("A run is going")')
        self.assertEqual(going.count(), 1)
        self.assertIn('has not finished', going.inner_text())
        self.assertEqual(priya.locator('button:has-text("Stop and delete everything")').count(), 0)
        self.let_go('Priya Nair')
        self.assertEqual(run.wait(timeout=300), 0, self.printed.read_text())
        printed = self.printed.read_text()
        for name in ('Priya Nair', 'Anil Nair', 'Meera Nair'):
            self.assertIn('Running for ' + name, printed)
        priya.reload()
        self.assertEqual(priya.locator('.callout:has-text("A run is going")').count(), 0)
        self.stop_and_delete(priya)
        names = [person['name'] for person in household.load()[0]['people']]
        for name in ('Priya Nair', 'Anil Nair', 'Meera Nair'):
            self.assertNotIn(name, names)
            self.assertFalse(Path(self.people[name]['home']).exists(), name)
