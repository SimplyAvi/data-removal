"""The Stop calls, texts and mail page for each person.

Intent: the stop-page brief. A member opens a person's page, sees every step with what it stops, its price, its
official link and who does it, and presses Done to record the date in household.json beside the 17 old steps. Phone-only
steps go to the person as one page, printed or mailed, and either side may mark them. A relative who signed the
earlier, brokers-only permission has the company-facing steps shown as waiting; the member mails each of them a new
approval link, and the steps open once they sign again. Nothing that reaches a company runs without that signature.
"""

import re

from django.core import mail
from django.test import Client

from family import form, household
from family_site.portal.models import PhoneLink

from .support import SiteCase, code_in


class StopPageTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com')
        self.page = '/people/%s/stop/' % self.slug('Maria Rivera')

    def sign_old(self, name='Maria Rivera'):
        """Maria signed before the wider permission existed: a date, no wording number."""
        with household.edit() as data:
            person = household.find(data, name)
            person['signed_on'] = '2026-06-01'
            person['signed_file'] = ''
            person.pop('signed_scope', None)

    def sign_by_link(self):
        mail.outbox.clear()
        self.sam.post('/people/%s/approval/' % self.slug('Maria Rivera'))
        link = re.search(r'/approve/[\w-]+/', mail.outbox[0].body).group(0)
        mail.outbox.clear()
        client = Client()
        client.post(link, {'step': 'code'})
        return client.post(link, {'code': code_in(mail.outbox[-1]), 'typed_name': 'Maria Rivera', 'agree': 'on'})

    def test_the_page_shows_what_each_step_stops_its_price_link_and_who_does_it(self):
        self.sign_by_link()
        html = self.sam.get(self.page).content.decode()
        for words in ('California DROP', 'Catalog Choice', 'Truecaller unlisting', 'Freeze credit at three bureaus',
                      'Stops', 'Price', 'Who does it', 'Official link', 'The person, on their phone', 'The member, on the web',
                      'https://consumer.drop.privacy.ca.gov', '$8 online or $9 by mail, for 10 years'):
            self.assertIn(words, html)

    def test_done_records_the_date_beside_the_old_steps_and_clear_removes_it(self):
        self.sign_by_link()
        with household.edit() as data:
            household.find(data, 'Maria Rivera')['checklist']['freeze-credit'] = '2026-10-05'
        self.sam.post(self.page + 'mark/', {'step': 'truecaller', 'action': 'done'})
        record = self.person('Maria Rivera')['checklist']
        self.assertEqual(record, {'freeze-credit': '2026-10-05', 'truecaller': household.today()})
        self.assertContains(self.sam.get(self.page), 'Done ' + household.today())
        self.sam.post(self.page + 'mark/', {'step': 'truecaller', 'action': 'undo'})
        self.assertEqual(self.person('Maria Rivera')['checklist'], {'freeze-credit': '2026-10-05'})

    def test_saving_their_carrier_and_mail_choices_changes_which_steps_apply(self):
        self.sign_by_link()
        self.assertNotContains(self.sam.get(self.page), 'T-Mobile Scam Shield')
        # A browser sends the page's own token; the plain test client would skip the check that failed the real Save.
        strict = Client(enforce_csrf_checks=True)
        strict.cookies = self.sam.cookies
        profile_form = self.sam.get(self.page).content.decode().split('stop/profile/')[1].split('</form>')[0]
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', profile_form).group(1)
        reply = strict.post(self.page + 'profile/', {'carrier': 'tmobile', 'phone_os': 'iphone', 'landline': 'on', 'mail_for': 'deceased',
                                                      'csrfmiddlewaretoken': token})
        self.assertEqual(reply.status_code, 302)
        self.assertEqual(strict.post(self.page + 'profile/', {'carrier': 'verizon'}).status_code, 403)
        html = self.sam.get(self.page).content.decode()
        for words in ('T-Mobile Scam Shield', 'T-Mobile privacy switches', 'Landline: *77', 'DMAchoice Deceased Do Not Contact list', 'Screen unknown callers, set to Ask Reason'):
            self.assertIn(words, html)
        self.assertNotIn('Android: call screening', html)

    def test_a_relative_on_the_old_permission_waits_and_cannot_be_marked_done(self):
        self.sign_old()
        html = self.sam.get(self.page).content.decode()
        self.assertIn('Waiting for a signature', html)
        self.sam.post(self.page + 'mark/', {'step': 'catalog-choice', 'action': 'done'})
        self.assertNotIn('catalog-choice', self.person('Maria Rivera')['checklist'])
        self.sam.post(self.page + 'mark/', {'step': 'truecaller', 'action': 'done'})
        self.assertIn('truecaller', self.person('Maria Rivera')['checklist'])

    def test_a_new_link_goes_to_each_signed_relative_and_signing_again_opens_the_steps(self):
        self.sign_old()
        mail.outbox.clear()
        reply = self.sam.post('/approvals/again/', follow=True)
        self.assertContains(reply, 'Maria Rivera')
        self.assertEqual([m.to for m in mail.outbox], [['maria@example.com']])
        self.assertIn('wider permission', mail.outbox[0].subject)
        link = re.search(r'/approve/[\w-]+/', mail.outbox[0].body).group(0)
        mail.outbox.clear()
        client = Client()
        page = client.get(link).content.decode()
        self.assertIn('stop marketing calls, texts and mail', page)
        client.post(link, {'step': 'code'})
        client.post(link, {'code': code_in(mail.outbox[-1]), 'typed_name': 'Maria Rivera', 'agree': 'on'})
        self.assertEqual(self.person('Maria Rivera')['signed_scope'], form.SCOPE)
        self.sam.post(self.page + 'mark/', {'step': 'catalog-choice', 'action': 'done'})
        self.assertEqual(self.person('Maria Rivera')['checklist'], {'catalog-choice': household.today()})
        mail.outbox.clear()
        self.assertContains(self.sam.post('/approvals/again/', follow=True), 'Nobody needs to sign again')
        self.assertEqual(mail.outbox, [])

    def test_a_paper_scan_opens_the_company_steps_only_when_ticked_as_the_wider_wording(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.sign_old()
        scan = lambda: SimpleUploadedFile('scan.pdf', b'%PDF-1.4 made up', content_type='application/pdf')
        self.sam.post('/people/%s/scan/' % self.slug('Maria Rivera'), {'scan': scan()})
        self.assertEqual(self.person('Maria Rivera')['signed_scope'], 1)
        self.sam.post(self.page + 'mark/', {'step': 'catalog-choice', 'action': 'done'})
        self.assertNotIn('catalog-choice', self.person('Maria Rivera')['checklist'])
        self.sam.post('/people/%s/scan/' % self.slug('Maria Rivera'), {'scan': scan(), 'wider': 'on'})
        self.assertEqual(self.person('Maria Rivera')['signed_scope'], form.SCOPE)
        self.sam.post(self.page + 'mark/', {'step': 'catalog-choice', 'action': 'done'})
        self.assertIn('catalog-choice', self.person('Maria Rivera')['checklist'])

    def test_the_phone_page_is_mailed_printed_and_marked_by_the_person_without_signing_in(self):
        self.sign_by_link()
        mail.outbox.clear()
        self.sam.post(self.page + 'phone/send/')
        self.assertEqual(mail.outbox[0].to, ['maria@example.com'])
        self.assertIn('Truecaller unlisting', mail.outbox[0].body)
        self.assertNotIn('Catalog Choice', mail.outbox[0].body)
        link = re.search(r'/phone/[\w-]+/', mail.outbox[0].body).group(0)
        stranger = Client()
        self.assertContains(stranger.get(link), 'Your phone steps')
        stranger.post(link, {'step': 'truecaller', 'action': 'done'})
        stranger.post(link, {'step': 'catalog-choice', 'action': 'done'})
        self.assertEqual(self.person('Maria Rivera')['checklist'], {'truecaller': household.today()})
        printed = self.sam.get(self.page + 'phone/').content.decode()
        self.assertIn('Truecaller unlisting', printed)
        self.assertNotIn('Catalog Choice', printed)

    def test_the_phone_page_is_mailed_at_most_three_times_a_day(self):
        self.sign_by_link()
        for _ in range(4):
            self.sam.post(self.page + 'phone/send/')
        self.assertEqual(PhoneLink.objects.count(), 3)

    def test_a_refused_phone_page_mail_keeps_no_link_and_does_not_use_up_the_day(self):
        from unittest import mock
        from family_site.portal.mail import MailError
        self.sign_by_link()
        with mock.patch('family_site.portal.views_stop.notify.phone_page', side_effect=MailError('refused')):
            for _ in range(4):
                self.sam.post(self.page + 'phone/send/')
        self.assertEqual(PhoneLink.objects.count(), 0)
        self.sam.post(self.page + 'phone/send/')
        self.assertEqual(PhoneLink.objects.count(), 1)

    def test_a_phone_link_that_expired_or_was_never_sent_shows_nothing(self):
        self.sign_by_link()
        self.assertEqual(Client().get('/phone/not-a-real-link/').status_code, 404)
        self.sam.post(self.page + 'phone/send/')
        from django.utils import timezone
        PhoneLink.objects.update(expires=timezone.now())
        link = re.search(r'/phone/[\w-]+/', mail.outbox[-1].body).group(0)
        self.assertEqual(Client().get(link).status_code, 404)

    def test_only_someone_who_manages_the_person_can_open_or_mark_their_page(self):
        self.sign_by_link()
        self.make_member('dana@example.com', 'Dana Cole')
        dana = self.sign_in('dana@example.com')
        self.assertEqual(dana.get(self.page).status_code, 404)
        dana.post(self.page + 'mark/', {'step': 'truecaller', 'action': 'done'})
        self.assertEqual(self.person('Maria Rivera')['checklist'], {})
        self.assertEqual(Client().get(self.page).status_code, 302)
