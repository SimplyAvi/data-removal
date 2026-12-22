"""Forms a household member submits on a company's own site, listed and recorded on the family site.

Intent: the family site lists each household member's forms waiting and records one as submitted in that
member's own letters folder, so nobody needs the terminal for it. The letters tool's own output and forms
page say to run its sent, which looks in the tool's default folder.

The form is real: the real letters tool writes a Verizon form request in the relative's folder, as the
checklist's carrier step does, and the site's button runs the real letters tool's sent. The household itself,
and a signed relative's first letters, are made through the site with the stand-in letters tool, which writes
no Keychain entry.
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


class FormsCase(SiteCase):
    signed = True

    def setUp(self):
        super().setUp()
        self.sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com')
        if self.signed:
            self.upload_signed_form()
            self.write_mail_settings('sam-rivera', 'sam@example.com')
            self.first_letters = self.sam.post('/people/maria-rivera/letters/')['Location']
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
        home, extra = Path(self.maria['home']), upstream.sender_env(self.maria)
        with contextlib.redirect_stdout(io.StringIO()):
            upstream.run(home, ['setup'], upstream.profile_lines(self.maria), extra_env=extra)
            upstream.run(home, ['telecom', CARRIER, '--phone', PHONE], [], extra_env=extra)
        [self.form] = [request for request in self.requests().values() if request.get('via') == 'form']

    def upload_signed_form(self):
        self.sam.post('/people/maria-rivera/scan/', {'scan': SimpleUploadedFile('signed.pdf', b'%PDF-1.4 signed paper form')})

    def requests(self):
        return json.loads((Path(self.maria['home']) / 'state.json').read_text(encoding='utf-8'))['requests']

    def text(self, client, path):
        reply = client.get(path)
        self.assertEqual(reply.status_code, 200, path)
        return reply.content.decode()


class RecordAFormJourneyTests(FormsCase):
    def test_a_member_finds_their_relatives_form_and_records_it_in_her_own_folder(self):
        household = self.text(self.sam, '/')
        link = re.search(r'<a href="([^"]+)">1 form to fill in</a>', household)
        self.assertIsNotNone(link, household)
        forms_page = link.group(1)
        pointer = 'href="' + forms_page + '">Open the forms page</a>'
        self.assertIn(pointer, self.text(self.sam, self.first_letters))
        self.assertIn(pointer, self.text(self.sam, '/people/maria-rivera/'))

        page = self.text(self.sam, forms_page)
        tool_page = (Path(self.maria['home']) / 'outbox' / 'forms.html').read_text(encoding='utf-8')
        their_form = re.search(r'<a class="go" href="([^"]+)"[^>]*>Open their form</a>', tool_page).group(1)
        self.assertIn('<strong>' + CARRIER + '</strong>', page)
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


class WhoCanRecordTests(FormsCase):
    def test_another_household_and_a_viewer_can_neither_see_nor_record_the_form(self):
        with mock.patch.dict(os.environ, {'FAMILY_UPSTREAM_SCRIPT': str(HERE / 'letters.py')}):
            dana = self.make_member('dana@example.com', 'Dana Cole')
        self.sam.post('/people/maria-rivera/invite/', {'email': 'maria.view@example.com'})
        viewer = self.sign_in('maria.view@example.com')
        for client in (dana, viewer):
            self.assertEqual(client.get('/people/maria-rivera/forms/').status_code, 404)
            self.assertEqual(client.post('/people/maria-rivera/forms/submitted/', {'ref': self.form['ref']}).status_code, 404)
        self.assertNotIn('form to fill in', self.text(viewer, '/'))
        self.assertEqual(self.requests()[self.form['ref']]['state'], 'draft')


class UnsignedRelativeTests(FormsCase):
    """Setup from Terminal drafts a relative's first batch, its form requests included, before their signed form is
    recorded, and keeps it back until then (family/README.md, A relative's first letters). The site keeps their forms
    back by the same rule."""

    signed = False

    def test_a_relatives_forms_wait_on_the_site_until_their_signed_form_is_recorded(self):
        self.assertNotIn('form to fill in', self.text(self.sam, '/'))
        self.assertNotIn('Open the forms page', self.text(self.sam, '/people/maria-rivera/'))
        page = self.text(self.sam, '/people/maria-rivera/forms/')
        self.assertNotIn(self.form['ref'], page)
        self.assertIn("Nothing is submitted for Maria until Maria's signed form is recorded.", html.unescape(page))

        reply = self.sam.post('/people/maria-rivera/forms/submitted/', {'ref': self.form['ref']}, follow=True)
        self.assertIn("Nothing was recorded. Maria's signed form is not recorded yet", html.unescape(reply.content.decode()))
        self.assertEqual(self.requests()[self.form['ref']]['state'], 'draft')

        self.upload_signed_form()
        self.assertIn('1 form to fill in', self.text(self.sam, '/'))
        self.assertIn('reference ' + self.form['ref'], self.text(self.sam, '/people/maria-rivera/forms/'))
