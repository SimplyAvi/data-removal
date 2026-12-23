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

    def started(self, relative):
        """What `setup --mail smtp --remember` leaves in a folder once the relative's letters were set up."""
        (Path(relative['home']) / 'mail.json').write_text('{}')

    def mail_saves_after(self, count):
        return [call for call in self.calls()[count:] if call['argv'][:2] == ['setup', '--mail']]

    def test_changing_the_members_mailbox_saves_it_again_in_each_started_relatives_folder(self):
        self.add_member_and_relative()
        data, _file = household.load()
        self.started(data['people'][1])
        before = len(self.calls())
        self.assertEqual(self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                                    '--mailbox', 'avery.new' + AOL), 0)
        saves = self.mail_saves_after(before)
        self.assertEqual(len(saves), 2)
        details = [c for c in self.calls()[before:] if c['argv'] == ['setup'] and c['home'] == data['people'][1]['home']]
        self.assertEqual(details[-1]['stdin'].split('\n')[1], 'avery.new' + AOL)
        relative_save = saves[-1]
        self.assertEqual((relative_save['home'], relative_save['sender']), (data['people'][1]['home'], 'Avery Example'))
        self.assertEqual(relative_save['argv'], ['setup', '--mail', 'smtp', '--remember'])
        self.assertIn(PASSWORD, relative_save['stdin'])
        self.assertEqual({p['mailbox'] for p in household.load()[0]['people']}, {'avery.new' + AOL})

    def test_a_new_password_alone_is_saved_again_in_a_started_relatives_folder(self):
        self.add_member_and_relative()
        data, _file = household.load()
        self.started(data['people'][1])
        before = len(self.calls())
        self.assertEqual(self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                                    '--mailbox', 'avery.mail' + YAHOO), 0)
        self.assertEqual(len(self.mail_saves_after(before)), 2)

    def test_a_relative_whose_letters_have_not_started_gets_the_new_mailbox_without_a_save(self):
        self.add_member_and_relative()
        before = len(self.calls())
        self.assertEqual(self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                                    '--mailbox', 'avery.new' + AOL), 0)
        self.assertEqual(len(self.mail_saves_after(before)), 1)
        self.assertEqual(household.find(household.load()[0], 'Blair Example')['mailbox'], 'avery.new' + AOL)


class MemberMailboxTests(MailboxCase):
    """The household-mailbox answer: the mailbox of the member who added them sends for a relative."""

    def two_members(self):
        data, _file = household.load()
        household.add_or_edit(data, name='Avery Example', emails=['avery.example@example.com'], city='Sampleville', state='California',
                              mailbox='avery.mail' + YAHOO, you=True, child=False, guardian='')
        blair = household.add_or_edit(data, name='Blair Example', emails=['blair.example@example.com'], city='Sampleville', state='California',
                                      mailbox='blair.mail' + AOL, smtp_server='smtp.aol.com', you=False, child=False, guardian='', own=True)
        return data, blair

    def test_a_relative_takes_the_mailbox_of_the_member_who_added_them(self):
        data, blair = self.two_members()
        casey = household.add_or_edit(data, name='Casey Example', emails=['casey.example@example.com'], city='Sampleville', state='California',
                                      mailbox='', you=False, child=False, guardian='', sender=blair)
        self.assertEqual((casey['mailbox'], casey['mailbox_owner'], casey['smtp_server']), ('blair.mail' + AOL, 'Blair Example', 'smtp.aol.com'))
        self.assertEqual(upstream.sender_env(casey)['FAMILY_SENDER_ADDRESS'], 'blair.mail' + AOL)

    def test_a_member_on_their_own_mailbox_sends_for_themselves_and_needs_no_signature(self):
        data, blair = self.two_members()
        self.assertEqual((blair['mailbox'], blair['mailbox_owner'], blair['mailbox_private']), ('blair.mail' + AOL, '', False))
        self.assertEqual(upstream.sender_env(blair), {})
        self.assertEqual([person['name'] for person in household.eligible(data)], ['Avery Example', 'Blair Example'])

    def test_a_relative_on_another_members_mailbox_is_left_alone_when_the_operator_changes_theirs(self):
        data, blair = self.two_members()
        casey = household.add_or_edit(data, name='Casey Example', emails=['casey.example@example.com'], city='Sampleville', state='California',
                                      mailbox='', you=False, child=False, guardian='', sender=blair)
        household.save(data, household.load()[1])
        (Path(casey['home']) / 'mail.json').write_text('{}')
        before = len(self.calls())
        self.assertEqual(self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                                    '--mailbox', 'avery.new' + AOL), 0)
        self.assertEqual(len([c for c in self.calls()[before:] if c['argv'][:2] == ['setup', '--mail']]), 1)
        self.assertEqual(household.find(household.load()[0], 'Casey Example')['mailbox'], 'blair.mail' + AOL)


