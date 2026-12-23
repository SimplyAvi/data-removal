"""Editing a person's full legal name on the edit page.

Intent: the captain's brief for missing-functions part 1: the edit page changes a person's full legal name and
other names; changing the name of someone who signed mails them a new approval link and holds their letters
until they sign again.
"""

import re

from django.core import mail
from django.test import Client

from family import household

from .support import SiteCase, code_in


class NameEditTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com')
        mail.outbox.clear()

    def sign(self, name='Maria Rivera'):
        data, file = household.load()
        household.find(data, name)['signed_on'] = '2026-12-01'
        household.save(data, file)

    def edit(self, name, **changes):
        fields = {'name': name, 'city': 'Sampleville', 'state': 'California', 'emails': 'maria.known@example.com',
                  'approval_email': 'maria@example.com', 'aliases': 'Mari Rivera'}
        fields.update(changes)
        return self.sam.post('/people/maria-rivera/edit/', fields)

    def test_an_unsigned_relative_gets_the_new_name_and_no_mail(self):
        self.assertEqual(self.edit('Maria L Rivera').status_code, 302)
        person = self.person('Maria L Rivera')
        self.assertEqual((person['slug'], person['aliases']), ('maria-rivera', ['Mari Rivera']))
        self.assertNotIn('renamed', person)
        self.assertEqual(len(mail.outbox), 0)

    def test_changing_the_name_of_someone_who_signed_mails_a_new_link_and_holds_their_letters(self):
        self.sign()
        self.edit('Maria Lucia Rivera')
        person = self.person('Maria Lucia Rivera')
        self.assertFalse(household.may_act(person))
        self.assertEqual(person['renamed']['was'], 'Maria Rivera')
        self.assertIn('not signed again', household.skip_reason(person))
        sent = [message for message in mail.outbox if message.to == ['maria@example.com']]
        self.assertEqual(len(sent), 1)
        self.assertIn('name on', sent[0].subject)
        self.assertNotIn('Lucia', sent[0].body)
        link = re.search(r'/approve/[\w-]+/', sent[0].body).group(0)
        self.assertIn('Maria Lucia Rivera', self.client_for_link().get(link).content.decode())

    def client_for_link(self):
        return Client()

    def test_signing_again_under_the_new_name_lifts_the_hold(self):
        self.sign()
        self.edit('Maria Lucia Rivera')
        message = [m for m in mail.outbox if m.to == ['maria@example.com']][0]
        link = re.search(r'/approve/[\w-]+/', message.body).group(0)
        visitor = self.client_for_link()
        visitor.post(link, {'step': 'code'})
        code = [m for m in mail.outbox if 'approval code' in m.subject][-1]
        old = visitor.post(link, {'code': code_in(code), 'typed_name': 'Maria Rivera', 'agree': 'on'})
        self.assertIn('Type the full name exactly as it is written above: Maria Lucia Rivera', old.content.decode())
        self.assertFalse(household.may_act(self.person('Maria Lucia Rivera')))
        done = visitor.post(link, {'code': code_in(code), 'typed_name': 'Maria Lucia Rivera', 'agree': 'on'})
        self.assertEqual(done.status_code, 200)
        person = self.person('Maria Lucia Rivera')
        self.assertTrue(household.may_act(person))
        self.assertNotIn('renamed', person)

    def test_a_name_already_in_the_household_is_refused_and_nothing_changes(self):
        self.add_relative(self.sam, 'Tom Rivera', 'tom@example.com')
        reply = self.edit('tom rivera')
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(self.person('Maria Rivera')['name'], 'Maria Rivera')

    def test_renaming_a_member_keeps_their_relatives_sent_from_their_mailbox(self):
        self.sam.post('/people/sam-rivera/edit/', {'name': 'Samuel Rivera', 'city': 'Sampleville', 'state': 'California', 'emails': 'sam.old@example.com'})
        self.assertEqual(self.person('Maria Rivera')['mailbox_owner'], 'Samuel Rivera')
        self.assertNotIn('renamed', self.person('Samuel Rivera'))
