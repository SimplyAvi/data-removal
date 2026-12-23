"""Mail that fails keeps nothing behind, and dates are the household's local dates.

Intent: a refused message must leave no account, no counted link and no
stored code, so the same step can be tried again; and an evening signature in New York is dated that
evening, not the next day in UTC.
"""

import os
import re
import time
import unittest
from datetime import datetime, timezone as tz
from unittest import mock

from django.core import mail
from django.test import Client, override_settings

from family_site import zone
from family_site.portal import approvals
from family_site.portal.models import Approval, Profile, ViewAccess

from .support import SiteCase, code_in

REFUSING = 'family_site.tests.support.RefusingBackend'
LOCMEM = 'django.core.mail.backends.locmem.EmailBackend'


class RefusedMailKeepsNothingTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com')
        mail.outbox.clear()

    def test_a_member_invitation_the_mailbox_refuses_can_be_sent_again(self):
        operator = self.sign_in('avery.letters@example.com')
        mail.outbox.clear()
        with override_settings(EMAIL_BACKEND=REFUSING):
            operator.post('/members/invite/', {'first_name': 'Dana', 'email': 'dana@example.com'})
        self.assertFalse(Profile.objects.filter(user__email='dana@example.com').exists())
        operator.post('/members/invite/', {'first_name': 'Dana', 'email': 'dana@example.com'})
        self.assertTrue(Profile.objects.filter(user__email='dana@example.com').exists())
        self.assertEqual(len(mail.outbox), 1)

    def test_a_viewer_invitation_the_mailbox_refuses_gives_no_access(self):
        with override_settings(EMAIL_BACKEND=REFUSING):
            self.sam.post('/people/%s/invite/' % self.slug('Maria Rivera'), {'email': 'maria.view@example.com'})
        self.assertFalse(ViewAccess.objects.exists())
        self.assertFalse(Profile.objects.filter(user__email='maria.view@example.com').exists())

    def test_an_approval_link_the_mailbox_refuses_does_not_count_toward_the_daily_limit(self):
        with override_settings(EMAIL_BACKEND=REFUSING):
            for _ in range(4):
                self.sam.post('/people/%s/approval/' % self.slug('Maria Rivera'))
        self.assertEqual(Approval.objects.count(), 0)
        for _ in range(3):
            self.sam.post('/people/%s/approval/' % self.slug('Maria Rivera'))
        self.assertEqual(Approval.objects.count(), 3)

    def test_an_approval_code_the_mailbox_refuses_is_not_stored_or_counted(self):
        self.sam.post('/people/%s/approval/' % self.slug('Maria Rivera'))
        link = re.search(r'/approve/[\w-]+/', mail.outbox[0].body).group(0)
        with override_settings(EMAIL_BACKEND=REFUSING):
            Client().post(link, {'step': 'code'})
        approval = Approval.objects.get()
        self.assertEqual((approval.code_digest, approval.code_sends, approval.code_sent_at), ('', 0, None))
        mail.outbox.clear()
        Client().post(link, {'step': 'code'})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(Approval.objects.get().code_sends, 1)


class LocalDatesTests(SiteCase):
    def setUp(self):
        super().setUp()
        previous = os.environ.get('TZ')
        os.environ['TZ'] = 'America/New_York'
        time.tzset()
        self.addCleanup(self.restore, previous)

    @staticmethod
    def restore(previous):
        if previous is None:
            os.environ.pop('TZ', None)
        else:
            os.environ['TZ'] = previous
        time.tzset()

    def test_an_evening_signature_in_new_york_is_dated_that_evening(self):
        sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.add_relative(sam, 'Maria Rivera', 'maria@example.com')
        mail.outbox.clear()
        sam.post('/people/%s/approval/' % self.slug('Maria Rivera'))
        link = re.search(r'/approve/[\w-]+/', mail.outbox[0].body).group(0)
        client = Client()
        client.post(link, {'step': 'code'})
        evening_utc = datetime(2026, 12, 22, 2, 30, tzinfo=tz.utc)
        with mock.patch.object(approvals, 'datetime') as clock:
            clock.now.return_value = evening_utc
            client.post(link, {'code': code_in(mail.outbox[-1]), 'typed_name': 'Maria Rivera', 'agree': 'on'})
        person = self.person('Maria Rivera')
        self.assertEqual(person['signed_on'], '2026-12-21')
        self.assertTrue(person['signed_at'].startswith('2026-12-21T21:30:00'))


class ZoneTests(unittest.TestCase):
    def test_the_zone_comes_from_the_macs_own_clock_setting(self):
        self.assertEqual(zone.local_zone({}, link=self.link('/var/db/timezone/zoneinfo/America/New_York')), 'America/New_York')
        self.assertEqual(zone.local_zone({'TZ': 'Europe/London'}, link='/nowhere'), 'Europe/London')
        self.assertEqual(zone.local_zone({}, link='/nowhere'), 'UTC')

    def test_the_site_runs_on_the_zone_it_found(self):
        from django.conf import settings
        self.assertEqual(settings.TIME_ZONE, zone.local_zone({}))

    def link(self, target):
        import tempfile
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, 'localtime')
        os.symlink(target, path)
        return path
