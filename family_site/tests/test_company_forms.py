"""Forms a household member submits on a company's own site, listed and recorded on the family site.

Intent: the family site lists each household member's forms waiting and records one as submitted in that
member's own letters folder, so nobody needs the terminal for it. The letters tool's own output and forms
page say to run its sent, which looks in the tool's default folder.

Intent, asked next: a member marks a waiting form as demanding ID or not working from the same forms page, and the
mark lands in that person's own folder, as the letters tool's noid and formproblem do. The page used to say to leave
a form that demands ID waiting, so it stayed listed and counted with no way to close it.

Intent, asked after that: the page's opening is true both for a company with no email address and for one that
answered a letter by asking for its own form. It used to say that no letter can go to any company on the page.

Intent, a bug fixed after that: It demands ID on the form of a company whose letter bounced wrote a letter to the
address it bounced from. It now counts as a refusal, as for a company with no email address, and says why.

The form is real: the real letters tool writes a Verizon form request in the relative's folder, as the
checklist's carrier step does, and the site's buttons run the real letters tool's sent, noid and formproblem.
The household itself, and a signed relative's first letters, are made through the site with the stand-in
letters tool, which writes no Keychain entry.
"""

import contextlib
import html
import io
import json
import os
import re
import time
from pathlib import Path
from unittest import mock

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile

from family import upstream

from .support import HERE, SiteCase

PHONE = '+1 555 0100'
# Verizon publishes no privacy email in the carrier list shipped with the letters tool, so it goes on the forms page.
CARRIER = 'Verizon'
# Nothing listens here, so the letters tool's downloads fail at once and it uses the lists shipped with it.
NO_NETWORK = 'http://127.0.0.1:9'
# How Gmail reports an address that does not exist, which the letters tool reads as a bounce.
BOUNCE = 'Delivery Status Notification (Failure)\nAddress not found. The email account that you tried to reach does not exist.\n'


class FormsCase(SiteCase):
    signed = True

    def setUp(self):
        super().setUp()
        self.sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com')
        self.maria_slug = self.slug('Maria Rivera')
        if self.signed:
            self.upload_signed_form()
            self.write_mail_settings(self.slug('Sam Rivera'), 'sam@example.com')
            self.first_letters = self.sam.post('/people/%s/letters/' % self.maria_slug)['Location']
            self.assertRegex(self.first_letters, r'^/jobs/\d+/$')

        self.account = self.root / 'account'
        self.account.mkdir()
        env = {'HOME': str(self.account), 'NO_PROXY': '', 'no_proxy': ''}
        env.update({name: NO_NETWORK for name in ('HTTPS_PROXY', 'https_proxy', 'HTTP_PROXY', 'http_proxy')})
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop('FAMILY_UPSTREAM_SCRIPT')
        self.maria = self.person('Maria Rivera')
        self.tool('setup', lines=upstream.profile_lines(self.maria))
        self.tool('telecom', CARRIER, '--phone', PHONE)
        [self.form] = [request for request in self.requests().values() if request.get('via') == 'form']

    def upload_signed_form(self):
        self.sam.post('/people/%s/scan/' % self.maria_slug, {'scan': SimpleUploadedFile('signed.pdf', b'%PDF-1.4 signed paper form')})

    def requests(self):
        return json.loads((Path(self.maria['home']) / 'state.json').read_text(encoding='utf-8'))['requests']

    def text(self, client, path):
        reply = client.get(path)
        self.assertEqual(reply.status_code, 200, path)
        return reply.content.decode()

    def tool(self, *argv, lines=()):
        """The real letters tool in Maria's own folder, through the family launcher, as the site runs it."""
        with contextlib.redirect_stdout(io.StringIO()):
            upstream.run(Path(self.maria['home']), list(argv), list(lines), extra_env=upstream.sender_env(self.maria))

    def press(self, page, ref, label):
        """Press one form's button as a browser does: that form's fields, sent where the button points."""
        [(action, fields)] = [found for found in re.findall(r'<form method="post" action="([^"]+)">(.*?)</form>', page, re.S)
                              if 'name="ref" value="' + ref + '"' in found[1]]
        attributes = dict(re.findall(r'(\w+)="([^"]*)"', re.search(r'<button([^>]*)>' + re.escape(label) + '</button>', fields).group(1)))
        data = {'ref': ref}
        if 'name' in attributes:
            data[attributes['name']] = attributes['value']
        reply = self.sam.post(html.unescape(attributes.get('formaction', action)), data, follow=True)
        self.assertEqual(reply.status_code, 200)
        return reply.content.decode()


