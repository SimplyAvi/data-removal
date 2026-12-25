"""A new person's whole stay, walked in a real browser against the live site: the front page, Sign up, a plan, the password,
the permission signed, and Stop and delete.

Intent (the sign-up-plans piece of the family site plan, join answer open-signup): from the front page a stranger presses
Sign up, must tick the agreement before the site mails a code, picks We handle it, types the code and only then has an
account; the stand-in checkout says nothing is charged; they enter their details, add a relative who signs the
permission from the mailed link; they see none of the other households; and Stop and delete, linked from the front
page, ends every request, deletes the household's records and signs them out. Shared names (DAR-68), in the captain's
words: people-search results were keyed by first and last name, so "Ana Cole and Ana B Cole, in different households,
share one results entry, and either one's Stop and delete forgets both people's results"; here another household adds
Ana B Hart, and her results outlast the stop. The stop also takes the deleted people out of what a people-search pass
from before each person had a folder left in the shared one: its encrypted config goes, and its journal keeps only
another household's lines. And it removes the Chromium profile every pass keeps for each deleted person, with the
history of the people-search pages visited for them, while Ana B Hart and Maria Rivera keep theirs. Made-up people
only. Set FAMILY_JOURNEY_SHOTS to a folder to keep a picture of each page.
"""

import json
import os
import re
from pathlib import Path

from family import household, paths, ps_config, ps_install, ps_run, ps_state
from family_site.simulate import MAILBOX, SITE_PASSWORD

from . import tool_files
from .journey import Journey

NIA, NIA_MAIL, ANA, ANA_MAIL = 'Nia Hart', 'nia.hart@example.com', 'Ana Hart', 'ana.hart@example.com'


