"""After a household's Stop and delete, the Monday run's and the people-search pass's logs no longer name its people,
walked in a real browser against the live site.

Intent: this task's goal. launchd appends every Monday run and every monthly people-search pass to the same log files
in the household folder, and both print people's names there. Stop and delete left those lines, so a deleted person's
name stayed for good, and the administrator's home page, which shows the end of the Monday run's log once every
household shares its details, then showed a household that had never shared and was already deleted.

Both jobs are started as launchd starts them, in processes of their own, with their output appended to the files their
launchd jobs name. The letters tool is the site's stand-in (family_site/standins/letters.py) and the people-search tool
the stand-in from tests/test_family_people_search.py. Made-up people only.
"""

import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

from family import household, job_logs, ps_install, ps_run
from tests.test_family_people_search import AIDR, BROKERS, NODE, WATCHER

from .journey import Journey

ROOT = Path(__file__).resolve().parents[2]
COLES = ('Dana Cole', 'Ben Cole', 'Ruth Cole')


@unittest.skipUnless(NODE, 'node is needed for the stand-in people-search tool')
class PassJourney(Journey):
    """The simulation's households with the stand-in people-search tool installed and its first pass behind them."""

    def setUp(self):
        super().setUp()
        # The pass needs a ZIP for everyone who may run. Made-up ZIPs in each person's city.
        zips = {'Springfield': '62701', 'Austin': '78701', 'Portland': '97201', 'Sampleville': '94105'}
        with household.edit() as data:
            for person in data['people']:
                person.setdefault('zip', zips[person['city']])
        app = ps_install.app_dir()
        (app / 'bin').mkdir(parents=True)
        (app / 'watcher.js').write_text(WATCHER)
        (app / 'brokers.js').write_text(BROKERS)
        (app / 'bin' / 'aidr.js').write_text('')
        (app / 'LICENSE').write_text('MIT License\n')
        ps_install.marker().write_text(json.dumps({'version': ps_install.VERSION, 'node': NODE}))
        (self.out / 'aidr.js').write_text(AIDR)
        (self.out / 'fixtures').mkdir()
        # The monthly job runs once the operator has run the first pass at the terminal.
        ps_run.save_results({'first_run_on': '2026-12-01', 'first_submit_on': '2026-12-01', 'last_run_on': '2026-12-01',
                             'people': {}, 'failed_steps': []})

    def start(self, command, files, **extra):
        """A job as launchd starts it: in a process of its own, its output appended to the two files its job names."""
        env = dict(os.environ, FAMILY_UPSTREAM_SCRIPT=str(ROOT / 'family_site' / 'standins' / 'letters.py'),
                   FAMILY_SITE_PORT=self.sim.base.rsplit(':', 1)[1], **extra)
        env.pop('FDB_HOME', None)
        job_logs.folder().mkdir(parents=True, exist_ok=True)
        printed, problems = files
        out, err = open(str(job_logs.folder() / printed), 'a'), open(str(job_logs.folder() / problems), 'a')
        self.addCleanup(out.close)
        self.addCleanup(err.close)
        job = subprocess.Popen([sys.executable, str(ROOT / 'family.py'), *command], cwd=str(ROOT), env=env,
                               stdout=out, stderr=err)
        self.addCleanup(lambda: job.poll() is None and job.kill())
        return job

    def launchd(self, command, files, **extra):
        """The job as launchd runs it, to its end."""
        self.assertEqual(self.start(command, files, **extra).wait(timeout=300), 0, self.logs())

    def pass_tool(self):
        """What the pass's job is given to reach the stand-in people-search tool."""
        return {'FAMILY_AIDR_SCRIPT': str(self.out / 'aidr.js'), 'STAND_IN_LOG': str(self.out / 'calls.log'),
                'STAND_IN_FIXTURES': str(self.out / 'fixtures'), 'FAMILY_KEYSTORE_FILE': str(self.out / 'keys.json')}

    def logs(self):
        return {name: (job_logs.folder() / name).read_text() for name in job_logs.WEEKLY + job_logs.PEOPLE_SEARCH
                if (job_logs.folder() / name).exists()}

    def stop(self, page):
        """The signed-in member stops their household from the side menu."""
        page.click('nav.side >> text=Stop and delete')
        page.check('input[name=confirm]')
        page.click('button:has-text("Stop and delete everything")')
        page.wait_for_selector('text=Every request is stopped and your household\'s records are deleted.')

    def fix_name(self, page, person, name):
        """The person's Fix details page, with only the full legal name changed."""
        self.fix_detail(page, person, 'name', name)

    def fix_detail(self, page, person, field, value):
        """The person's Fix details page, with only the one field changed."""
        page.goto(self.sim.base + '/people/' + person['slug'] + '/edit/')
        page.fill('input[name=' + field + ']', value)
        page.click('button:has-text("Save")')
        page.wait_for_selector('text=Saved.')
        # Someone whose first letters went has the change saved in the letters tool too, on a job page.
        if '/jobs/' in page.url:
            self.wait_for(page, 'Finished.')

    def sign_again(self, address, name, before):
        """The relative opens the approval link mailed after the name change and signs under the new name."""
        link = re.search(r'/approve/[\w-]+/', self.sim.mail.mail_to(address, before)[-1]['body']).group(0)
        page = self.chrome.new_page()
        page.goto(self.sim.base + link)
        before = len(self.sim.mail.messages)
        page.click('button:has-text("Mail me a 6-digit code")')
        page.wait_for_selector('input[name=code]')
        page.fill('input[name=code]', self.sim.code_from(address, before))
        page.fill('input[name=typed_name]', name)
        page.check('input[name=agree]')
        page.click('button:has-text("Sign")')
        page.wait_for_selector('text=Thank you')


