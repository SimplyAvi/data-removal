"""A new person's whole stay, walked in a real browser against the live site: the front page, Sign up, a plan, the code,
the permission signed, and Stop and delete.

Intent (the sign-up-plans piece of the family site plan, join answer open-signup): from the front page a stranger presses
Sign up, must tick the agreement before the site mails a code, picks We handle it, types the code and only then has an
account; the stand-in checkout says nothing is charged; they enter their details, add a relative who signs the
permission from the mailed link; they see none of the other households; and Stop and delete, linked from the front
page, ends every request, deletes the household's records and signs them out. Made-up people only. Set
FAMILY_JOURNEY_SHOTS to a folder to keep a picture of each page.
"""

import os
import re
from pathlib import Path

from family import household
from family_site.simulate import MAILBOX

from .journey import Journey

NIA, NIA_MAIL, ANA, ANA_MAIL = 'Nia Hart', 'nia.hart@example.com', 'Ana Hart', 'ana.hart@example.com'


class SignUpJourney(Journey):
    def shot(self, page, name):
        folder = os.environ.get('FAMILY_JOURNEY_SHOTS')
        if folder:
            page.screenshot(path=str(Path(folder) / (name + '.png')), full_page=True)

    def mail_to(self, address, before):
        return self.sim.mail.mail_to(address, before)

    def test_from_the_front_page_to_signing_up_to_stopping(self):
        page = self.chrome.new_page(viewport={'width': 1280, 'height': 900})
        page.goto(self.sim.base + '/about/')
        self.shot(page, '1-front-page')
        page.click('header.ptop a.button:has-text("Sign up")')
        self.assertIn('/sign-up/', page.url)
        self.assertIn('Step 1 of 3', page.inner_text('form'))

        # The agreement is listed and its box starts unticked; without the tick the site mails nothing.
        self.assertGreaterEqual(page.locator('ol.agree li').count(), 4)
        self.assertFalse(page.is_checked('input[name=agree]'))
        before = len(self.sim.mail.messages)
        page.fill('#id_first_name', 'Nia')
        page.fill('#id_email', NIA_MAIL)
        page.click('label:has-text("We handle it")')
        self.shot(page, '2-sign-up')
        page.click('button:has-text("Mail me the code")')
        self.assertIn('Tick the box', page.inner_text('body'))
        self.assertEqual(self.mail_to(NIA_MAIL, before), [])
        self.assertNotIn(NIA, [person['name'] for person in household.load()[0]['people']])

        # With the tick the code is mailed, and still no account exists until it is typed.
        page.check('input[name=agree]')
        page.click('button:has-text("Mail me the code")')
        page.wait_for_selector('input[name=code]')
        self.assertIn('Step 2 of 3', page.inner_text('form'))
        self.assertEqual(len(self.mail_to(NIA_MAIL, before)), 1)
        page.goto(self.sim.base + '/')
        self.assertIn('/sign-in/', page.url)
        page.goto(self.sim.base + '/sign-up/code/')
        self.shot(page, '3-code')
        page.fill('input[name=code]', '000000')
        page.click('button:has-text("Create my account")')
        self.assertIn('not right', page.inner_text('body'))
        page.fill('input[name=code]', self.sim.code_from(NIA_MAIL, before))
        page.click('button:has-text("Create my account")')

        # The stand-in checkout charges nothing and says so.
        page.wait_for_selector('text=Nothing is charged')
        text = page.inner_text('body')
        self.assertIn('no payment account exists', text)
        self.shot(page, '4-checkout')
        page.click('button:has-text("Continue without paying")')

        # Their own details, then a relative added to the household.
        page.wait_for_selector('input[name=mailbox]')
        self.assertEqual(page.input_value('input[name=name]'), 'Nia')
        page.fill('input[name=name]', NIA)
        page.fill('input[name=city]', 'Sampleville')
        page.fill('input[name=state]', 'California')
        page.fill('input[name=emails]', 'nia.old@example.com')
        page.fill('input[name=mailbox]', NIA_MAIL)
        page.fill('input[name=smtp_server]', self.sim.mail.hostport)
        page.fill('input[name=app_password]', 'stand-in-app-password-1')
        page.click('button[type=submit]')
        self.wait_for(page, 'Finished.')
        page.goto(self.sim.base + '/relatives/add/')
        page.fill('input[name=name]', ANA)
        page.fill('input[name=city]', 'Sampleville')
        page.fill('input[name=state]', 'California')
        page.fill('input[name=emails]', 'ana.known@example.com')
        page.fill('input[name=approval_email]', ANA_MAIL)
        page.click('button[type=submit]')
        # A relative added on the site gets a folder name with a random four-character ending, read from their page.
        page.wait_for_url(re.compile(r'/people/ana-hart-[a-z2-9]{4}/$'))
        ana_page = page.url[len(self.sim.base):]

        # Sealed: none of the made-up households is visible to them.
        for path in ('/', '/team/', '/activity/', ana_page):
            page.goto(self.sim.base + path)
            body = page.inner_text('body')
            for other in ('Rivera', 'Nair', 'Cole', 'Avery'):
                self.assertNotIn(other, body, path + ' shows ' + other)
        page.goto(self.sim.base + '/people/maria-rivera/')
        self.assertIn('not found', page.inner_text('body').lower())
        page.goto(self.sim.base + '/activity/')
        self.assertIn('administrator can open Nia', page.inner_text('body'))
        self.shot(page, '5-activity')

        # The relative signs from the link mailed to their own address.
        before = len(self.sim.mail.messages)
        page.goto(self.sim.base + ana_page)
        page.click('button:has-text("Mail the approval link")')
        sent = self.mail_to(ANA_MAIL, before)
        self.assertTrue(sent, 'the approval link was not mailed to ' + ANA_MAIL)
        link = re.search(r'/approve/[\w-]+/', sent[-1]['body']).group(0)
        signer = self.chrome.new_page()
        signer.goto(self.sim.base + link)
        before = len(self.sim.mail.messages)
        signer.click('button:has-text("Mail me a 6-digit code")')
        signer.fill('input[name=code]', self.sim.code_from(ANA_MAIL, before))
        signer.fill('input[name=typed_name]', ANA)
        signer.check('input[name=agree]')
        self.shot(signer, '6-permission')
        signer.click('button:has-text("Sign")')
        signer.wait_for_selector('text=Thank you')
        self.assertTrue(household.find(household.load()[0], ANA).get('signed_on'))

        # Stop and delete is linked from the front page as plainly as Sign up.
        page.goto(self.sim.base + '/about/')
        self.assertTrue(page.locator('header.ptop a:has-text("Stop and delete")').is_visible())
        page.click('header.ptop a:has-text("Stop and delete")')
        self.assertIn('/leave/', page.url)
        self.assertIn('cannot be undone', page.inner_text('body'))
        self.shot(page, '7-stop')
        folder = Path(household.find(household.load()[0], ANA)['home'])
        page.click('button:has-text("Stop and delete everything")')
        self.assertIn('Tick the box', page.inner_text('body'))
        page.check('input[name=confirm]')
        page.click('button:has-text("Stop and delete everything")')
        page.wait_for_selector('text=records are deleted')
        self.shot(page, '8-stopped')
        names = [person['name'] for person in household.load()[0]['people']]
        self.assertNotIn(NIA, names)
        self.assertNotIn(ANA, names)
        self.assertIn('Maria Rivera', names)
        self.assertFalse(folder.exists())
        before = len(self.sim.mail.messages)
        page.goto(self.sim.base + '/sign-in/')
        page.fill('input[name=email]', NIA_MAIL)
        page.click('button[type=submit]')
        self.assertEqual(self.mail_to(NIA_MAIL, before), [])
        page.goto(self.sim.base + '/')
        self.assertIn('/sign-in/', page.url)
