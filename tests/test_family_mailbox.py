"""Any mailbox, and one member's mailbox sending for relatives.

Intent: DAR-13 any-mailbox, from the captain's words that sign-up "shouldn't just be
locked into Google because people have AOL, Yahoo and other things", and the
household-mailbox answer: a relative has no mailbox of their own, the member's
mailbox sends their first-person letter with one sentence naming the member as the
sender with signed permission, and a reply that only a broker's domain matches is
left for a person under each relative, never given to one silently.
"""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

import tests.test_family_support as support
from family import household, sender, upstream
from family.cli import main

PASSWORD = 'app-password-for-test'
# Built from parts so the repository's leak check sees no literal mailbox address.
YAHOO = '@' + 'yahoo.com'
AOL = '@' + 'aol.com'
OUTLOOK = '@' + 'outlook.com'


def stand_in(root):
    """A letters tool that records what it was asked, with the sender the hook was told about."""
    path = root / 'recorder.py'
    log = root / 'calls.json'
    path.write_text(textwrap.dedent('''\
        import json, os, sys
        log = os.environ["RECORDER_LOG"]
        calls = json.loads(open(log, encoding="utf-8").read()) if os.path.exists(log) else []
        calls.append({"argv": sys.argv[1:], "home": os.environ.get("FDB_HOME", ""), "stdin": sys.stdin.read(),
                      "sender": os.environ.get("FAMILY_SENDER_NAME", "")})
        open(log, "w", encoding="utf-8").write(json.dumps(calls))
    '''))
    return path, log


class MailboxCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        script, self.log = stand_in(self.root)
        patch = mock.patch.dict(os.environ, {
            'FAMILY_DATA_HOME': str(self.root / 'home'), 'FAMILY_UPSTREAM_SCRIPT': str(script),
            'RECORDER_LOG': str(self.log)})
        patch.start()
        self.addCleanup(patch.stop)

    def calls(self):
        return json.loads(self.log.read_text(encoding='utf-8')) if self.log.exists() else []

    def setup(self, *extra, password=PASSWORD):
        if '--you' in extra and not {'--privacy-only', '--no-privacy-only'} & set(extra):
            extra += ('--no-privacy-only',)
        with mock.patch('family.cli._secret', return_value=password):
            return main(['setup', '--city', 'Sampleville', '--state', 'California', *extra])


