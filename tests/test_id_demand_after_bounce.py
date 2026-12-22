"""A form that demands ID, after the letter to the company bounced.

Intent (bug fix): noid answered such a demand by letter, so it queued a letter to the address the first letter had
bounced from, or wrote the first letter to it again. A letter there would bounce again. As for a company with no
email address, the form demanding ID is then a refusal, and noid says so and where to complain.

The company is Equifax from the broker list shipped with the tool, whose registered address is the one that bounces.
The repository's leak check allows no company address outside that list, so the tests read it from there.
"""

import contextlib
import io
import os
import urllib.request
from unittest import mock

from fuck_data_brokers import cli, laws, person, records, replies, roster, storage, tracker

from .support import FdbCase

# How Gmail reports an address that does not exist.
BOUNCE = ("Delivery Status Notification (Failure)\nAddress not found\nYour message wasn't delivered to {} "
          "because the address couldn't be found, or is unable to receive mail.\n")


class IdDemandAfterBounceTests(FdbCase):
    def setUp(self):
        super().setUp()
        person.set_profile(self.state, 'Maria Rivera', 'maria.rivera@example.com', 'Sacramento', 'CA', 'USA', 'california')
        with mock.patch.object(urllib.request, 'urlopen', side_effect=OSError('offline')):
            roster.load_brokers(self.state)
        tracker.accept_letters_warning(self.state)
        [letter] = tracker.prepare(self.state, 1, 'Equifax Information')
        self.ref, self.key = letter['ref'], letter['broker']
        self.dead = self.state['brokers'][self.key]['email']
        self.assertTrue(self.dead.startswith('usprivacy@'))

    def noid(self):
        storage.save(self.state)
        with contextlib.redirect_stdout(io.StringIO()) as shown:
            self.assertEqual(cli.main(['noid', self.ref]), 0)
        self.state = storage.load()
        return shown.getvalue()

    def assert_a_refusal_with_no_letter(self, shown):
        regulator, how = laws.REGULATOR['ccpa']
        self.assertIn('Your letter to ' + self.dead + ' bounced, and their form demands your ID. That is a refusal. '
                      'Complain to ' + regulator + '. ' + how, shown)
        self.assertEqual(self.state['requests'][self.ref]['state'], 'id_wall')
        self.assertEqual(records.unsent(self.state), [])
        [complaint] = tracker.chase(self.state)['complaints']
        self.assertEqual((complaint['ref'], complaint['why']), (self.ref, tracker.WALL_WHY))

    def test_a_bounce_read_from_a_reply_leaves_no_letter_to_the_dead_address(self):
        tracker.mark_sent(self.state, [self.ref])
        self.assertEqual(replies.read_reply(self.state, self.ref, BOUNCE.format(self.dead))['kind'], 'bounced')
        self.assert_a_refusal_with_no_letter(self.noid())

    def test_an_address_the_mail_server_refused_gets_no_first_letter_again(self):
        seen, server, no_wait = self.mail_server(refuse=[self.dead])
        with server, no_wait, mock.patch.dict(os.environ, {'FDB_SMTP_HOST': 'smtp.example.com'}):
            self.assertEqual(tracker.send_all(self.state, 1, 'app-password-for-test'), [self.ref + ' (bounced: ' + self.dead + ' does not exist)'])
        self.assertEqual(seen['messages'], [])
        self.assert_a_refusal_with_no_letter(self.noid())

    def test_a_new_address_from_the_broker_list_still_gets_the_answer(self):
        tracker.mark_sent(self.state, [self.ref])
        replies.read_reply(self.state, self.ref, BOUNCE.format(self.dead))
        new = self.dead.replace('usprivacy@', 'privacy@')
        roster.take(self.state, {self.key: dict(self.state['brokers'][self.key], email=new)})
        shown = self.noid()
        self.assertIn('I do not agree to send one', shown)
        self.assertEqual([(item['label'], item['to']) for item in records.unsent(self.state)], [('answer-wants_id', new)])
