"""After a household's Stop and delete, what the people-search passes left in the folder they once shared keeps nothing
filed under a name one of its people had before a rename, nor a record under their name stamped before they moved,
walked in a real browser against the live site.

Intent: this task's goal. Before each person had a people-search folder of their own, every pass ran from one shared
folder. The tool keyed each person's records in its state file by first and last name, stamped some with a fingerprint
of that name, the ZIP and the email, kept a copy of the file from before its last save, and named the people each run
was for in an audit report. The first pass after that change hands the records out and sets the state file aside; the
copy and the reports stay beside it. Stop and delete took a deleted person's records and reports out of those files by
the name they had on the day of the stop, so a rename after the hand-out left the ones under the earlier name for good.
It took a stamped record only when its stamp was the person's fingerprint on the day of the stop, so a move or a new
mailbox after the hand-out left their stamped records for good too.

The older passes' files are written in the shapes the pinned release writes (tool_files, and the fingerprint worked out
by hand in tests/test_family_people_search.py). The pass that hands them out is started as launchd starts it, with the
stand-in people-search tool, and the renames, the signature, the move and the stop are made on the site's pages in
Chrome. Made-up people only.
"""

import json

from family import household, job_logs, paths, ps_install, ps_state
from tests.test_family_people_search import tool_fingerprint

from . import tool_files
from .test_stop_clears_job_logs_journey import PassJourney


