"""Editing a name and saving a past address, walked in a real browser, ending in a real letter.

Intent: the captain's brief, missing-functions parts 1 and 2. A member changes the full legal name of a relative who
signed on the edit page; the relative is mailed a new approval link and nothing runs for them until they sign it; a
past address saved on the site appears in the lookup details of the letter the letters tool writes for them.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

from family import household, upstream
from family_site.simulate import ROOT

from .journey import Journey

STREET = '1208 S Walnut St, Springfield, IL 62704'


class NameAndAddressJourney(Journey):
    def approval_link(self, address, before):
        mails = self.sim.mail.mail_to(address, before)
        return re.search(r'/approve/[\w-]+/', mails[-1]['body']).group(0), mails[-1]['subject']

    def test_a_name_change_asks_the_relative_to_sign_again_and_a_saved_address_reaches_their_letter(self):
        sam = self.sign_in('sam.rivera@example.com')
        self.assertTrue(self.person().get('signed_on'))

        # The edit page carries the name, warns what a change does, and saves the change.
        sam.goto(self.sim.base + '/people/maria-rivera/edit/')
        self.assertIn('Changing the name asks for a new signature', sam.inner_text('body'))
        self.assertEqual(sam.input_value('input[name=name]'), 'Maria Rivera')
        before = len(self.sim.mail.messages)
        sam.fill('input[name=name]', 'Maria Lucia Rivera')
        sam.click('button:has-text("Save")')
        self.wait_for(sam, 'was mailed a new approval link')
        self.assertIn('letters wait until they sign again', sam.inner_text('body'))
        self.assertIn('Maria Lucia Rivera', sam.inner_text('h1'))
        self.assertFalse(household.may_act(self.person_named('Maria Lucia Rivera')))

        # The page says she must sign again, and the mailed link opens a form that names her new name.
        sam.goto(self.sim.base + '/people/maria-rivera/')
        self.assertIn('so they have to sign again', sam.inner_text('body'))
        link, subject = self.approval_link('maria.rivera@example.com', before)
        self.assertIn('name on it changed', subject)
        maria = self.chrome.new_page()
        maria.goto(self.sim.base + link)
        before = len(self.sim.mail.messages)
        maria.click('button:has-text("Mail me a 6-digit code")')
        maria.wait_for_selector('input[name=code]')
        code = self.sim.code_from('maria.rivera@example.com', before)
        maria.fill('input[name=code]', code)
        maria.fill('input[name=typed_name]', 'Maria Lucia Rivera')
        maria.check('input[name=agree]')
        maria.click('button:has-text("Sign")')
        self.assertIn('Thank you', maria.inner_text('body'))
        person = self.person_named('Maria Lucia Rivera')
        self.assertTrue(household.may_act(person))

        # A past address saved on the addresses page is in the lookup details of her letter.
        sam.goto(self.sim.base + '/people/maria-rivera/addresses/')
        sam.fill('textarea[name=addresses]', STREET)
        sam.click('form.card button:has-text("Save")')
        self.assertIn('Saved the past addresses.', sam.inner_text('body'))
        person = self.person_named('Maria Lucia Rivera')
        self.assertEqual(person['past_addresses'], [STREET])
        self.assertIn('  Past address: ' + STREET, self.letter_for(person))

    def person_named(self, name):
        return household.find(household.load()[0], name)

    def letter_for(self, person):
        """The real letters tool, through the family launcher, in the person's own folder, with what the site gives it."""
        home = Path(self.out) / 'letter-home'
        home.mkdir(mode=0o700)
        env = {key: value for key, value in os.environ.items() if not key.startswith('FAMILY_')}
        env.update(FDB_HOME=str(home), **upstream.sender_env(person))

        def tool(argv, lines=()):
            done = subprocess.run([sys.executable, str(ROOT / 'family' / 'launch.py'), *argv], input='\n'.join(lines) + '\n', text=True,
                                  capture_output=True, cwd=str(ROOT), env=env, timeout=120)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        tool(['setup'], upstream.profile_lines(person))
        tool(['add', 'Example Broker', 'privacy@broker.example.com'])
        tool(['letters', '--match', 'Example Broker'], ['y'])
        drafts = sorted((home / 'outbox').glob('*.eml'))
        self.assertEqual(len(drafts), 1)
        return drafts[0].read_text(encoding='utf-8')
