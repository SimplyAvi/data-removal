"""What a send stores on its Job and how the sending page reads a stopped or finished send.

Intent (the approved plan for the friendlier family site, piece 1, and review findings on it): a send run through the
site's own jobs records its step, step count, plain step labels and stop reason; a mailbox password the provider refused
is recognised from the letters tool's own sentence, printed at the end of the failed step, not from the short start of its
printout; a finished send says All sent only when every letter went out, and counts only the letters of its own run.
"""

import json
import os
import textwrap
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model

from family import upstream
from family.errors import HouseholdError
from family_site.portal import jobs, sending

from .support import SiteCase

# What the tool prints when its send is refused: sixty company lines, then the sentence outbound.explain gives. Only the
# first 400 characters of this reach job.reason, and the sentence is far past them.
REFUSED = textwrap.dedent('''\
    import sys
    for number in range(60):
        print('Company %02d: request written for Maria Rivera' % number)
    print('Your email provider refused that password. It wants an app password, not your normal one.')
    sys.exit(1)
''')
# The mailbox step opens with the tool's own prompts for the SMTP username and password and then fails for another reason.
PROMPTS = textwrap.dedent('''\
    import sys
    print('SMTP username (usually your email address): ')
    print('Password: ')
    print('The sending server could not be reached.')
    sys.exit(1)
''')


def stamp(moment):
    return int(moment.timestamp())


class JobFieldsTests(SiteCase):
    def run_job(self, steps):
        user = get_user_model().objects.create_user('runner@example.com', 'runner@example.com')
        return jobs.start('first_letters', 'maria-rivera', steps, user)

    def tool_step(self, source):
        script = self.root / 'tool.py'
        script.write_text(source)

        def step():
            with mock.patch.dict(os.environ, {'FAMILY_UPSTREAM_SCRIPT': str(script)}):
                upstream.run(self.root, ['send'], [])
        return step

    def test_a_send_that_finishes_ends_on_its_last_step_with_no_reason(self):
        job = self.run_job([('Saving the details in the letters tool', lambda: None), ('Writing and sending the first letters', lambda: None)])
        job.refresh_from_db()
        self.assertEqual((job.state, job.step, job.step_count, job.reason), ('done', 2, 2, ''))
        self.assertEqual(json.loads(job.step_labels), ['Saving the details in the letters tool', 'Writing and sending the first letters'])
        self.assertEqual([step['status'] for step in sending.steps(job)], ['done', 'done'])

    def test_a_password_the_provider_refused_is_recognised_from_the_end_of_the_failed_step(self):
        refused = self.tool_step(REFUSED)
        job = self.run_job([('Saving the details in the letters tool', lambda: None), ('Writing and sending the first letters', refused)])
        job.refresh_from_db()
        self.assertEqual((job.state, job.step, job.step_count), ('failed', 2, 2))
        self.assertTrue(job.reason.startswith('The letters tool failed (send): '))
        self.assertNotIn('refused that password', job.reason, 'the sentence is past the characters the reason keeps')
        self.assertEqual(sending.stop_words(job), ('The mailbox turned the password down.', True))
        self.assertEqual([step['status'] for step in sending.steps(job)], ['done', 'stopped'])

    def test_a_mailbox_step_that_fails_for_another_reason_is_not_called_a_refused_password(self):
        failing = self.tool_step(PROMPTS)
        job = self.run_job([('Saving the mailbox password in the Keychain', failing)])
        job.refresh_from_db()
        self.assertIn('SMTP username', job.reason)
        self.assertEqual(sending.stop_words(job), ('The letters tool stopped before it finished.', False))

    def test_a_step_that_raises_stores_its_reason_and_the_page_gives_the_general_stop_line(self):
        def fail():
            raise HouseholdError('Could not start the letters tool: no such file')
        job = self.run_job([('Saving the details in the letters tool', fail)])
        job.refresh_from_db()
        self.assertEqual((job.state, job.reason), ('failed', 'Could not start the letters tool: no such file'))
        self.assertEqual(sending.stop_words(job), ('The letters tool stopped before it finished.', False))


class LetterCountTests(SiteCase):
    def count(self, requests, created, finished):
        person = {'home': self.root, 'name': 'Maria Rivera'}
        job = SimpleNamespace(created=created, finished=finished, state='done')
        with mock.patch('family_site.portal.sending.report.load_state', return_value={'brokers': {}, 'requests': requests}):
            return sending.letters(person, job, 'Maria')

    def test_a_send_counts_only_the_letters_that_went_out_during_its_own_run_and_lists_the_one_still_waiting(self):
        start = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
        end = start + timedelta(minutes=5)
        requests = {
            'r1': {'broker': 'b-one', 'state': 'sent', 'sent_at': stamp(start + timedelta(minutes=1))},
            'r2': {'broker': 'b-two', 'state': 'sent', 'sent_at': stamp(start + timedelta(minutes=2))},
            'later': {'broker': 'b-later', 'state': 'sent', 'sent_at': stamp(end + timedelta(days=7))},
            'held': {'broker': 'b-held', 'state': 'draft'},
        }
        found = self.count(requests, start, end)
        self.assertEqual((found['sent'], found['total'], found['waiting']), (2, 3, 1))
        held = [row for row in found['rows'] if not row['sent']]
        self.assertEqual([(row['company']['name'], row['note']) for row in held], [('b-held', 'Not sent')])

    def test_a_send_with_nothing_to_send_counts_zero(self):
        start = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
        found = self.count({}, start, start + timedelta(minutes=1))
        self.assertEqual((found['sent'], found['total'], found['waiting']), (0, 0, 0))