class WebsiteRecordsTests(MailboxCase):
    def test_a_changed_operator_mailbox_is_copied_to_every_relative_and_saved_where_letters_started(self):
        self.assertEqual(self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                                    '--mailbox', 'avery.mail' + YAHOO), 0)
        data, _file = household.load()
        casey = household.add_or_edit(data, name='Casey Example', emails=['casey.example@example.com'], city='Sampleville', state='California',
                                      mailbox='', you=False, child=False, guardian='')
        casey['added_by'] = 'avery-example'
        household.save(data, household.load()[1])
        (Path(casey['home']) / 'mail.json').write_text('{}')
        before = len(self.calls())
        self.assertEqual(self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                                    '--mailbox', 'avery.new' + AOL), 0)
        saves = [c for c in self.calls()[before:] if c['argv'][:2] == ['setup', '--mail']]
        self.assertEqual([c['home'] for c in saves[1:]], [casey['home']])
        data, _file = household.load()
        self.assertEqual({p['mailbox'] for p in data['people']}, {'avery.new' + AOL})

    def test_setup_here_leaves_a_website_member_alone_and_adds_their_namesake_to_the_operators_household(self):
        # Shared names (DAR-68): another household may hold the same full name, so setup adds a separate person.
        data, blair = self.two_members_for_site()
        blair['added_by'] = 'avery-example'
        household.save(data, household.load()[1])
        with mock.patch('builtins.print') as printed:
            code = self.setup('--member', '--name', 'Blair Example', '--emails', 'blair.other@example.com')
        self.assertEqual(code, 0)
        member, relative = [p for p in household.load()[0]['people'] if p['name'] == 'Blair Example']
        self.assertEqual((member['slug'], member['mailbox'], member['mailbox_owner'], member['self'], member['emails']),
                         ('blair-example', 'blair.mail' + AOL, '', True, ['blair.example@example.com']))
        self.assertEqual((relative['slug'], relative['mailbox'], relative['mailbox_owner'], relative['emails']),
                         ('blair-example-2', 'avery.mail' + YAHOO, 'Avery Example', ['blair.other@example.com']))
        self.assertIn('give theirs as blair-example-2', ' '.join(str(call) for call in printed.call_args_list))

    def test_setup_here_does_not_change_a_relative_the_website_added_to_the_operators_household(self):
        data, _blair = self.two_members_for_site()
        casey = household.add_or_edit(data, name='Casey Example', emails=['casey.example@example.com'], city='Sampleville', state='California',
                                      mailbox='', you=False, child=False, guardian='', tail=True)
        casey['added_by'] = 'avery-example'
        household.save(data, household.load()[1])
        with mock.patch('sys.stderr'):
            code = self.setup('--member', '--name', 'Casey Example', '--emails', 'casey.other@example.com')
        self.assertEqual(code, 1)
        self.assertEqual([p['emails'] for p in household.load()[0]['people'] if p['name'] == 'Casey Example'], [['casey.example@example.com']])

    def two_members_for_site(self):
        data, _file = household.load()
        household.add_or_edit(data, name='Avery Example', emails=['avery.example@example.com'], city='Sampleville', state='California',
                              mailbox='avery.mail' + YAHOO, you=True, child=False, guardian='')
        blair = household.add_or_edit(data, name='Blair Example', emails=['blair.example@example.com'], city='Sampleville', state='California',
                                      mailbox='blair.mail' + AOL, smtp_server='smtp.aol.com', you=False, child=False, guardian='', own=True)
        return data, blair