class RecordAFormJourneyTests(FormsCase):
    def test_a_member_finds_their_relatives_form_and_records_it_in_her_own_folder(self):
        household = self.text(self.sam, '/')
        link = re.search(r'<a href="([^"]+)">1 form to fill in</a>', household)
        self.assertIsNotNone(link, household)
        forms_page = link.group(1)
        pointer = 'href="' + forms_page + '">Open the forms page</a>'
        self.assertIn(pointer, self.text(self.sam, self.first_letters))
        self.assertIn(pointer, self.text(self.sam, '/people/%s/' % self.maria_slug))

        page = self.text(self.sam, forms_page)
        tool_page = (Path(self.maria['home']) / 'outbox' / 'forms.html').read_text(encoding='utf-8')
        their_form = re.search(r'<a class="go" href="([^"]+)"[^>]*>Open their form</a>', tool_page).group(1)
        self.assertIn('class="co-name" aria-label="About ' + CARRIER + '">' + CARRIER + '</button>', page)
        self.assertIn('reference ' + self.form['ref'], page)
        self.assertIn('href="' + their_form + '"', page)
        self.assertIn(html.escape(self.form['body']), page)

        mail.outbox.clear()
        action = re.search(r'<form method="post" action="([^"]+)">', page).group(1)
        reply = self.sam.post(action, {'ref': self.form['ref']}, follow=True)
        recorded = self.requests()[self.form['ref']]
        self.assertEqual(recorded['state'], 'sent')
        self.assertGreater(recorded['due_at'], recorded['sent_at'])
        due = time.strftime('%Y-%m-%d', time.localtime(recorded['due_at']))
        after = reply.content.decode()
        self.assertIn('Recorded the ' + CARRIER + ' form as submitted for Maria. ' + CARRIER + ' has until ' + due + ' to answer.', after)
        self.assertIn('No forms wait for Maria.', after)
        self.assertNotIn('form to fill in', self.text(self.sam, '/'))
        self.assertEqual(mail.outbox, [])
        self.assertFalse((self.account / '.fuck_data_brokers').exists(), 'the letters tool used its default folder')


class MarkAFormJourneyTests(FormsCase):
    def test_a_member_marks_a_form_that_demands_id_and_one_that_does_not_work_in_her_own_folder(self):
        self.tool('telecom', 'AT&T', '--phone', PHONE)
        [at_t] = [ref for ref, request in self.requests().items() if request.get('via') == 'form' and ref != self.form['ref']]
        household = self.text(self.sam, '/')
        forms_page = re.search(r'<a href="([^"]+)">2 forms to fill in</a>', household).group(1)
        page = self.text(self.sam, forms_page)
        self.assertIn('If a form demands a photo of ID, do not send one: press <strong>It demands ID</strong>.', page)

        mail.outbox.clear()
        after = self.press(page, self.form['ref'], 'It demands ID')
        self.assertEqual(self.requests()[self.form['ref']]['state'], 'id_wall')
        self.assertIn('Recorded that the ' + CARRIER + ' form demands ID for Maria. ' + CARRIER + ' takes requests only through that form, so this '
                      'counts as a refusal. A complaint can go to the California Privacy Protection Agency. File at '
                      '<a href="https://cppa.ca.gov/webapplications/complaint">https://cppa.ca.gov/webapplications/complaint</a>', after)
        self.assertNotIn('reference ' + self.form['ref'], after)

        after = self.press(after, at_t, 'It does not work')
        self.assertEqual(self.requests()[at_t]['state'], 'form_blocked')
        self.assertIn("Recorded that the AT&T form does not work for Maria. The request is on hold, because there is no email thread "
                      "with AT&T to follow up on. Look on AT&T's privacy page for another way to ask.", html.unescape(after))
        self.assertIn('No forms wait for Maria.', after)
        self.assertNotIn('form to fill in', self.text(self.sam, '/'))
        history = html.unescape(self.text(self.sam, '/people/%s/history/' % self.maria_slug))
        self.assertIn('Its only form asks for an ID document', history)
        self.assertIn('On hold: its form needs a person', history)
        self.assertEqual(mail.outbox, [])
        self.assertFalse((self.account / '.fuck_data_brokers').exists(), 'the letters tool used its default folder')