class SignUpJourney(Journey):
    def shot(self, page, name):
        folder = os.environ.get('FAMILY_JOURNEY_SHOTS')
        if folder:
            page.screenshot(path=str(Path(folder) / (name + '.png')), full_page=True)

    def mail_to(self, address, before):
        return self.sim.mail.mail_to(address, before)

    def visit_as_a_pass(self, profile, name):
        """Leave the Chromium profile a pass would: one that has opened a stand-in people-search page for the person."""
        context = self.playwright.chromium.launch_persistent_context(
            str(profile), channel='chrome', headless=True, ignore_https_errors=True,
            args=['--host-resolver-rules=MAP * ' + self.brokers.hostport])
        try:
            context.new_page().goto('https://www.fastpeoplesearch.com/name/' + name.lower().replace(' ', '-'))
        finally:
            context.close()

    def test_from_the_front_page_to_signing_up_to_stopping(self):
        page = self.chrome.new_page(viewport={'width': 1280, 'height': 900})
        page.goto(self.sim.base + '/about/')
        self.shot(page, '1-front-page')
        page.click('header.ptop a.button:has-text("Sign up")')
        self.assertIn('/sign-up/', page.url)
        self.assertIn('Your account\nnow', page.inner_text('.signup-steps'))  # the approved sign-up drawing: three steps, the first is now

        # Intent (the captain's choice on the sign-up password help): a green tick at 15 characters, with no script.
        mark = "() => getComputedStyle(document.querySelector('#id_password1 + .rule'), '::before').content"
        page.fill('#id_password1', 'short and swee')
        self.assertEqual(page.evaluate(mark), '"\u25cb"', 'fourteen characters are not enough')
        page.fill('#id_password1', 'sixteen chars ok')
        self.assertEqual(page.evaluate(mark), '"\u2713"')
        page.fill('#id_password1', '')

        # The agreement is listed and its box starts unticked; without the tick the site makes no account.
        self.assertGreaterEqual(page.locator('ol.agree li').count(), 4)
        self.assertFalse(page.is_checked('input[name=agree]'))
        before = len(self.sim.mail.messages)
        page.fill('#id_first_name', 'Nia')
        page.fill('#id_email', NIA_MAIL)
        page.fill('input[name=password1]', SITE_PASSWORD)
        page.fill('input[name=password2]', SITE_PASSWORD)
        page.click('label:has-text("We handle it")')
        self.shot(page, '2-sign-up')
        page.click('button:has-text("Create my account")')
        self.assertIn('Tick the box', page.inner_text('body'))
        self.assertEqual(self.mail_to(NIA_MAIL, before), [])
        self.assertNotIn(NIA, [person['name'] for person in household.load()[0]['people']])

        # With the tick the account exists at once, and the only mail is one confirm link.
        page.check('input[name=agree]')
        page.fill('input[name=password1]', SITE_PASSWORD)
        page.fill('input[name=password2]', SITE_PASSWORD)
        page.click('button:has-text("Create my account")')
        sent = self.mail_to(NIA_MAIL, before)
        self.assertEqual([message['subject'] for message in sent], ['Confirm your email address'])
        self.assertNotRegex(sent[0]['body'], r'\b\d{6}\b')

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
        page.fill('input[name=zip_code]', '94105')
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
        page.fill('input[name=zip_code]', '94105')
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
        signer.fill('input[name=typed_name]', ANA)
        signer.check('input[name=agree]')
        self.shot(signer, '6-permission')
        signer.click('button:has-text("Sign")')
        signer.wait_for_selector('text=Thank you')
        self.assertTrue(household.find(household.load()[0], ANA).get('signed_on'))

        # Sam's household adds Ana B Hart, whose first and last names are Ana's. The people-search pass visits real
        # sites, so the journey saves what it would: counts by folder name, and the tool's state in each one's folder.
        sam = self.sign_in('sam.rivera@example.com')
        sam.goto(self.sim.base + '/relatives/add/')
        sam.fill('input[name=name]', 'Ana B Hart')
        sam.fill('input[name=city]', 'Austin')
        sam.fill('input[name=state]', 'Texas')
        sam.fill('input[name=zip_code]', '78701')
        sam.fill('[name=emails]', 'ana.b.known@example.com')
        sam.fill('input[name=approval_email]', 'ana.b.hart@example.com')
        sam.click('form.card button')
        sam.wait_for_url(re.compile(r'/people/ana-b-hart-[a-z2-9]{4}/$'))
        ana_b_page = sam.url[len(self.sim.base):]
        anas = [household.find(household.load()[0], name)['slug'] for name in (ANA, 'Ana B Hart')]
        counts = {'found': 1, 'submitted': 1, 'confirmed': 0, 'needs_you': 0, 'needs_sites': []}
        state = {'optOuts': {'Spokeo': {'lastSuccess': '2026-12-01T10:00:00Z'}}}
        results = ps_run.load_results()
        results.setdefault('people', {}).update({slug: counts for slug in anas})
        ps_run.save_results(results)
        for slug in anas:
            paths.private_file(ps_install.person_home(slug) / 'state.json', json.dumps(state))
        # And what a pass from before each person had a folder left in the shared one: the encrypted config of everyone
        # who could run, and a journal naming each person it ran for.
        journal = [tool_files.HEADER, tool_files.result_line(NIA), tool_files.result_line('Maria Rivera'),
                   tool_files.result_line(ANA), tool_files.end_line(3)]
        tool_files.leave_shared_pass(ps_install.home_dir(), {'run-2026-12-01T15-00-00.jsonl': '\n'.join(journal) + '\n'})
        # The rest of what that pass left beside them: its run summary, an audit report, a page snapshot, the resume
        # checkpoint and the copy of the state kept before its last save.
        logs = ps_install.home_dir() / 'logs'
        paths.private_file(logs / 'run-2026-12-01T15-00-00.json', tool_files.run_summary(
            [tool_files.result_line(NIA), tool_files.result_line('Maria Rivera'), tool_files.result_line(ANA)]))
        paths.private_file(logs / 'audit-2026-12-01T15-00-00.md', tool_files.audit_report([NIA, 'Maria Rivera']))
        paths.private_file(logs / 'snapshots' / 'Spokeo-2026-12-01T15-00-01-000Z.png', 'a picture of a page')
        paths.private_file(ps_install.home_dir() / 'state.json.checkpoint', '{"phase":"generic","personIndex":0,"key":"Spokeo","index":3}\n')
        paths.private_file(ps_install.home_dir() / 'state.json.bak', json.dumps({
            'optOuts': {'Spokeo|' + NIA: {'lastSuccess': '2026-12-01T10:00:00Z'}, 'Spokeo|Maria Rivera': {'lastSuccess': '2026-12-01T10:00:00Z'}},
            'scans': {}}))
        # And the browser profile each one's passes used, made by Chrome visiting a people-search page for them.
        browser = Path(ps_config.build([self.person()])['profileDir'])
        profiles = {key: tool_files.PROFILES[key] for key in (
            'Nia Hart, 94105, nia.hart@example.com', 'Ana Hart, 94105, nia.hart@example.com',
            'Ana B Hart, 78701, sam.rivera@example.com', 'Maria Rivera, 62701, sam.rivera@example.com, 2175550143')}
        for key, name in profiles.items():
            self.visit_as_a_pass(browser / name, key.split(',')[0])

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
        self.assertNotIn(anas[0], ps_run.load_results()['people'])
        self.assertFalse(ps_install.person_home_path(anas[0]).exists())
        self.assertEqual(ps_run.load_results()['people'][anas[1]], counts)
        self.assertEqual(json.loads((ps_install.person_home_path(anas[1]) / 'state.json').read_text()), state)
        self.assertFalse(ps_state.shared_config().exists())
        self.assertEqual(ps_state.shared_journals()[0].read_text().splitlines(), [journal[0], journal[2], journal[4]])
        self.assertEqual(json.loads(ps_state.shared_summaries()[0].read_text())['succeeded'], [json.loads(tool_files.result_line('Maria Rivera'))])
        self.assertFalse((logs / 'audit-2026-12-01T15-00-00.md').exists())
        self.assertFalse(ps_state.shared_snapshots().exists())
        self.assertFalse(ps_state.shared_checkpoint().exists())
        self.assertEqual(json.loads(ps_state.shared_backup().read_text())['optOuts'], {'Spokeo|Maria Rivera': {'lastSuccess': '2026-12-01T10:00:00Z'}})
        self.assertEqual(sorted(path.name for path in browser.iterdir()), sorted(
            [profiles['Ana B Hart, 78701, sam.rivera@example.com'], profiles['Maria Rivera, 62701, sam.rivera@example.com, 2175550143']]))
        sam.goto(self.sim.base + ana_b_page)
        self.assertIn('Ana B Hart', sam.inner_text('h1'))
        page.goto(self.sim.base + '/sign-in/')
        page.fill('input[name=login]', NIA_MAIL)
        page.fill('input[name=password]', SITE_PASSWORD)
        page.click('button[type=submit]')
        self.assertIn('That email and password do not match.', page.inner_text('body'))
        page.goto(self.sim.base + '/')
        self.assertIn('/sign-in/', page.url)