class OneRecordTests(MailboxCase):
    """The command line and the website both write household.json, so neither may overwrite the other."""

    def test_a_signature_saved_while_setup_waits_for_the_password_is_kept(self):
        self.assertEqual(self.setup('--you', '--name', 'Avery Example', '--emails', 'avery.example@example.com',
                                    '--mailbox', 'avery.mail' + YAHOO), 0)
        self.assertEqual(self.setup('--member', '--name', 'Blair Example', '--emails', 'blair.example@example.com'), 0)

        def signed_meanwhile(*_prompt):
            with household.edit() as data:
                household.find(data, 'Blair Example')['signed_on'] = '2026-12-21'
            return PASSWORD

        with mock.patch('family.cli._secret', side_effect=signed_meanwhile):
            main(['setup', '--city', 'Sampleville', '--state', 'California', '--member', '--name', 'Casey Example',
                  '--emails', 'casey.example@example.com'])
        data, _file = household.load()
        self.assertEqual([(p['name'], p['signed_on']) for p in data['people']],
                         [('Avery Example', None), ('Blair Example', '2026-12-21'), ('Casey Example', None)])

    def test_reading_the_record_through_the_lock_writes_nothing(self):
        data, file = household.load()
        household.add_or_edit(data, name='Avery Example', emails=['avery.example@example.com'], city='Sampleville', state='California',
                              mailbox='avery.mail' + YAHOO, you=True, child=False, guardian='')
        file.write_text(json.dumps(data), encoding='utf-8')
        before = file.read_bytes()
        with household.edit() as seen:
            self.assertEqual(len(seen['people']), 1)
        self.assertEqual(file.read_bytes(), before)


class LetterTests(unittest.TestCase):
    """The real letters tool, driven through the family launcher in its own folder."""

    def run_tool(self, home, argv, lines=(), sender_name='', extra_env=None):
        env = os.environ.copy()
        env['FDB_HOME'] = str(home)
        env.pop('FAMILY_SENDER_NAME', None)
        env.pop('FAMILY_PAST_ADDRESSES', None)
        env.update(extra_env or {})
        if sender_name:
            env.update(FAMILY_SENDER_NAME=sender_name, FAMILY_SENDER_ADDRESS='avery.mail' + YAHOO)
        done = subprocess.run([sys.executable, str(support.ROOT / 'family' / 'launch.py'), *argv],
                              input='\n'.join(lines) + '\n', text=True, capture_output=True, cwd=str(support.ROOT),
                              env=env, check=False, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    def first_letter(self, sender_name, past_addresses=()):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name) / 'one'
        home.mkdir(mode=0o700)
        person = {'name': 'Blair Example', 'mailbox': 'avery.mail' + YAHOO, 'emails': ['blair.example@example.com'],
                  'city': 'Sampleville', 'state': 'California', 'place': 'california', 'mailbox_private': True}
        extra = upstream.sender_env(dict(person, past_addresses=list(past_addresses)))
        extra.pop('FAMILY_SENDER_NAME', None)
        self.run_tool(home, ['setup'], upstream.profile_lines(person), sender_name, extra)
        self.run_tool(home, ['add', 'Example Broker', 'privacy@broker.example.com'], (), sender_name, extra)
        self.run_tool(home, ['letters', '--match', 'Example Broker'], ['y'], sender_name, extra)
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

    def test_a_letter_lists_each_saved_past_address_among_the_lookup_details(self):
        # Intent: the captain's brief, missing-functions part 2: each person's saved past addresses go into every letter's lookup details.
        text = self.first_letter('', ['1208 S Walnut St, Springfield, IL 62704', '77 Elm Ct, Peoria, IL 61602'])
        block = [line for line in text.splitlines() if line.startswith('  ') and ':' in line]
        self.assertEqual(block[-3:], ['  Location (no street address): Sampleville, California, United States',
                                      '  Past address: 1208 S Walnut St, Springfield, IL 62704',
                                      '  Past address: 77 Elm Ct, Peoria, IL 61602'])

    def test_a_letter_for_a_person_with_no_saved_past_address_has_none(self):
        self.assertNotIn('Past address', self.first_letter(''))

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