class EmailedCompanyFormTests(FormsCase):
    """A company already written to by email that answers "use our form" puts the request on the forms page, as the
    weekly run's inbox reading does. Then the letters tool writes a letter instead of a refusal or a hold. A bounce
    puts it there too, and then no letter can go to the company."""

    def answered_a_letter(self, company, answer):
        """A letter to the company, recorded as sent, and its answer read by the letters tool. Returns the reference."""
        self.tool('letters', '--match', company, '--limit', '1', lines=['y', 'y'])
        [ref] = [ref for ref, request in self.requests().items() if request['state'] == 'draft' and request.get('via') != 'form']
        reply = self.root / (ref + '.txt')
        reply.write_text(answer, encoding='utf-8')
        self.tool('sent', ref)
        self.tool('reply', ref, str(reply))
        self.assertEqual(self.requests()[ref]['state'], 'form')
        return ref

    def asked_for_their_form(self, company):
        return self.answered_a_letter(company, 'Thank you for contacting ' + company + '. To process your request, please submit it '
                                               'through our online form at our privacy center. We cannot process requests sent by email.\n')

    def test_each_card_says_whether_a_letter_already_went_to_that_company(self):
        acxiom = self.asked_for_their_form('Acxiom')
        # A bounce also moves the request to the company's form; it neither asked for the form nor has no address.
        equifax = self.answered_a_letter('Equifax Information', BOUNCE)
        forms_page = re.search(r'<a href="([^"]+)">3 forms to fill in</a>', self.text(self.sam, '/')).group(1)
        opening, *cards = html.unescape(self.text(self.sam, forms_page)).split('<div class="card">')
        card = {re.search(r'class="co-name"[^>]*>(.*?)</button>', each).group(1): each for each in cards}
        self.assertEqual(sorted(card), ['Acxiom LLC', 'Equifax Information Services LLC', CARRIER])
        self.assertIn('reference ' + acxiom, card['Acxiom LLC'])
        self.assertIn('reference ' + equifax, card['Equifax Information Services LLC'])

        self.assertIn("Each company here takes Maria's request through its own form.", opening)
        self.assertNotIn('no letter can go', opening)
        self.assertIn(CARRIER + ' takes requests only through this form, so no letter can go to them.', card[CARRIER])
        self.assertIn("Acxiom LLC answered Maria's letter by asking for this form.", card['Acxiom LLC'])
        self.assertNotIn('no letter can go', card['Acxiom LLC'])
        for claim in ('no letter can go', 'letter by asking for this form'):
            self.assertNotIn(claim, card['Equifax Information Services LLC'])

    def test_each_mark_writes_a_letter_that_waits_to_be_sent(self):
        acxiom, equifax = self.asked_for_their_form('Acxiom'), self.asked_for_their_form('Equifax Information')
        page = self.text(self.sam, '/people/%s/forms/' % self.maria_slug)
        mail.outbox.clear()

        after = self.press(page, acxiom, 'It demands ID')
        self.assertIn('Recorded that the Acxiom LLC form demands ID for Maria. A letter to Acxiom LLC that declines to send ID is '
                      'written and waits to be sent.', after)
        after = self.press(after, equifax, 'It does not work')
        self.assertIn('Recorded that the Equifax Information Services LLC form does not work for Maria. A letter to Equifax '
                      'Information Services LLC that says their form does not work is written and waits to be sent.', after)

        queued = json.loads((Path(self.maria['home']) / 'state.json').read_text(encoding='utf-8'))['mail']
        self.assertEqual(sorted((item['ref'], item['label']) for item in queued),
                         sorted([(acxiom, 'answer-wants_id'), (equifax, 'answer-form_broken')]))
        self.assertIn('reference ' + self.form['ref'], after)
        self.assertNotIn('reference ' + acxiom, after)
        self.assertNotIn('reference ' + equifax, after)
        self.assertEqual(mail.outbox, [])

    def test_it_demands_id_after_a_bounce_counts_as_a_refusal_and_writes_no_letter(self):
        equifax = self.answered_a_letter('Equifax Information', BOUNCE)
        forms_page = re.search(r'<a href="([^"]+)">2 forms to fill in</a>', self.text(self.sam, '/')).group(1)
        page = self.text(self.sam, forms_page)
        self.assertIn('reference ' + equifax, page)
        mail.outbox.clear()

        after = self.press(page, equifax, 'It demands ID')
        # Which regulator, and its links, is the marking journey's test to state.
        self.assertIn("Recorded that the Equifax Information Services LLC form demands ID for Maria. Maria's letter to Equifax "
                      'Information Services LLC bounced, so no letter can go to them and this counts as a refusal. A complaint can '
                      'go to ', html.unescape(after))
        state = json.loads((Path(self.maria['home']) / 'state.json').read_text(encoding='utf-8'))
        self.assertEqual(state['requests'][equifax]['state'], 'id_wall')
        self.assertEqual([item for item in state.get('mail', []) if item['ref'] == equifax], [])
        self.assertNotIn('reference ' + equifax, after)
        self.assertIn('reference ' + self.form['ref'], after)
        self.assertIn('Its only form asks for an ID document', html.unescape(self.text(self.sam, '/people/%s/history/' % self.maria_slug)))
        self.assertEqual(mail.outbox, [])