class StopClearsTheSharedSearchFolder(PassJourney):
    def stamp(self, name):
        """The fingerprint an older pass stamped on this person's records: their first and last name, ZIP and mailbox."""
        person = household.find(household.load()[0], name)
        return tool_fingerprint(name.split()[0], name.split()[-1], person['zip'], person['mailbox'])

    def leave_the_older_passes(self):
        """Write what the passes from before each person had a folder left in the shared one, and return its state file
        and the copy from before the last save. Their config listed the administrator first, so the bare "Radaris"
        record is the administrator's."""
        record = {
            'optOuts': {
                'Radaris': {'lastSuccess': '2026-12-01T15:01:00Z', 'fp': self.stamp('Avery Example')},
                'Spokeo|Dana Cole': {'lastSuccess': '2026-12-01T15:02:00Z'},
                'Spokeo|Ben Cole': {'lastSuccess': '2026-12-01T15:03:00Z', 'fp': self.stamp('Ben Cole')},
                'Spokeo|Maria Rivera': {'lastSuccess': '2026-12-01T15:04:00Z', 'fp': self.stamp('Maria Rivera')},
                'Spokeo|Priya Nair': {'lastSuccess': '2026-12-01T15:05:00Z'},
            },
            'scans': {
                'Spokeo|Dana Cole': {'outcome': 'found', 'at': '2026-12-01T15:00:30Z'},
                'Spokeo|Sam Rivera': {'outcome': 'found', 'at': '2026-12-01T15:00:40Z'},
            },
        }
        copy = {'optOuts': {key: record['optOuts'][key] for key in ('Spokeo|Dana Cole', 'Spokeo|Ben Cole', 'Spokeo|Maria Rivera')},
                'scans': {'Spokeo|Dana Cole': record['scans']['Spokeo|Dana Cole']}}
        folder = ps_install.home_dir()
        paths.private_file(folder / 'state.json', json.dumps(record, indent=2))
        paths.private_file(folder / 'state.json.bak', json.dumps(copy, indent=2))
        # A pass that ran for Dana and Ben among others, and one that ran for Maria alone.
        paths.private_file(folder / 'logs' / 'audit-2026-12-01T15-00-00.md', tool_files.audit_report(
            ['Avery Example', 'Sam Rivera', 'Maria Rivera', 'Dana Cole', 'Ben Cole', 'Priya Nair']))
        paths.private_file(folder / 'logs' / 'audit-2026-12-08T11-00-00.md', tool_files.audit_report(['Maria Rivera']))
        return record, copy

    def leftovers(self):
        """The text of the set-aside state, the copy from before the last save and each audit report, by file name."""
        files = [ps_state.set_aside_file(), ps_state.shared_backup()] + ps_state.shared_audits()
        return {file.name: file.read_text() for file in files if file.exists()}

    def test_after_renames_and_a_stop_the_shared_folder_files_nothing_under_a_name_the_household_had_before(self):
        record, copy = self.leave_the_older_passes()
        ben_stamp = record['optOuts']['Spokeo|Ben Cole']['fp']
        # The 1st of a month: the pass hands each person their share and sets the shared state file aside.
        self.launchd(['people-search', 'run'], job_logs.PEOPLE_SEARCH, **self.pass_tool())
        self.assertFalse(ps_state.shared_file().exists())

        data = household.load()[0]
        dana_cole, ben_cole = (household.find(data, name) for name in ('Dana Cole', 'Ben Cole'))
        dana = self.sign_in('dana.cole@aol.example')
        self.fix_name(dana, dana_cole, 'Dana Marsh')
        before = len(self.sim.mail.messages)
        self.fix_name(dana, ben_cole, 'Benjamin Cole')
        self.sign_again('ben.cole@yahoo.example', 'Benjamin Cole', before)
        leftovers = self.leftovers()
        self.assertEqual(sorted(name for name, text in leftovers.items() if 'Dana Cole' in text and 'Ben Cole' in text),
                         ['audit-2026-12-01T15-00-00.md', 'state.before-split.json', 'state.json.bak'])
        self.assertIn(ben_stamp, leftovers['state.before-split.json'])

        self.stop(dana)
        self.assertEqual(json.loads(ps_state.set_aside_file().read_text()), {
            'optOuts': {key: record['optOuts'][key] for key in ('Radaris', 'Spokeo|Maria Rivera', 'Spokeo|Priya Nair')},
            'scans': {'Spokeo|Sam Rivera': record['scans']['Spokeo|Sam Rivera']}})
        self.assertEqual(json.loads(ps_state.shared_backup().read_text()),
                         {'optOuts': {'Spokeo|Maria Rivera': copy['optOuts']['Spokeo|Maria Rivera']}, 'scans': {}})
        self.assertEqual([file.name for file in ps_state.shared_audits()], ['audit-2026-12-08T11-00-00.md'])

    def test_after_a_move_and_a_stop_the_shared_folder_keeps_no_record_under_their_names_stamped_before_the_move(self):
        # Intent: the goal that after Stop and delete the set-aside state and the copy from before the last save keep no
        # record under a deleted person's name whose fingerprint stamp names nobody who stays, even when their ZIP or
        # mailbox changed after the pass that stamped it. The older passes stamped Dana's and Ben's records with a
        # fingerprint of the ZIP they had then; Dana moves the two of them on the site, so neither stamp is a fingerprint
        # either of them has today. The records stamped for the administrator and Maria, who stay, stay.
        record = {
            'optOuts': {
                'Radaris': {'lastSuccess': '2026-12-01T15:01:00Z', 'fp': self.stamp('Avery Example')},
                'Spokeo|Dana Cole': {'lastSuccess': '2026-12-01T15:02:00Z', 'fp': self.stamp('Dana Cole')},
                'Spokeo|Ben Cole': {'lastSuccess': '2026-12-01T15:03:00Z', 'fp': self.stamp('Ben Cole')},
                'Spokeo|Maria Rivera': {'lastSuccess': '2026-12-01T15:04:00Z', 'fp': self.stamp('Maria Rivera')},
                'Spokeo|Priya Nair': {'lastSuccess': '2026-12-01T15:05:00Z'},
            },
            'scans': {'Spokeo|Sam Rivera': {'outcome': 'found', 'at': '2026-12-01T15:00:40Z'}},
        }
        copy = {'optOuts': {key: record['optOuts'][key] for key in ('Spokeo|Dana Cole', 'Spokeo|Maria Rivera')}, 'scans': {}}
        folder = ps_install.home_dir()
        paths.private_file(folder / 'state.json', json.dumps(record, indent=2))
        paths.private_file(folder / 'state.json.bak', json.dumps(copy, indent=2))
        # The 1st of a month: the pass hands each person their share and sets the shared state file aside.
        self.launchd(['people-search', 'run'], job_logs.PEOPLE_SEARCH, **self.pass_tool())
        self.assertFalse(ps_state.shared_file().exists())

        data = household.load()[0]
        dana_cole, ben_cole = (household.find(data, name) for name in ('Dana Cole', 'Ben Cole'))
        self.assertEqual((dana_cole['zip'], ben_cole['zip']), ('78701', '78701'))
        dana = self.sign_in('dana.cole@aol.example')
        self.fix_detail(dana, dana_cole, 'zip_code', '78704')
        self.fix_detail(dana, ben_cole, 'zip_code', '78704')
        for name in ('Dana Cole', 'Ben Cole'):
            self.assertNotEqual(self.stamp(name), record['optOuts']['Spokeo|' + name]['fp'], name)
        self.assertEqual(json.loads(ps_state.set_aside_file().read_text()), record)

        self.stop(dana)
        self.assertEqual(json.loads(ps_state.set_aside_file().read_text()), {
            'optOuts': {key: record['optOuts'][key] for key in ('Radaris', 'Spokeo|Maria Rivera', 'Spokeo|Priya Nair')},
            'scans': record['scans']})
        self.assertEqual(json.loads(ps_state.shared_backup().read_text()),
                         {'optOuts': {'Spokeo|Maria Rivera': copy['optOuts']['Spokeo|Maria Rivera']}, 'scans': {}})
