"""Two households holding the same full name, walked in a real browser by made-up people.

Intent: DAR-68, "Two households can each hold a person with the same full name, so a refused name or helper address
reveals nothing about other households." Dana adds a relative whose full name Sam's household already holds and reads
what any new name gets; Sam asks for a helper at an address that already has an account and reads what any address
gets, and only the administrator learns at approval that it cannot be a helper; a newly invited member enters a name
Dana's household holds on Your details and starts a household of their own. No other household's record changes.
"""

import re

from family import household
from family_site.simulate import MAILBOX, PASSWORD

from .journey import Journey

# A person added on the site: the readable name, then a random four-character tail.
SITE_FOLDER = re.compile(r'/people/((?:[a-z]+-)+[a-z2-9]{4})/$')
ASKED = 'Asked. The helper is invited once the administrator approves.'


class SharedNamesJourney(Journey):
    def record(self, slug):
        return next(person for person in household.load()[0]['people'] if person['slug'] == slug)

    def add_relative(self, page, name, approval_email):
        page.goto(self.sim.base + '/relatives/add/')
        page.fill('input[name=name]', name)
        page.fill('input[name=city]', 'Austin')
        page.fill('input[name=state]', 'Texas')
        page.fill('[name=emails]', approval_email.replace('@', '.known@'))
        page.fill('input[name=approval_email]', approval_email)
        page.click('form.card button')
        page.wait_for_load_state()
        folder = SITE_FOLDER.search(page.url)
        self.assertTrue(folder, page.url)
        return page.inner_text('body'), folder.group(1)

    def ask_for_helper(self, page, address):
        page.goto(self.sim.base + '/team/')
        page.fill('form[action$="/team/helpers/invite/"] input[name=email]', address)
        page.click('button:has-text("Ask to add a helper")')
        page.wait_for_load_state()
        return page.inner_text('body')

    def test_two_households_hold_the_same_name_and_no_answer_tells_one_about_the_other(self):
        sams_maria = self.record(self.maria_slug)
        dana = self.sign_in('dana.cole@aol.example')

        # Dana adds a relative with a name nobody has, then one Sam's household holds: both read the same.
        fresh, _folder = self.add_relative(dana, 'Nora Cole', 'nora.cole@example.com')
        shared, folder = self.add_relative(dana, 'Maria Rivera', 'maria.r@example.com')
        for text in (fresh, shared):
            self.assertIn('Added. Nothing runs for them until they approve.', text)
        danas_maria = self.record(folder)
        self.assertEqual((danas_maria['name'], danas_maria['city'], danas_maria['added_by']),
                         ('Maria Rivera', 'Austin', household.find(household.load()[0], 'Dana Cole')['slug']))
        self.assertEqual(self.record(self.maria_slug), sams_maria)

        # Sam asks for a helper with a new address, then with Dana's, which has an account: both read the same.
        sam = self.sign_in('sam.rivera@example.com')
        mails = len(self.sim.mail.messages)
        for address in ('riley.helper@example.com', 'dana.cole@aol.example'):
            text = self.ask_for_helper(sam, address)
            self.assertIn(ASKED, text)
            self.assertIn(address + ' is waiting for the administrator', text)
        self.assertFalse(self.sim.mail.mail_to('dana.cole@aol.example', mails))

        # Only the administrator learns the address cannot be a helper, and declines it.
        admin = self.sign_in(MAILBOX)
        admin.goto(self.sim.base + '/team/')
        request = admin.locator('.card', has_text='wants to add dana.cole@aol.example')
        request.locator('button:has-text("Approve")').click()
        admin.wait_for_load_state()
        self.assertIn('That address has an account already, so it cannot be a helper.', admin.inner_text('body'))
        admin.locator('.card', has_text='wants to add dana.cole@aol.example').locator('button:has-text("Decline")').click()
        admin.wait_for_load_state()
        self.assertIn('Declined. Nobody was mailed.', admin.inner_text('body'))
        dana.goto(self.sim.base + '/')
        self.assertIn('Ruth Cole', dana.inner_text('body'))

        # A newly invited member enters a name Dana's household holds and starts a household of their own.
        danas_ben = self.record(household.find(household.load()[0], 'Ben Cole')['slug'])
        admin.goto(self.sim.base + '/')
        invite = admin.locator('form[action$="/members/invite/"]')
        invite.locator('input[name=first_name]').fill('Bea')
        invite.locator('input[name=email]').fill('bea.lane@example.com')
        invite.locator('button[type=submit]').click()
        admin.wait_for_load_state()
        bea = self.sign_in('bea.lane@example.com')
        bea.goto(self.sim.base + '/me/')
        bea.fill('input[name=name]', 'Ben Cole')
        bea.fill('input[name=city]', 'Denver')
        bea.fill('input[name=state]', 'Colorado')
        bea.fill('[name=emails]', 'bea.old@example.com')
        bea.fill('input[name=mailbox]', 'bea.lane@example.com')
        bea.fill('input[name=smtp_server]', self.sim.mail.hostport)
        bea.fill('input[name=app_password]', PASSWORD)
        bea.click('form.card button')
        self.wait_for(bea, 'Finished.')
        bea.goto(self.sim.base + '/')
        home = bea.inner_text('body')
        self.assertIn('Ben Cole', home)
        self.assertNotIn('Dana Cole', home)
        bens = [person for person in household.load()[0]['people'] if person['name'] == 'Ben Cole']
        self.assertEqual(bens[0], danas_ben)
        self.assertEqual((bens[1]['city'], bens[1]['mailbox']), ('Denver', 'bea.lane@example.com'))