class FormReminderTests(FormsCase):
    # The site's first letters come from the stand-in letters tool, whose requests carry no law, and the real tool's
    # chase reads the law of every request in the folder. So the signed form is recorded without sending them.
    signed = False

    def test_a_reminder_form_still_says_no_letter_can_go_to_a_company_without_an_email_address(self):
        """A form that went in and got no answer comes back as a reminder form, carrying the time the first form went in."""
        self.upload_signed_form()
        self.tool('sent', self.form['ref'])
        state_file = Path(self.maria['home']) / 'state.json'
        state = json.loads(state_file.read_text(encoding='utf-8'))
        state['requests'][self.form['ref']]['due_at'] = int(time.time()) - 1  # the time Verizon had to answer has run out
        state_file.write_text(json.dumps(state), encoding='utf-8')
        self.tool('chase')
        self.assertTrue(self.requests()[self.form['ref']]['reminded'])

        page = html.unescape(self.text(self.sam, '/people/%s/forms/' % self.maria_slug))
        self.assertIn('reminder · reference ' + self.form['ref'], page)
        self.assertIn(CARRIER + ' takes requests only through this form, so no letter can go to them.', page)
        self.assertNotIn('letter by asking for this form', page)


class WhoCanRecordTests(FormsCase):
    def test_another_household_and_a_viewer_can_neither_see_nor_record_the_form(self):
        with mock.patch.dict(os.environ, {'FAMILY_UPSTREAM_SCRIPT': str(HERE / 'letters.py')}):
            dana = self.make_member('dana@example.com', 'Dana Cole')
        self.sam.post('/people/%s/invite/' % self.maria_slug, {'email': 'maria.view@example.com'})
        viewer = self.sign_in('maria.view@example.com')
        for client in (dana, viewer):
            self.assertEqual(client.get('/people/%s/forms/' % self.maria_slug).status_code, 404)
            self.assertEqual(client.post('/people/%s/forms/submitted/' % self.maria_slug, {'ref': self.form['ref']}).status_code, 404)
            for problem in ('id', 'broken'):
                reply = client.post('/people/%s/forms/problem/' % self.maria_slug, {'ref': self.form['ref'], 'problem': problem})
                self.assertEqual(reply.status_code, 404)
        self.assertNotIn('form to fill in', self.text(viewer, '/'))
        self.assertEqual(self.requests()[self.form['ref']]['state'], 'draft')


class UnsignedRelativeTests(FormsCase):
    """Setup from Terminal drafts a relative's first batch, its form requests included, before their signed form is
    recorded, and keeps it back until then (family/README.md, A relative's first letters). The site keeps their forms
    back by the same rule."""

    signed = False

    def test_a_relatives_forms_wait_on_the_site_until_their_signed_form_is_recorded(self):
        self.assertNotIn('form to fill in', self.text(self.sam, '/'))
        self.assertNotIn('Open the forms page', self.text(self.sam, '/people/%s/' % self.maria_slug))
        page = self.text(self.sam, '/people/%s/forms/' % self.maria_slug)
        self.assertNotIn(self.form['ref'], page)
        self.assertIn("Nothing is submitted for Maria until Maria's signed form is recorded.", html.unescape(page))

        reply = self.sam.post('/people/%s/forms/submitted/' % self.maria_slug, {'ref': self.form['ref']}, follow=True)
        self.assertIn("Nothing was recorded. Maria's signed form is not recorded yet", html.unescape(reply.content.decode()))
        for problem in ('id', 'broken'):
            reply = self.sam.post('/people/%s/forms/problem/' % self.maria_slug, {'ref': self.form['ref'], 'problem': problem}, follow=True)
            self.assertIn("Nothing was recorded. Maria's signed form is not recorded yet", html.unescape(reply.content.decode()))
        self.assertEqual(self.requests()[self.form['ref']]['state'], 'draft')

        self.upload_signed_form()
        self.assertIn('1 form to fill in', self.text(self.sam, '/'))
        self.assertIn('reference ' + self.form['ref'], self.text(self.sam, '/people/%s/forms/' % self.maria_slug))
