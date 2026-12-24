"""Forms, checklist, schedule and report.

Intent: the approved family-core spec. The form limits the permission to
deletion and opt-out for one year, revocable in writing, with a guardian
signing for a child and the 11 CCR 7063 wording. The checklist holds 17 free
steps and one priced option. The schedule is Mondays at 9 AM. The report
counts outcomes per person per quarter.
"""

import json
import os
import plistlib
import stat
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import tests.test_family_support as support
from family import checklist, form, household, report, schedule
from family.cli import main


def add(data, name, you=False, child=False, guardian=''):
    slug = name.split()[0].lower()
    return household.add_or_edit(
        data, name=name, emails=[slug + '@example.com'], city='Sampleville', state='California',
        mailbox=slug + '.privacy' + support.GMAIL, you=you, child=child, guardian=guardian)


class CommandTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        patch = mock.patch.dict(os.environ, {
            'FAMILY_DATA_HOME': str(self.root / 'home'),
            'FAMILY_LAUNCH_AGENTS': str(self.root / 'agents'),
        })
        patch.start()
        self.addCleanup(patch.stop)
        self.data, self.file = household.load()
        self.operator = add(self.data, 'Avery Example', you=True)
        self.child = add(self.data, 'Casey Example', child=True, guardian='Avery Example')
        household.save(self.data, self.file)

    def test_form_limits_the_permission_and_a_guardian_signs_for_a_child(self):
        text = form.render(self.child, self.operator)
        for words in ('deletion and opt-out of their personal information', 'data brokers and people-search sites',
                      'For that purpose only', 'One year', 'Revocable in writing', 'A parent or guardian signs',
                      'Parent or guardian signature', 'section 7063', 'shall not use a consumer’s personal information'):
            self.assertIn(words, text)
        self.assertNotIn('Signature of Casey Example', text)
        adult = form.render(self.operator, self.operator)
        self.assertIn('Signature of Avery Example', adult)

    def test_form_all_writes_one_private_file_per_person_and_a_combined_one(self):
        self.assertEqual(main(['form', '--all']), 0)
        names = sorted(path.name for path in (self.root / 'home' / 'forms').iterdir())
        self.assertEqual(names, ['all.html', 'avery-example.html', 'casey-example.html'])
        if os.name == 'posix':  # file modes are a POSIX thing
            mode = stat.S_IMODE((self.root / 'home' / 'forms' / 'avery-example.html').stat().st_mode)
            self.assertEqual(mode, 0o600)

    def test_checklist_has_seventeen_free_steps_and_a_priced_option(self):
        self.assertEqual(len(checklist.STEPS), 17)
        self.assertTrue(all(step['url'].startswith('https://') for step in checklist.STEPS))
        self.assertEqual(checklist.PAID['price'], '$8 per person for 10 years')

    def test_checklist_marks_a_step_done_per_person_only(self):
        self.assertEqual(main(['checklist', 'Casey Example', '--done', 'freeze-credit']), 0)
        data, _ = household.load()
        self.assertEqual(checklist.progress(household.find(data, 'Casey Example'))[0], 1)
        self.assertEqual(checklist.progress(household.find(data, 'Avery Example'))[0], 0)
        self.assertEqual(main(['checklist', 'Casey Example', '--undo', 'freeze-credit']), 0)
        data, _ = household.load()
        self.assertEqual(checklist.progress(household.find(data, 'Casey Example'))[0], 0)

    @unittest.skipIf(os.name == 'nt', 'the Monday run is a launchd job, and launchd is macOS only')
    def test_schedule_installs_a_monday_nine_am_job_and_removes_it(self):
        launchctl = self.root / 'launchctl'
        log = self.root / 'launchctl.log'
        launchctl.write_text('#!/bin/sh\necho "$@" >> "%s"\n' % log)
        launchctl.chmod(0o755)
        with mock.patch.dict(os.environ, {'FAMILY_LAUNCHCTL': str(launchctl)}):
            path = schedule.install()
            job = plistlib.loads(path.read_bytes())
            self.assertEqual(job['StartCalendarInterval'], {'Weekday': 1, 'Hour': 9, 'Minute': 0})
            self.assertEqual(job['ProgramArguments'][-1], 'run')
            self.assertIn('bootstrap', log.read_text())
            schedule.uninstall()
        self.assertFalse(path.exists())

    def test_report_counts_each_outcome_for_the_quarter(self):
        state = {'profile': {'name': 'Avery Example'}, 'requests': {
            'a': {'state': 'done', 'sent_at': 1}, 'b': {'state': 'no_record', 'sent_at': 1},
            'c': {'state': 'refused', 'sent_at': 1}, 'd': {'state': 'id_wall', 'sent_at': 1},
            'e': {'state': 'sent', 'sent_at': 1}, 'f': {'state': 'form'},
        }}
        Path(self.operator['home'], 'state.json').write_text(json.dumps(state), encoding='utf-8')
        self.assertEqual(report.outcomes(state), {
            'sent': 5, 'said_deleted': 1, 'no_record': 1, 'refused': 1, 'id_demanded': 1,
            'waiting': 1, 'forms_waiting': 1})
        self.assertEqual(report.quarter(date(2026, 12, 21)), (2026, 4))
        page = report.render(self.data, date(2026, 12, 21))
        self.assertIn('2026 Q4', page)
        self.assertIn('Casey Example', page)
        self.assertIn('Form waiting', page)


if __name__ == '__main__':
    unittest.main()
