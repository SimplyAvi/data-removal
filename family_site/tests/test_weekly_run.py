"""An operator who uses only the family site turns on the Monday family.py run and sees it, so new letters are
written and sent each week without Terminal.

Intent: follow-up to answering the new letters warning on the site. The weekly run started only from the launchd
job that `family.py schedule install` writes, and no site page offered it, so a household that used only the site
got no weekly letters, reminders or reply reading. The operator's household list now shows the Monday run and
turns it on.

Intent, the follow-up after that: the operator turns the Monday run off on the same list, where it took
`family.py schedule uninstall` in Terminal. What the run printed, which the list shows, named Terminal commands
for answering the new letters warning and recording a submitted form; with the site installed it names the
site's own pages and buttons for both, at the address the site is served on.

The operator does every step on the site: sets up through the setup link, presses Turn on the weekly run, follows
what the run printed to answer the new letters warning and record a form, and presses Turn off the weekly run.
launchd is stood in: launchctl records what it is given, and the test starts the saved job's own command, in its
own folder, with its own environment and log files, as launchd does each Monday. The real letters tool does every
step. Only the password manager and the mail provider are stood in, and the network is cut.
"""

import datetime
import email
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from django.test import Client

from family import household
from family_site.portal import setup
from family_site.standins.smtp import StandInMail
from tests.test_family_first_batch import NO_NETWORK, PASSWORD, REF, STAND_IN_LAUNCHER, STATE

from .support import OPERATOR_MAILBOX, PASSWORD as SITE_PASSWORD, SiteCase

ROOT = Path(__file__).resolve().parents[2]
ASKED = re.compile(r'href="/people/([\w-]+)/#new-letters">(\d+) new letters? waits? for your answer</a>')
# Not the default 8765, so an address printed with the default port, not the one the site is served on, fails.
SITE_PORT = '8790'
PRINTED_ANSWER = re.compile(r'open (\S+) and press Write to them anyway\.')
PRINTED_FORMS = re.compile(r'open (\S+) and press I submitted it on its card\.')
FORM_CARD = re.compile(r'reference (req-[0-9a-f]{8})</span>.*?<form method="post" action="([^"]+)">', re.S)


def first_monday_nine_after(moment):
    """Typed from the job's calendar, Monday at 9:00 AM local, independently of the site's own reckoning."""
    day = moment.date() + datetime.timedelta(days=(0 - moment.weekday()) % 7)
    if day == moment.date() and moment.time() >= datetime.time(9, 0):
        day += datetime.timedelta(days=7)
    return day.strftime('%A, %B ') + str(day.day)