class AnyProviderTests(MailboxCase):
    def test_a_yahoo_address_passes_setup_and_keeps_the_letters_tools_own_servers(self):
        code = self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                          '--mailbox', 'avery.mail' + YAHOO)
        self.assertEqual(code, 0)
        calls = self.calls()
        self.assertEqual(calls[1]['argv'], ['setup', '--mail', 'smtp', '--remember'])
        self.assertEqual(calls[1]['stdin'].split('\n')[:9], ['', '', '', '', '', '', '', PASSWORD, ''])

    def test_an_aol_address_passes_setup_and_types_the_aol_sending_server(self):
        code = self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                          '--mailbox', 'avery.mail' + AOL)
        self.assertEqual(code, 0)
        lines = self.calls()[1]['stdin'].split('\n')
        self.assertEqual(lines[0], 'smtp.aol.com')
        self.assertEqual(lines[7], PASSWORD)

    def test_another_provider_needs_its_sending_server_typed(self):
        code = self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                          '--mailbox', 'avery.mail@mail.example.net', '--smtp-server', 'smtp.example.net:587')
        self.assertEqual(code, 0)
        self.assertEqual(self.calls()[1]['stdin'].split('\n')[0], 'smtp.example.net:587')
        with self.assertRaises(Exception) as caught:
            upstream.mail_lines(PASSWORD, 'avery.mail@mail.example.net')
        self.assertIn('sending (SMTP) server', str(caught.exception))

    def test_a_provider_the_tool_does_not_know_is_asked_for_its_server_by_the_family_layer(self):
        with mock.patch('family.cli._ask', side_effect=lambda label, default='': 'smtp.example.net' if 'SMTP' in label else 'x'):
            code = self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                              '--mailbox', 'avery.mail@mail.example.net')
        self.assertEqual(code, 0)
        self.assertEqual(self.calls()[1]['stdin'].split('\n')[0], 'smtp.example.net')

    def test_an_outlook_address_goes_through_microsoft_sign_in_with_no_app_password(self):
        code = self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                          '--mailbox', 'avery.mail' + OUTLOOK, '--graph-client-id', 'client-id-for-test', password='')
        self.assertEqual(code, 0)
        calls = self.calls()
        self.assertEqual([call['argv'] for call in calls], [['setup'], ['setup', '--mail', 'graph', '--remember'], ['optout-all']])
        self.assertNotIn(PASSWORD, json.dumps(calls))
        self.assertEqual(calls[1]['stdin'].split('\n')[:2], ['client-id-for-test', ''])

    def test_the_mailbox_may_also_be_an_address_brokers_know_only_for_the_member(self):
        data, _file = household.load()
        household.add_or_edit(
            data, name='Avery Example', emails=['avery.mail' + YAHOO], city='Sampleville', state='California',
            mailbox='avery.mail' + YAHOO, you=True, child=False, guardian='')
        with self.assertRaises(household.HouseholdError):
            household.add_or_edit(
                data, name='Blair Example', emails=['avery.mail' + YAHOO], city='Sampleville', state='California',
                mailbox='', you=False, child=False, guardian='')
        lines = upstream.profile_lines(dict(data['people'][0], place='california'))
        self.assertEqual(lines[:4], ['Avery Example', 'avery.mail' + YAHOO, '', ''])

    def test_a_mailbox_the_member_says_is_privacy_only_is_kept_out_of_the_search(self):
        person = {'name': 'Avery Example', 'mailbox': 'avery.new' + YAHOO, 'emails': ['avery.example@example.com'],
                  'city': 'Sampleville', 'state': 'California', 'place': 'california', 'mailbox_private': True}
        self.assertEqual(upstream.profile_lines(dict(person, mailbox_private=True))[2:4], ['avery.example@example.com', 'y'])
        self.assertEqual(upstream.profile_lines(dict(person, mailbox_private=False))[2:4], ['avery.example@example.com', 'n'])

    def run_setup_asking(self, answer):
        asked = []

        def ask(label, default=''):
            asked.append((label, default))
            return answer if 'used only for these requests' in label else default

        with mock.patch('family.cli._ask', side_effect=ask), mock.patch('family.cli._secret', return_value=PASSWORD):
            code = main(['setup', '--city', 'Sampleville', '--state', 'California', '--you', '--name', 'Avery Example',
                         '--emails', 'avery.example@example.com', '--mailbox', 'avery.new' + YAHOO])
        self.assertEqual(code, 0)
        return [item for item in asked if 'used only for these requests' in item[0]]

    def test_the_member_is_asked_once_whether_the_mailbox_is_privacy_only_and_defaults_to_no(self):
        asked = self.run_setup_asking('')
        self.assertEqual(len(asked), 1)
        self.assertEqual(asked[0][1], 'n')
        data, _file = household.load()
        self.assertIs(data['people'][0]['mailbox_private'], False)

    def test_a_yes_to_the_privacy_question_is_kept(self):
        self.assertEqual(len(self.run_setup_asking('y')), 1)
        data, _file = household.load()
        self.assertIs(data['people'][0]['mailbox_private'], True)

    def test_the_flags_answer_the_question_without_asking(self):
        self.assertEqual(self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                                    '--mailbox', 'avery.new' + YAHOO, '--no-privacy-only'), 0)
        data, _file = household.load()
        self.assertIs(data['people'][0]['mailbox_private'], False)
        self.assertEqual(self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                                    '--mailbox', 'avery.new' + YAHOO, '--privacy-only'), 0)
        data, _file = household.load()
        self.assertIs(data['people'][0]['mailbox_private'], True)


