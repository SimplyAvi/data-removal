"""Each role's home and a person's page in the Friendly progress look, walked in a real browser.

Intent (the family site redesign, new-look piece): the administrator, a member and a relative each sign in and reach a
home that opens with a page heading, one next step and their own top bar; a person's page shows the five stages
Signed, Letters, Search, Removing, Watching; the public pages carry the top bar; at phone width nothing runs off the
side, and the dark theme changes the colours. Made-up people only.
"""

from family_site.simulate import MAILBOX

from .journey import Journey

STAGES = ['Signed', 'Letters', 'Search', 'Removing', 'Watching']


class HarborJourney(Journey):
    def menu(self, page):
        return [text.strip() for text in page.locator('nav.side a.item').all_inner_texts()]

    def assert_fits(self, page, where):
        page.set_viewport_size({'width': 390, 'height': 800})
        self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 390, where + ' runs off the side at phone width')
        narrow = page.evaluate("() => [...document.querySelectorAll('.next > .t, .callout > .t')].map(e => e.getBoundingClientRect().width)")
        self.assertTrue(all(width > 200 for width in narrow), where + ' squeezes its next-step text into a thin column at phone width: ' + str(narrow))
        page.set_viewport_size({'width': 1280, 'height': 900})

    def test_each_role_home_then_a_person(self):
        admin, sam, maria = self.sign_in(MAILBOX), self.sign_in('sam.rivera@example.com'), self.sign_in('maria.rivera.view@example.com')

        # Administrator: the site's controls, households as progress only, and the weekly run to turn on.
        self.assertEqual(self.menu(admin)[:6], ['Overview', 'Households', 'People and access', 'Weekly run', 'Mail setup', 'Settings'])
        self.assertIn('ADMINISTRATOR', admin.inner_text('.hero .badge').upper())
        self.assertIn('next for you', admin.inner_text('.next').lower())
        self.assertIn('Households', admin.inner_text('#households'))
        admin.click('.family details.fold > summary')  # the administrator's home folds the one-card-a-person list
        self.assertIn('progress only', admin.inner_text('.family'))
        self.assertNotIn('Maria Rivera', admin.inner_text('body'))
        self.assert_fits(admin, 'the administrator home')

        # Member: their household, forms and calls, and their relatives with the five stages.
        self.assertEqual(self.menu(sam)[:2], ['Home', 'Rivera household'])
        self.assertNotIn('Weekly run', self.menu(sam))
        self.assertIn('Good', sam.inner_text('.hero h1'))
        self.assertIn('next for you', sam.inner_text('.next').lower())
        self.assert_fits(sam, 'the member home')
        sam.click('a.name:has-text("Maria Rivera")')
        steps = [text.split('\n')[-1].strip() for text in sam.locator('ol.stepper li').all_inner_texts()]
        self.assertEqual(steps, STAGES)
        self.assertIn('Maria Rivera', sam.inner_text('.hero h1'))
        self.assertIn('next for maria', sam.inner_text('.next').lower())
        self.assert_fits(sam, "a person's page")

        # Relative: only their own results, read only.
        self.assertEqual(self.menu(maria), ['My results', 'Proof', 'My permission', 'Activity'])
        self.assertIn('Maria, here is where your details stand', maria.inner_text('.hero h1'))
        self.assertIn('READ ONLY', maria.inner_text('.hero .badge').upper())
        self.assertNotIn('Sam Rivera', maria.inner_text('body'))
        self.assert_fits(maria, 'the relative home')
        maria.click('nav.side a:has-text("My permission")')
        self.assertIn(self.path(), maria.url)

        # Dark theme: the page ground changes.
        light = sam.evaluate('getComputedStyle(document.body).backgroundColor')
        sam.emulate_media(color_scheme='dark')
        self.assertNotEqual(sam.evaluate('getComputedStyle(document.body).backgroundColor'), light)

    def test_the_public_pages_before_signing_in(self):
        page = self.chrome.new_page(viewport={'width': 1280, 'height': 900})
        for path, words in (('/about/', 'Take your family off the sites that sell them'), ('/plans/', 'We handle it'), ('/sign-in/', 'Welcome back')):
            page.goto(self.sim.base + path)
            self.assertIn(words, page.inner_text('body'))
            self.assertEqual(page.locator('header.ptop a.button').count(), 2)
            self.assert_fits(page, path)