@unittest.skipUnless(shutil.which('openssl'), 'openssl is needed to make the stand-in mail server certificate')
class MondayRunJourneyTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.account = self.root / 'account'
        self.account.mkdir()
        self.mail = StandInMail(tempfile.mkdtemp(dir=str(self.root)), OPERATOR_MAILBOX, PASSWORD)
        self.addCleanup(self.mail.close)
        launcher = self.root / 'launcher.py'
        launcher.write_text(STAND_IN_LAUNCHER, encoding='utf-8')
        # A household folder with no operator yet, so the setup link is open, as on a fresh install, and the site
        # software in it, where `family.py site install` puts it.
        fresh = self.root / 'fresh'
        (fresh / 'site-venv' / 'bin').mkdir(parents=True)
        (fresh / 'site-venv' / 'bin' / 'python').symlink_to(sys.executable)
        env = {'FAMILY_DATA_HOME': str(fresh), 'FAMILY_SITE_PORT': SITE_PORT, 'HOME': str(self.account), 'USERPROFILE': str(self.account),
               'PYTHONIOENCODING': 'utf-8', 'NO_PROXY': '', 'no_proxy': '',
               'FAMILY_UPSTREAM_SCRIPT': str(launcher), 'FIRST_BATCH_ROOT': str(ROOT), 'FIRST_BATCH_VAULT': str(self.root / 'vault.json'),
               'FDB_SMTP_SECURITY': 'ssl', 'FDB_MAIL_CA_FILE': str(self.mail.cert), 'FDB_SMTP_PASS': PASSWORD, 'FDB_IMAP_HOST': NO_NETWORK}
        env.update({name: 'http://' + NO_NETWORK for name in ('HTTPS_PROXY', 'https_proxy', 'HTTP_PROXY', 'http_proxy')})
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop('FDB_HOME', None)
        # The launcher keeps the saved password in a file. Nothing in this process may reach the real password manager.
        vault = mock.patch('fuck_data_brokers.vault.access', side_effect=AssertionError('the real password manager was used'))
        vault.start()
        self.addCleanup(vault.stop)
        self.plist = self.launch_agents / 'com.familydataremoval.weekly.plist'

    def monday(self):
        """What launchd does at Monday 9:00 AM: start the saved job's command in its folder, with its own environment
        added, appending to its log files. The stand-ins above come along; the household folder and the site's port
        must come from the job."""
        job = plistlib.loads(self.plist.read_bytes())
        env = os.environ.copy()
        env.pop('FAMILY_DATA_HOME')
        env.pop('FAMILY_SITE_PORT')
        env.update(job.get('EnvironmentVariables', {}))
        with open(job['StandardOutPath'], 'a') as out, open(job['StandardErrorPath'], 'a') as err:
            done = subprocess.run(job['ProgramArguments'], cwd=job['WorkingDirectory'], env=env, stdout=out, stderr=err,
                                  check=False, timeout=600)
        self.assertEqual(done.returncode, 0, Path(job['StandardErrorPath']).read_text()[-3000:])

    def sent(self):
        """{reference: recipient} for each letter the mail provider was given."""
        return {REF.search(message['subject']).group(1): message['to'][0] for message in list(self.mail.messages)}

    def request(self, ref):
        """One request as the letters tool keeps it in the operator's folder."""
        state = Path(household.captain(household.load()[0])['home']) / 'state.json'
        return json.loads(state.read_text(encoding='utf-8'))['requests'][ref]

    def drafted(self):
        """{reference: recipient} for each first letter the letters tool drafted in the operator's folder."""
        outbox = Path(household.captain(household.load()[0])['home']) / 'outbox'
        return {path.name[:-len('-request.eml')]: email.message_from_bytes(path.read_bytes())['To']
                for path in outbox.glob('req-*-request.eml')}

    def page(self, client, path):
        reply = client.get(path)
        self.assertEqual(reply.status_code, 200, path)
        return reply.content.decode()

    def finished(self, client, reply):
        self.assertEqual(reply.status_code, 302, getattr(reply, 'context', None) and reply.context.get('form') and reply.context['form'].errors)
        page = self.page(client, reply['Location'])
        self.assertIn('Finished.', page, page[-1500:])
        return page

    def test_the_operator_turns_on_the_monday_run_follows_what_it_printed_on_the_site_and_turns_it_off(self):
        operator = Client()
        self.finished(operator, operator.post('/start/' + setup.token() + '/', {
            'name': 'Avery Example', 'emails': 'avery@example.com', 'city': 'Sampleville', 'state': STATE,
            'mailbox': OPERATOR_MAILBOX, 'app_password': PASSWORD, 'smtp_server': self.mail.hostport,
            'password1': SITE_PASSWORD, 'password2': SITE_PASSWORD}))
        first = self.sent()
        self.assertTrue(first, 'the first letters went out')

        listing = self.page(operator, '/')
        self.assertIn('The weekly run is off.', listing)
        action = re.search(r'action="([^"]+)">(?:(?!</form>).)*Turn on the weekly run', listing, re.S).group(1)
        before = first_monday_nine_after(datetime.datetime.now())
        reply = operator.post(action)
        after = first_monday_nine_after(datetime.datetime.now())
        self.assertEqual(reply.status_code, 302)
        listing = self.page(operator, reply['Location'])
        self.assertRegex(listing, r'The weekly run is on\. It first runs on (%s|%s) at 9:00 AM\.' % (before, after))
        self.assertIn('Every Monday at 9:00 AM this Mac writes new letters and reminders, sends them', listing)
        self.assertIn('It has not run yet.', listing)
        self.assertIn('bootstrap gui/' + str(os.getuid()) + ' ' + str(self.plist), self.launchctl_calls.read_text())

        self.monday()
        self.assertEqual(self.sent(), first, 'the run sent new letters before the warning was answered')
        waiting = {ref: to for ref, to in self.drafted().items() if ref not in first}
        self.assertTrue(waiting, 'the Monday run wrote no new letters')
        listing = self.page(operator, '/')
        self.assertEqual(ASKED.findall(listing), [('avery-example', str(len(waiting)))])
        self.assertRegex(listing, r'It last ran \w+day, \w+ \d+ at \d+:\d\d [AP]M\.')
        self.assertRegex(listing, r'The weekly run is on\. On \w+day, \w+ \d+ the run sent \d+ letters? and 0 reminders for 1 person\. Every Monday')
        self.assertIn('up to 20 new letters a person', listing)
        self.assertIn('for the 1 person it covers', listing)
        self.assertIn('Running for Avery Example.', listing)
        self.assertNotIn('python3 family.py send', listing, 'what the run printed sends the operator to Terminal')
        self.assertNotIn('python3 family.py sent', listing, 'what the run printed sends the operator to Terminal')
        [answer_page] = PRINTED_ANSWER.findall(listing)
        [forms_page] = PRINTED_FORMS.findall(listing)
        self.assertEqual(answer_page, 'http://127.0.0.1:' + SITE_PORT + '/people/avery-example/#new-letters')
        self.assertEqual(forms_page, 'http://127.0.0.1:' + SITE_PORT + '/people/avery-example/forms/')

        person = self.page(operator, answer_page.split(SITE_PORT, 1)[1].split('#')[0])
        answer = re.search(r'action="([^"]+)">(?:(?!</form>).)*Write to them anyway', person, re.S).group(1)
        self.finished(operator, operator.post(answer))
        self.assertEqual(self.sent(), dict(first, **waiting))

        forms = self.page(operator, forms_page.split(SITE_PORT, 1)[1])
        ref, submitted = FORM_CARD.search(forms).groups()
        reply = operator.post(submitted, {'ref': ref})
        self.assertEqual(reply.status_code, 302)
        self.assertIn('has until', self.page(operator, reply['Location']))
        self.assertEqual(self.request(ref)['state'], 'sent')

        drafted = self.drafted()
        self.monday()
        new = {ref: to for ref, to in self.drafted().items() if ref not in drafted}
        self.assertTrue(new, 'the second Monday run wrote no new letters')
        self.assertEqual({ref: self.sent().get(ref) for ref in new}, new, 'the second Monday run left its new letters unsent')
        self.assertFalse((self.account / 'FamilyDataRemoval').exists(), 'the Monday run used the default household folder')

        listing = self.page(operator, '/')
        action = re.search(r'action="([^"]+)">(?:(?!</form>).)*Turn off the weekly run', listing, re.S).group(1)
        reply = operator.post(action)
        self.assertEqual(reply.status_code, 302)
        listing = self.page(operator, reply['Location'])
        self.assertIn('The weekly run is off. Nothing runs by itself each week until you turn it on again.', listing)
        self.assertIn('Turn on the weekly run', listing)
        self.assertNotIn('Turn off the weekly run', listing)
        self.assertFalse(self.plist.exists(), 'the Monday run is still saved, so launchd loads it again at the next login')
        self.assertEqual(self.launchctl_calls.read_text().splitlines()[-1],
                         'bootout gui/' + str(os.getuid()) + '/com.familydataremoval.weekly')