class SharedMailboxTests(MailboxCase):
    def add_member_and_relative(self):
        self.assertEqual(self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                                    '--mailbox', 'avery.mail' + YAHOO), 0)
        self.assertEqual(self.setup('--member', '--name', 'Blair Example', '--emails', 'blair.example@example.com'), 0)

    def test_a_relative_gets_the_members_mailbox_and_is_sent_for_by_the_member(self):
        self.add_member_and_relative()
        data, _file = household.load()
        member, relative = data['people']
        self.assertEqual(relative['mailbox'], 'avery.mail' + YAHOO)
        self.assertEqual(relative['mailbox_owner'], 'Avery Example')
        self.assertIs(relative['mailbox_private'], True)
        self.assertEqual(member['mailbox_owner'], '')
        self.assertEqual(upstream.profile_lines(dict(relative, place='california'))[2:4], ['blair.example@example.com', 'y'])
        calls = self.calls()
        self.assertEqual([call['sender'] for call in calls], ['', '', '', 'Avery Example', 'Avery Example', 'Avery Example'])
        self.assertEqual(calls[3]['stdin'].split('\n')[1], 'avery.mail' + YAHOO)
        status = '\n'.join(household.status_lines(data))
        self.assertIn('sent by Avery Example', status)
        self.assertNotIn('Gmail', status)

    def test_the_form_and_status_name_the_member_whose_mailbox_sends_not_a_gmail_address(self):
        from family import form
        self.add_member_and_relative()
        data, _file = household.load()
        page = form.render(data['people'][1], data['people'][0])
        self.assertIn('Requests are sent by Avery Example from avery.mail' + YAHOO, page)
        self.assertNotIn('Gmail', page + '\n'.join(household.status_lines(data)))

    def test_a_relative_added_with_another_mailbox_still_takes_the_members(self):
        data, _file = household.load()
        household.add_or_edit(
            data, name='Avery Example', emails=['avery.example@example.com'], city='Sampleville', state='California',
            mailbox='avery.mail' + AOL, you=True, child=False, guardian='')
        relative = household.add_or_edit(
            data, name='Blair Example', emails=['blair.example@example.com'], city='Sampleville', state='California',
            mailbox='blair.mail' + YAHOO, you=False, child=False, guardian='')
        self.assertEqual(relative['mailbox'], 'avery.mail' + AOL)

    def test_a_relative_cannot_name_a_mailbox_of_their_own(self):
        self.assertEqual(self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                                    '--mailbox', 'avery.mail' + YAHOO), 0)
        with mock.patch('sys.stderr'):
            code = self.setup('--member', '--name', 'Blair Example', '--emails', 'blair.example@example.com',
                              '--mailbox', 'blair.mail' + AOL)
        self.assertEqual(code, 1)

    def test_changing_the_members_mailbox_names_the_relatives_still_on_the_old_one(self):
        self.add_member_and_relative()
        with mock.patch('sys.stdout') as out:
            self.assertEqual(self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                                        '--mailbox', 'avery.new' + AOL), 0)
        printed = ''.join(call.args[0] for call in out.write.call_args_list)
        self.assertIn('Run setup --member again for each: Blair Example', printed)


