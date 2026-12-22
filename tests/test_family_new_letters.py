"""Each run's new letters go out once the person has answered the letters tool's warning in their own folder.

Intent: a bug fix. family.py run calls the letters tool's auto --send, which writes up to 20 new first
letters per person each run but sends them only after that person has answered the warning that the
companies may not hold them yet. The answer is saved in each person's folder, and the tool asks it only
in its own send, at a terminal. The family layer had no command that runs that send in a person's folder,
and the tool's own send uses its default folder, so the letters piled up unsent run after run.
family.py send NAME runs it there, and run names that command while new letters wait for the answer and the
family site is not installed. With the site installed, run names the person's page there, which asks the same.
"""

import os
import select
import shlex
import subprocess
import sys
import time
import unittest

import tests.test_family_support as support
from tests.test_family_first_batch import PERMISSION, REF, HouseholdJourney

QUESTION = b'Write to them anyway? (y/N)'
POINTER = 'python3 family.py send'


def pointed(out):
    """Each command run names after 'run: ' for answering the warning, as the person would copy it."""
    return [line.split('run: ', 1)[1] for line in out.splitlines() if POINTER in line]


@unittest.skipIf(os.name == 'nt', 'the letters tool asks its warning only at a terminal, and Windows has no pseudo-terminal here')
class NewLettersJourneyTests(HouseholdJourney):
    """The member sets up themselves and a relative, records the relative's form, runs, answers the warning
    for each with the command run names, and runs again, as they would type it."""

    def at_terminal(self, words, answer):
        """family.py on a pseudo-terminal, typing the answer at the letters tool's question like a person at the keyboard."""
        import pty
        import termios
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        process = subprocess.Popen([sys.executable, 'family.py', *words], stdin=slave, stdout=slave, stderr=slave,
                                   cwd=str(support.ROOT), env=os.environ.copy())
        out, typed, deadline = b'', False, time.monotonic() + 300
        while process.poll() is None or select.select([master], [], [], 0)[0]:
            self.assertLess(time.monotonic(), deadline, out.decode('utf-8', 'replace')[-3000:])
            if select.select([master], [], [], 0.05)[0]:
                out += os.read(master, 65536)
            # The tool switches the terminal to reading key by key after it prints the question, and that switch
            # discards anything typed before it. A person reads the question first, so the answer waits for it.
            if not typed and QUESTION in out and not termios.tcgetattr(slave)[3] & termios.ICANON:
                os.write(master, answer)
                typed = True
        shown = out.decode('utf-8', 'replace').replace('\r\n', '\n')
        self.assertTrue(typed, shown[-3000:])
        self.assertEqual(process.returncode, 0, shown[-3000:])
        return shown

    def test_answering_the_warning_once_with_the_command_run_names_lets_each_later_run_send_its_new_letters(self):
        own, _out = self.set_up_member_and_relative()
        batch = self.drafted('blair-example')

        out = self.typed('send', 'blair-example', status=1)
        self.assertIn('Nothing is sent for Blair Example until their signed form is recorded', out)
        self.assertEqual(self.sent(), own, 'send mailed letters for a relative with no signed form')

        self.record_signed_form()
        out = self.typed('run')
        self.assertEqual(self.sent(), dict(own, **batch), 'run sent letters other than the held batch before the warning was answered')
        self.assertEqual(pointed(out), [POINTER + ' avery-example', POINTER + ' blair-example'])
        waiting = {slug: {ref: to for ref, to in self.drafted(slug).items() if ref not in self.sent()}
                   for slug in ('avery-example', 'blair-example')}
        self.assertTrue(waiting['avery-example'] and waiting['blair-example'], 'run wrote no new letters to send')

        for command in pointed(out):
            slug = shlex.split(command)[-1]
            before = self.sent()
            self.at_terminal(shlex.split(command)[2:], b'y\r')
            self.assertEqual(self.sent(), dict(before, **waiting[slug]))
        for message in self.mail.messages:
            if REF.search(message['subject']).group(1) in waiting['blair-example']:
                self.assertIn(PERMISSION, ' '.join(message['body'].split()))

        before = {slug: self.drafted(slug) for slug in waiting}
        out = self.typed('run')
        self.assertEqual(pointed(out), [], 'run asked again for an answer already given')
        sent = self.sent()
        for slug in waiting:
            new = {ref: to for ref, to in self.drafted(slug).items() if ref not in before[slug]}
            self.assertTrue(new, 'run wrote no new letters for ' + slug)
            self.assertEqual({ref: sent.get(ref) for ref in new}, new, 'run left new letters unsent for ' + slug)
        self.assertFalse((self.home / '.fuck_data_brokers').exists(), 'the letters tool used its default folder')

    def test_send_runs_a_held_first_batch_once_the_way_run_does(self):
        own, _out = self.set_up_member_and_relative()
        batch = self.drafted('blair-example')
        self.record_signed_form()

        out = self.typed('send', 'blair-example')
        self.assertIn('Ran the first opt-out batch for Blair Example', out)
        self.assertEqual(self.sent(), dict(own, **batch))

        out = self.typed('run')
        self.assertNotIn('Ran the first opt-out batch', out, 'run ran the batch send had already sent')


if __name__ == '__main__':
    unittest.main()