class StopClearsTheJobLogs(PassJourney):
    def setUp(self):
        super().setUp()
        data = household.load()[0]
        self.coles = [household.find(data, name) for name in COLES]

    def names_a_cole(self, text):
        return [person['name'] for person in self.coles if person['name'] in text or person['slug'] in text]

    def what_it_printed(self, page):
        page.goto(self.sim.base + '/')
        page.locator('#weekly-run details summary').click()
        return page.locator('#weekly-run details').inner_text()

    def operator_with_the_weekly_run_on(self):
        """The administrator, signed in, once they have turned the weekly run on."""
        # Sam's and Priya's households let the administrator open their details; Dana's does not.
        for address in ('sam.rivera@example.com', 'priya.nair@proton.example'):
            member = self.sign_in(address)
            member.goto(self.sim.base + '/team/')
            member.check('input[name=share]')
            member.click('form:has(input[name=share]) button')
            member.wait_for_selector('text=Saved.')
        operator = self.sign_in('avery.letters@example.com')
        operator.click('#weekly-run button:has-text("Turn on the weekly run")')
        operator.wait_for_selector('text=The weekly run is on.')
        return operator

    def test_after_a_stop_the_logs_and_the_home_page_name_nobody_of_the_household(self):
        operator = self.operator_with_the_weekly_run_on()

        # A Monday, and the 1st of a month.
        self.launchd(['run'], job_logs.WEEKLY)
        self.launchd(['people-search', 'run'], job_logs.PEOPLE_SEARCH, **self.pass_tool())
        logs = self.logs()
        self.assertEqual(self.names_a_cole(logs['weekly.log']), list(COLES))
        self.assertEqual(self.names_a_cole(logs['people-search.log']), list(COLES))
        # Dana's household has not shared, so the home page does not show what the run printed.
        operator.goto(self.sim.base + '/')
        self.assertIn('hidden until every household shares', operator.locator('#weekly-run').inner_text())

        dana = self.sign_in('dana.cole@aol.example')
        self.stop(dana)

        # Every household left shares, so the administrator reads what the run printed: nobody of Dana's household.
        printed = self.what_it_printed(operator)
        self.assertEqual(self.names_a_cole(printed), [])
        for name in ('Avery Example', 'Sam Rivera', 'Maria Rivera', 'Priya Nair', 'Meera Nair'):
            self.assertIn('Running for ' + name + '.', printed)
        for name, text in self.logs().items():
            self.assertEqual(self.names_a_cole(text), [], name)
        self.assertIn('Priya Nair: found 0, submitted 0, confirmed 0, needs you 0.', self.logs()['people-search.log'])

    def test_after_renames_and_a_stop_the_logs_name_nobody_of_the_household_by_a_name_they_had_before(self):
        # Intent: the goal that after Stop and delete the Monday run's and the people-search pass's logs hold
        # no line naming a deleted person by a name they had before a rename. The jobs print the name a person has on
        # the day of each run, and a rename keeps their folder, so the lines printed before it carry a name the
        # household record had stopped giving them. Dana renames herself (a member asks for herself, so nothing waits
        # for her) and Ben (a relative who signed, so he signs again under his new name) between two Mondays and two
        # passes, then stops her household.
        operator = self.operator_with_the_weekly_run_on()
        self.launchd(['run'], job_logs.WEEKLY)
        self.launchd(['people-search', 'run'], job_logs.PEOPLE_SEARCH, **self.pass_tool())

        dana_cole, ben_cole, _ruth = self.coles
        dana = self.sign_in('dana.cole@aol.example')
        self.fix_name(dana, dana_cole, 'Dana Marsh')
        before = len(self.sim.mail.messages)
        self.fix_name(dana, ben_cole, 'Benjamin Cole')
        self.sign_again('ben.cole@yahoo.example', 'Benjamin Cole', before)
        self.launchd(['run'], job_logs.WEEKLY)
        self.launchd(['people-search', 'run'], job_logs.PEOPLE_SEARCH, **self.pass_tool())
        every_name = COLES + ('Dana Marsh', 'Benjamin Cole')
        logs = self.logs()
        for name in every_name:
            self.assertIn('Running for ' + name + '.', logs['weekly.log'])
            self.assertIn('  ' + name + '.', logs['people-search.log'])

        self.stop(dana)
        named = every_name + tuple(person['slug'] for person in self.coles)
        printed = self.what_it_printed(operator)
        self.assertEqual([name for name in named if name in printed], [])
        for name in ('Avery Example', 'Sam Rivera', 'Maria Rivera', 'Priya Nair', 'Meera Nair'):
            self.assertIn('Running for ' + name + '.', printed)
        for file, text in self.logs().items():
            self.assertEqual([name for name in named if name in text], [], file)
        self.assertEqual(self.logs()['people-search.log'].count('Priya Nair: found 0, submitted 0, confirmed 0, needs you 0.'), 2)
