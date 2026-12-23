"""The guided home and person pages, walked in a real browser the way a family member uses them.

Intent (the approved plan for the redesign, direction A, guided steps): the home page says what the project is for,
explains four steps (Find, Ask, Check, Stop) with this family's live counts, lists what needs the person, and groups
the family by household with a five-stage track; a person's page opens with the one next step over five steps with
the current one open, each step reachable and readable; recording a form as submitted still works and moves the page
along. Words are plain: no ISO dates, and the operator reads "you, who run this site". The site stays script-free,
so every press here is a fold-out, a tab, a filter or a link.
"""

import re
from datetime import date

from family_site.simulate import MAILBOX

from .journey import Journey

FBC = '#removal-fastbackgroundcheck'
ISO_DATE = re.compile(r'\b\d{4}-\d{2}-\d{2}\b')


class GuidedJourney(Journey):
    def visible_people(self, page):
        return page.locator('.member:visible .name').all_inner_texts()

    def test_home_then_a_person_then_each_step_then_a_form_recorded_as_submitted(self):
        self.brokers.list_fastbackgroundcheck()
        sam = self.sign_in('sam.rivera@example.com')

        # Home: what the project is for, four steps with live numbers, and the family by household.
        self.assertIn('asks every data broker to delete your family', sam.inner_text('.hero'))
        self.assertEqual(sam.locator('.how label.tab').count(), 4)
        self.assertIn('looks them up on 8 people-search sites', sam.inner_text('#panel-1'))
        self.assertIn('0 of 4 people searched so far', sam.inner_text('#panel-1'))
        self.assertIn("sam rivera's household", sam.inner_text('.filter').lower())
        self.assertEqual(sam.locator('.member').count(), 4)
        self.assertEqual(sam.locator('.member ol.track li').count(), 4 * 5)

        # Each of the four steps opens its own panel, and only that one.
        for number, words in ((2, 'The letters tool writes a real deletion'), (3, 'A broker saying deleted is not proof'),
                              (4, 'Each person gets a checklist'), (1, 'Each person\'s page has Search the brokers')):
            sam.click('label[for=how-%d]' % number)
            self.assertIn(words, sam.inner_text('#panel-%d' % number))
            self.assertEqual(sam.locator('.how .panel:visible').count(), 1)

        # Needs you lists a person for each condition the site already computes; the filter keeps only those people.
        needs = sam.inner_text('.needs')
        self.assertIn('Tom Rivera', needs)
        self.assertIn('signed the earlier permission', needs)
        everyone = self.visible_people(sam)
        sam.click('label[for=f-needs]')
        needing = self.visible_people(sam)
        self.assertLess(len(needing), len(everyone))
        self.assertIn('Tom Rivera', needing)
        sam.click('label[for=f-all]')
        self.assertEqual(self.visible_people(sam), everyone)
        self.assertIsNone(ISO_DATE.search(sam.inner_text('body')), 'a date reads as an ISO date')

        # A person: the one next step, five steps, the next one open.
        sam.click('a.name:has-text("Maria Rivera")')
        self.assertIn('next for maria', sam.inner_text('.next').lower())
        self.assertEqual(sam.locator('details.step').count(), 5)
        self.assertEqual(sam.locator('details.step[open]').count(), 1)
        self.assertTrue(sam.locator('details.step.now[open]').count() == 1, 'the current step starts open')
        self.assertIsNone(ISO_DATE.search(sam.inner_text('body')))

        # Each step opens and says its own thing; the steps reach the other pages.
        self.open_step(sam, 1)
        self.assertIn('Signed ', sam.inner_text('#step-1'))
        self.open_step(sam, 2)
        self.assertIn('Letters to brokers', sam.inner_text('#step-2 summary'))
        self.open_step(sam, 3)
        self.assertIn('Not searched yet', sam.inner_text('#step-3'))
        self.open_step(sam, 5)
        sam.click('#step-5 a:has-text("Open the steps")')
        self.assertIn('Stop calls, texts and mail', sam.inner_text('h1'))

        # Step 3 searches; the found listings appear in step 4, and the home page counts them.
        self.search(sam)
        self.wait_for(sam, 'TruePeopleSearch asks you to confirm you are a person.')
        self.brokers.answer_check()
        self.wait_for(sam, 'Finished.')
        sam.goto(self.sim.base + '/people/maria-rivera/')
        self.open_step(sam, 4)
        self.assertIn('0 of 6 gone.', sam.locator('#removals').inner_text())

        # Recording a form as submitted: the form sheet opens, the button records it, and the page says so.
        sam.click(FBC + ' summary')
        sam.click(FBC + ' button:has-text("I submitted it")')
        self.assertIn('Recorded the FastBackgroundCheck form as submitted for Maria.', sam.inner_text('body'))
        self.open_step(sam, 4)
        self.assertIn('Removal sent ' + date.today().strftime('%B ') + str(date.today().day), sam.locator(FBC).inner_text())
        self.assertIsNone(ISO_DATE.search(sam.inner_text('body')))
        sam.goto(self.sim.base + '/')
        self.assertIn('6 listings found', sam.inner_text('label[for=how-1]'))

    def test_the_operator_reads_you_who_run_this_site_and_the_weekly_run_line(self):
        avery = self.sign_in(MAILBOX)
        text = avery.inner_text('body')
        self.assertIn('you, who run this site', text)
        self.assertNotIn('operator', text.lower())
        self.assertIn('Weekly run', text)
        self.assertIn('The weekly run is off.', avery.inner_text('#weekly-run'))
        self.assertIsNone(ISO_DATE.search(text))
        self.assertGreaterEqual(avery.locator('.member').count(), 10)