class MondayRunIsTheOperatorsTests(SiteCase):
    def test_a_member_neither_sees_nor_turns_on_the_monday_run(self):
        sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.assertNotIn('weekly run', self.page(sam))
        self.assertEqual(sam.post('/weekly/on/').status_code, 404)
        self.assertFalse(self.launchctl_calls.exists() and 'bootstrap' in self.launchctl_calls.read_text())

    def test_a_member_does_not_turn_off_the_monday_run_the_operator_turned_on(self):
        sam = self.make_member('sam@example.com', 'Sam Rivera')
        operator = self.sign_in(OPERATOR_MAILBOX)
        self.assertEqual(operator.post('/weekly/on/').status_code, 302)
        saved = self.launch_agents / 'com.familydataremoval.weekly.plist'
        self.assertTrue(saved.is_file())
        calls = self.launchctl_calls.read_text()
        self.assertEqual(sam.post('/weekly/off/').status_code, 404)
        self.assertTrue(saved.is_file(), 'a member removed the Monday run')
        self.assertEqual(self.launchctl_calls.read_text(), calls, 'a member unloaded the Monday run')

    def page(self, client):
        reply = client.get('/')
        self.assertEqual(reply.status_code, 200)
        return reply.content.decode()


if __name__ == '__main__':
    unittest.main()