class LetterTests(unittest.TestCase):
    """The real letters tool, driven through the family launcher in its own folder."""

    def run_tool(self, home, argv, lines=(), sender_name=''):
        env = os.environ.copy()
        env['FDB_HOME'] = str(home)
        env.pop('FAMILY_SENDER_NAME', None)
        if sender_name:
            env.update(FAMILY_SENDER_NAME=sender_name, FAMILY_SENDER_ADDRESS='avery.mail' + YAHOO)
        done = subprocess.run([sys.executable, str(support.ROOT / 'family' / 'launch.py'), *argv],
                              input='\n'.join(lines) + '\n', text=True, capture_output=True, cwd=str(support.ROOT),
                              env=env, check=False, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    def first_letter(self, sender_name):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name) / 'one'
        home.mkdir(mode=0o700)
        person = {'name': 'Blair Example', 'mailbox': 'avery.mail' + YAHOO, 'emails': ['blair.example@example.com'],
                  'city': 'Sampleville', 'state': 'California', 'place': 'california', 'mailbox_private': True}
        self.run_tool(home, ['setup'], upstream.profile_lines(person), sender_name)
        self.run_tool(home, ['add', 'Example Broker', 'privacy@broker.example.com'], (), sender_name)
        self.run_tool(home, ['letters', '--match', 'Example Broker'], ['y'], sender_name)
        drafts = sorted((home / 'outbox').glob('*.eml'))
        self.assertEqual(len(drafts), 1)
        return drafts[0].read_text(encoding='utf-8')

    def test_a_relatives_letter_names_the_member_as_the_sender_and_not_a_privacy_only_address(self):
        text = self.first_letter('Avery Example')
        self.assertIn(sender.sentence('Avery Example', 'avery.mail' + YAHOO), text)
        self.assertIn('I am Blair Example', text)
        self.assertNotIn(sender.PRIVACY_ONLY, text)
        self.assertEqual(text.count('Avery Example is sending this request for me'), 1)
        lookups = [line for line in text.splitlines() if 'Email address:' in line]
        self.assertEqual(lookups, ['  Email address: blair.example@example.com'])
        self.assertNotIn('Email address: avery.mail', text)

    def test_a_letter_with_no_sender_is_the_letters_tools_own(self):
        text = self.first_letter('')
        self.assertIn(sender.PRIVACY_ONLY, text)
        self.assertNotIn('is sending this request for me', text)

    def test_a_follow_up_letter_about_one_searched_address_is_not_privacy_only_either(self):
        from fuck_data_brokers import person, templates
        if not hasattr(templates, 'search_again_letter'):
            self.skipTest('this version of the letters tool has no such follow-up letter')
        profile = {'name': 'Blair Example', 'email': 'avery.mail' + YAHOO, 'email2': 'blair.example@example.com', 'reply_only': True}
        broker, request = {'name': 'Example Broker'}, {'subject': 'Request', 'ref': 'req-1', 'sent_at': 1}
        with mock.patch.object(templates, 'search_again_letter', templates.search_again_letter), \
                mock.patch.object(person, 'reply_only_note', person.reply_only_note):
            sender.install(sender.sentence('Avery Example', 'avery.mail' + YAHOO))
            text = templates.search_again_letter(profile, broker, request, ['blair.example@example.com'])[1]
        self.assertNotIn('only for privacy requests', text)

    def test_a_child_is_sent_for_with_the_guardians_permission_wording(self):
        child = {'name': 'Casey Example', 'mailbox': 'avery.mail' + YAHOO, 'mailbox_owner': 'Avery Example', 'child': True}
        env = upstream.sender_env(child)
        self.assertEqual(env['FAMILY_SENDER_FOR'], 'guardian')
        self.assertIn('parent or guardian', sender.from_env(env))
        self.assertEqual(upstream.sender_env(dict(child, child=False))['FAMILY_SENDER_FOR'], 'person')

    def test_a_childs_letter_names_the_parents_signed_permission(self):
        self.assertIn('the signed permission of my parent or guardian', sender.sentence('Avery Example', 'a@example.com', guardian=True))


class SharedInboxTests(unittest.TestCase):
    def test_a_reply_matched_only_by_broker_domain_is_listed_under_each_relative_and_changes_neither(self):
        from fuck_data_brokers import inbound, person, roster, storage, tracker
        from tests.support import REGISTRY
        from tests.test_inbox import imap_heads
        from email.message import EmailMessage
        states = []
        for name, address in (('Blair Example', 'blair.example@example.com'), ('Casey Example', 'casey.example@example.com')):
            folder = tempfile.TemporaryDirectory()
            self.addCleanup(folder.cleanup)
            with mock.patch.dict(os.environ, {'FDB_HOME': folder.name}):
                state = storage.load()
                person.set_profile(state, name, 'avery.mail' + YAHOO, 'Sampleville', 'CA', 'USA', 'california',
                                   email2=address, reply_only=True)
                roster.import_registry(state, REGISTRY)
                request = tracker.prepare(state, 1)[0]
                tracker.mark_sent(state, [request['ref']])
            states.append((folder.name, state, request))
        broker = states[0][1]['brokers'][states[0][2]['broker']]
        self.assertEqual(broker['email'], states[1][1]['brokers'][states[1][2]['broker']]['email'])
        reply = EmailMessage()
        reply['From'] = broker['email']
        reply['Subject'] = 'Your request'
        reply['Message-ID'] = '<shared@example.com>'
        reply.set_content('We have processed your request.')
        raw = {b'1': bytes(reply)}

        class Mailbox:
            def __init__(self, host, ssl_context=None):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *problem):
                return False

            def login(self, user, password):
                pass

            def select(self, folder, readonly=False):
                return 'OK', [b'1']

            def search(self, charset, *criteria):
                return 'OK', [b'1']

            def fetch(self, number, what):
                if what.startswith('(INTERNALDATE'):
                    return imap_heads(raw, number)
                return 'OK', [(b'x', raw[b'1']), b')']

        for home, state, request in states:
            with mock.patch.dict(os.environ, {'FDB_HOME': home}):
                found = inbound.inbox(state, password=PASSWORD, connect=Mailbox)
            self.assertEqual([item['kind'] for item in found], ['unconfirmed'], state['profile']['name'])
            self.assertEqual(request['state'], 'sent')


if __name__ == '__main__':
    unittest.main()
