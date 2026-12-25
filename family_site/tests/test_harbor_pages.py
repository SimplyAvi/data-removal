"""The Friendly progress look, read from the pages the site serves.

Intent (the family site redesign, new-look piece, approved plan look 1): every page uses the one frame. A signed-in
page has a top bar that changes per role, a heading that says what the page is for, and one next-step
box; a person's page shows the five-stage track Signed, Letters, Search, Removing, Watching. Before signing in, the
What this is, Plans and prices and Sign in pages carry the top bar. The site stays script-free.
The roles-access limits are unchanged: a menu offers a role only pages it can open.
"""

import re

from family_site.portal.models import Setting

from .support import OPERATOR_MAILBOX, SiteCase

STAGES = ['Signed', 'Letters', 'Search', 'Removing', 'Watching']


def menu(page):
    nav = re.search(r'<nav class="side".*?</nav>', page, re.S).group(0)
    return re.findall(r'<a class="item[^"]*" href="[^"]*">(?:<svg.*?</svg>)([^<]*)', nav)


class PublicPages(SiteCase):
    def test_the_three_pages_before_signing_in_have_the_top_bar_and_blue_hero(self):
        for path, heading in (('/about/', 'Take your family off the sites that sell them'), ('/plans/', 'Plans and prices'), ('/sign-in/', 'Welcome back')):
            page = self.client.get(path).content.decode()
            self.assertIn('<header class="ptop">', page, path)
            # The sign-in page carries its own heading inside its card, as the approved drawing shows.
            self.assertIn('class="card auth"' if path == '/sign-in/' else 'class="hero', page, path)
            self.assertIn(heading, page, path)
            for link in ('What this is', 'How it works', 'Plans and prices', 'Privacy'):
                self.assertIn(link, page, path)
            self.assertIn('Sign in', page)
            self.assertNotIn('<nav class="side"', page, 'a visitor has no signed-in role menu')

    def test_what_this_is_says_the_numbers_the_project_holds(self):
        page = self.client.get('/about/').content.decode()
        self.assertIn('8</b><span>people-search sites', page)  # family_site/portal/brokers.py lists eight
        self.assertIn('About 900', page)  # the README: nearly 900 companies

    def test_plans_show_the_price_the_administrator_set_and_say_so_when_none_is_set(self):
        self.assertIn('Price set by the administrator', self.client.get('/plans/').content.decode())
        Setting.objects.create(key='we_handle_price', value='2')
        self.assertIn('$2 <small>a month</small>', self.client.get('/plans/').content.decode())

    def test_a_signed_in_visitor_reading_a_public_page_keeps_the_top_bar_and_gets_a_way_home(self):
        admin = self.sign_in(OPERATOR_MAILBOX)
        page = admin.get('/plans/').content.decode()
        self.assertIn('<header class="ptop">', page)
        self.assertIn('Open my home', page)

    def test_a_missing_page_answers_in_the_site_frame_with_a_way_back(self):
        # Intent: the request to remake every page that still read as bare black and white; a missing page, or one a
        # role may not open, answered with the framework's unstyled Not Found text.
        reply = self.client.get('/no-such-page/')
        self.assertEqual(reply.status_code, 404)
        page = reply.content.decode()
        self.assertIn('<header class="ptop">', page)
        self.assertIn('This page is not here', page)
        self.assertIn('href="/sign-in/"', page)
        reply = self.sign_in(OPERATOR_MAILBOX).get('/people/nobody-here/')
        self.assertEqual(reply.status_code, 404)
        page = reply.content.decode()
        self.assertIn('<nav class="side"', page)
        self.assertIn('This page is not here', page)
        self.assertIn('Open my home', page)


class SideMenuPerRole(SiteCase):
    def setUp(self):
        super().setUp()
        self.sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com')
        self.sam.post('/people/%s/invite/' % self.slug('Maria Rivera'), {'email': 'maria.view@example.com'})
        self.admin = self.sign_in(OPERATOR_MAILBOX)
        self.viewer = self.sign_in('maria.view@example.com')

    def test_the_administrator_menu_runs_the_site(self):
        labels = menu(self.admin.get('/').content.decode())
        self.assertEqual(labels[:6], ['Overview', 'Households', 'People and access', 'Weekly run', 'Mail setup', 'Settings'])
        self.assertIn('Avery Example', labels)

    def test_the_member_menu_is_their_household_and_offers_no_site_controls(self):
        labels = menu(self.sam.get('/').content.decode())
        self.assertEqual(labels, ['Home', 'Rivera household', 'Forms to fill in', 'Calls and mail', 'Helpers and viewers', 'Activity', 'Stop and delete'])
        self.assertNotIn('Weekly run', labels)

    def test_the_relative_menu_is_their_own_results_and_no_people_or_site_pages(self):
        labels = menu(self.viewer.get('/').content.decode())
        self.assertEqual(labels, ['My results', 'Proof', 'My permission', 'Activity'])

    def test_every_menu_link_a_role_is_offered_opens_for_that_role(self):
        for client in (self.admin, self.sam, self.viewer):
            page = client.get('/').content.decode()
            nav = re.search(r'<nav class="side".*?</nav>', page, re.S).group(0)
            for href in re.findall(r'<a class="item[^"]*" href="([^"#]*)', nav):
                self.assertEqual(client.get(href).status_code, 200, href)

    def test_the_relative_home_names_no_other_person_but_themselves(self):
        page = self.viewer.get('/').content.decode()
        self.assertIn('Maria Rivera', page)
        for hidden in ('Sam Rivera', 'Avery Example'):
            self.assertNotIn(hidden, page)


class FrameOnEveryHome(SiteCase):
    def setUp(self):
        super().setUp()
        self.sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com')

    def test_each_role_home_has_a_welcome_band_a_next_step_and_no_script(self):
        for client in (self.sign_in(OPERATOR_MAILBOX), self.sam):
            page = client.get('/').content.decode()
            self.assertIn('<div class="hero">', page)
            self.assertIn('class="next', page)
            self.assertIn('Next for you', page)
            self.assertNotIn('<script', page.lower())
            self.assertEqual(client.get('/').headers['Content-Security-Policy'], "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")

    def test_a_persons_page_shows_the_five_stage_track_and_the_one_next_step(self):
        page = self.sam.get('/people/%s/' % self.slug('Maria Rivera')).content.decode()
        track = re.search(r'<ol class="stepper".*?</ol>', page, re.S).group(0)
        self.assertEqual(re.findall(r'</i>([A-Za-z]+)</li>', track), STAGES)
        self.assertIn('Get Maria&#x27;s approval', page)
        self.assertIn('Now · step 1 of 5', page)

    def test_the_home_list_shows_the_same_five_stages_for_each_person(self):
        page = self.sam.get('/').content.decode()
        row = re.search(r'<ol class="track".*?</ol>', page, re.S).group(0)
        self.assertEqual([word for word in re.findall(r'>(?:✓ )?([A-Za-z]+)</li>', row)], STAGES)
