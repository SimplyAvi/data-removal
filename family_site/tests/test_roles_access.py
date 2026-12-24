"""Roles and access: one deny-by-default policy that every page calls on the server.

Intent: the captain's brief for the roles-access piece of the family site plan. Four roles (administrator, member,
helper who is added with the administrator's approval, and a relative who views); the administrator sees counts and
progress for every household and personal details only where a household shares or is on We handle it; removing an
account ends its sign-ins at once; a relative can withdraw their own permission; each role reads its own share of the
activity record; a sensitive change needs a code mailed within the last 15 minutes of sign-in; administrator sign-ins
last 12 hours and the others 14 days; the administrator role can be handed to a member so the site never has none;
a page that no role is allowed to reach answers "not found".
"""

import re
from datetime import timedelta

from unittest import mock

from django.contrib.sessions.models import Session
from django.core import mail
from django.test import Client
from django.urls import get_resolver, reverse
from django.utils import timezone

from family import household
from family_site.portal import accounts, policy, removals, security
from family_site.portal.models import Activity, HelperRequest, Profile, ViewAccess

from .support import OPERATOR_MAILBOX, PASSWORD, SiteCase

ADMIN, SAM, DANA, HELPER, VIEWER, NOBODY = 'admin', 'sam', 'dana', 'helper', 'viewer', 'nobody'


class Households(SiteCase):
    """Avery runs the site. Sam and Dana are members of two households. Maria is Sam's relative and views her own page.
    Casey is Sam's helper, approved by Avery."""

    def setUp(self):
        super().setUp()
        self.sam = self.make_member('sam@example.com', 'Sam Rivera')
        self.dana = self.make_member('dana@example.com', 'Dana Cole')
        self.add_relative(self.sam, 'Maria Rivera', 'maria@example.com')
        self.maria, self.sam_slug = self.slug('Maria Rivera'), self.slug('Sam Rivera')
        self.admin = self.sign_in(OPERATOR_MAILBOX)
        self.sam.post('/team/helpers/invite/', {'email': 'casey@example.com'})
        self.request = HelperRequest.objects.get(email='casey@example.com')
        self.admin.post('/team/helpers/%d/approve/' % self.request.pk)
        self.helper = self.sign_in('casey@example.com')
        self.sam.post('/people/%s/invite/' % self.maria, {'email': 'maria@example.com'})
        self.viewer = self.sign_in('maria@example.com')
        self.clients = {ADMIN: self.admin, SAM: self.sam, DANA: self.dana, HELPER: self.helper, VIEWER: self.viewer}

    def sign_off(self, signed_on='2026-12-01'):
        data, file = household.load()
        household.find(data, 'Maria Rivera')['signed_on'] = signed_on
        household.save(data, file)

    def share(self, on=True):
        profile = Profile.objects.get(user__email='sam@example.com')
        profile.shares_with_admin = on
        profile.save()


class RoleByUrlTable(Households):
    """Each URL, who may reach it, and a request that proves everyone else gets 404."""

    # (url name, arguments, method, roles that reach it)
    def table(self):
        everyone = {ADMIN, SAM, DANA, HELPER, VIEWER}
        managers = {ADMIN, SAM, DANA, HELPER}
        household_only = {SAM, HELPER}
        slug = {'slug': self.maria}
        return [
            ('index', {}, 'get', everyone),
            ('activity', {}, 'get', everyone),
            ('confirm', {}, 'get', everyone),
            ('team', {}, 'get', managers),
            ('add_relative', {}, 'get', managers),
            ('my_details', {}, 'get', {SAM, DANA}),
            ('my_mailbox', {}, 'get', {ADMIN, SAM, DANA}),
            ('invite_member', {}, 'post', {ADMIN}),
            ('invite_helper', {}, 'post', {SAM, DANA}),
            ('decide_helper', {'request_id': self.request.pk, 'decision': 'decline'}, 'post', {ADMIN}),
            ('share_household', {}, 'post', {SAM, DANA}),
            ('hand_over', {}, 'post', {ADMIN}),
            ('set_price', {}, 'post', {ADMIN}),
            ('settings', {}, 'get', {ADMIN}),
            ('checkout', {}, 'get', {SAM, DANA}),
            ('leave', {}, 'get', {SAM, DANA}),
            ('weekly_on', {}, 'post', {ADMIN}),
            ('weekly_off', {}, 'post', {ADMIN}),
            ('resign_all', {}, 'post', managers),
            ('person', slug, 'get', {SAM, HELPER, VIEWER}),
            ('progress', {'token': policy.opaque(self.maria)}, 'get', {ADMIN, SAM, HELPER, VIEWER}),
            ('history', slug, 'get', {SAM, HELPER, VIEWER}),
            ('stop', slug, 'get', {SAM, HELPER, VIEWER}),
            ('first_companies', slug, 'get', {SAM, HELPER, VIEWER}),
            ('searches', slug, 'get', {SAM, HELPER, VIEWER}),
            ('search', dict(slug, search_id='20261201-000000'), 'get', {SAM, HELPER, VIEWER}),
            ('search_copy', dict(slug, search_id='20261201-000000', name='page.html'), 'get', {SAM, HELPER, VIEWER}),
            ('search_for_job', dict(slug, job_id=1), 'get', {SAM, HELPER, VIEWER}),
            ('phone_print', slug, 'get', {SAM, HELPER, VIEWER}),
            ('edit_details', slug, 'get', household_only),
            ('suggestions', slug, 'get', household_only),
            ('forms', slug, 'get', household_only),
            ('past_addresses', slug, 'get', household_only),
            ('send_approval', slug, 'post', household_only),
            ('upload_scan', slug, 'post', household_only),
            ('invite_viewer', slug, 'post', household_only),
            ('send_letters', slug, 'post', household_only),
            ('answer_new_letters', slug, 'post', household_only),
            ('add_variants', slug, 'post', household_only),
            ('form_submitted', slug, 'post', household_only),
            ('form_problem', slug, 'post', household_only),
            ('set_pace', slug, 'post', {ADMIN}),
            ('start_search', slug, 'post', household_only),
            ('removal_submitted', slug, 'post', household_only),
            ('removal_pass', slug, 'post', household_only),
            ('removal_recheck', slug, 'post', household_only),
            ('stop_mark', slug, 'post', household_only),
            ('stop_profile', slug, 'post', household_only),
            ('contact_add', slug, 'post', household_only),
            ('phone_send', slug, 'post', household_only),
            ('withdraw', slug, 'post', {VIEWER}),
            ('remove_account', {'user_id': self.viewer_user().pk}, 'post', {ADMIN, SAM, HELPER}),
        ]

    def viewer_user(self):
        return accounts.find('maria@example.com')

    def test_every_role_outside_a_pages_reach_gets_not_found(self):
        self.sign_off()
        seen = 0
        for name, kwargs, method, reach in self.table():
            url = reverse(name, kwargs=kwargs)
            for who, client in self.clients.items():
                if who in reach or name == 'withdraw':
                    continue
                reply = getattr(client, method)(url, {})
                seen += 1
                self.assertEqual(reply.status_code, 404, '%s %s %s should be 404 for %s' % (method, name, url, who))
        self.assertGreater(seen, 100)

    def test_pages_inside_a_roles_reach_are_not_refused(self):
        for name in ('index', 'activity', 'team', 'add_relative', 'my_mailbox', 'person', 'history', 'stop', 'forms', 'edit_details'):
            for entry in self.table():
                if entry[0] != name or entry[2] != 'get':
                    continue
                for who in entry[3]:
                    reply = self.clients[who].get(reverse(name, kwargs=entry[1]))
                    self.assertEqual(reply.status_code, 200, '%s should reach %s' % (who, name))

    def test_withdraw_is_for_the_person_themselves_only(self):
        self.sign_off()
        for who in (ADMIN, SAM, DANA, HELPER):
            self.assertEqual(self.clients[who].post(reverse('withdraw', kwargs={'slug': self.maria})).status_code, 404, who)
        self.assertEqual(self.viewer.post(reverse('withdraw', kwargs={'slug': self.maria})).status_code, 302)

    def test_a_viewer_of_someone_else_cannot_withdraw_that_persons_permission(self):
        self.add_relative(self.dana, 'Nia Cole', 'nia@example.com')
        nia = self.slug('Nia Cole')
        self.sign_off()
        accounts.grant_view(accounts.find('maria@example.com'), nia, accounts.find('dana@example.com'))
        data, file = household.load()
        household.find(data, 'Nia Cole')['signed_on'] = '2026-12-01'
        household.save(data, file)
        self.assertEqual(self.viewer.post('/people/%s/withdraw/' % nia).status_code, 404)
        self.assertEqual(household.find(household.load()[0], 'Nia Cole')['signed_on'], '2026-12-01')

    def test_nobody_signed_in_is_sent_to_sign_in_not_shown_a_page(self):
        reply = Client().get('/people/%s/' % self.maria)
        self.assertEqual(reply.status_code, 302)
        self.assertIn('/sign-in/', reply['Location'])

    def test_every_page_of_the_site_is_wrapped_by_a_policy_action_or_marked_public(self):
        unguarded = []

        def walk(patterns, prefix=''):
            for pattern in patterns:
                if hasattr(pattern, 'url_patterns'):
                    walk(pattern.url_patterns, prefix + str(pattern.pattern))
                else:
                    view = pattern.callback
                    if not getattr(view, 'policy_action', None) and not (view.__module__ or '').startswith('allauth'):
                        unguarded.append(prefix + str(pattern.pattern))
        walk(get_resolver().url_patterns)
        self.assertEqual(unguarded, [])
        self.assertIn(policy.RULES['weekly_run'].roles, [frozenset({policy.ADMIN})])

    def test_a_page_no_policy_wraps_answers_not_found(self):
        from django.http import Http404
        with self.assertRaises(Http404):
            policy.RefuseUnguarded(lambda request: None).process_view(None, lambda request: None, (), {})


class ProgressOnlyAdministrator(Households):
    def test_the_administrator_sees_progress_but_no_personal_details_of_a_household_that_does_not_share(self):
        home = self.admin.get('/').content.decode()
        self.assertNotIn('Sam Rivera', home)
        self.assertNotIn('Maria Rivera', home)
        self.assertIn('progress only', home)
        # A person's slug is their name in lower case, so it must be out of every link too.
        for leak in ('sam-rivera', 'maria-rivera', 'dana-cole'):
            self.assertNotIn(leak, home)
        link = re.search(r'href="(/households/[^"]+)"', home).group(1)
        self.assertEqual(self.admin.get(link).status_code, 200)
        page = self.admin.get(link).content.decode()
        self.assertNotIn('Maria', page)
        self.assertNotIn('Sampleville', page)
        self.assertIn('progress and counts only', page)
        self.assertEqual(self.admin.get('/people/%s/' % self.maria).status_code, 404)
        for name in ('stop', 'history', 'searches', 'first_companies', 'forms', 'past_addresses'):
            self.assertEqual(self.admin.get(reverse(name, kwargs={'slug': self.maria})).status_code, 404, name)

    def test_a_household_that_shares_opens_to_the_administrator_and_each_opening_is_recorded(self):
        self.share()
        page = self.admin.get('/people/%s/' % self.maria).content.decode()
        self.assertIn('Maria Rivera', page)
        self.assertEqual(self.admin.get('/people/%s/stop/' % self.maria).status_code, 200)
        opened = Activity.objects.filter(kind='opened', actor__email=OPERATOR_MAILBOX)
        self.assertEqual(opened.count(), 1, 'one line a day for a household, not one per page or picture')
        self.assertEqual(opened.first().household, self.sam_slug)

    def test_even_a_shared_household_is_read_only_for_the_administrator(self):
        self.share()
        self.assertEqual(self.admin.post('/people/%s/edit/' % self.maria, {}).status_code, 404)
        self.assertEqual(self.admin.post('/people/%s/letters/' % self.maria, {}).status_code, 404)

    def test_choosing_we_handle_it_counts_as_sharing(self):
        Profile.objects.filter(user__email='sam@example.com').update(plan=Profile.WE_HANDLE)
        self.assertEqual(self.admin.get('/people/%s/stop/' % self.maria).status_code, 200)

    def test_a_member_turns_sharing_on_and_off_and_it_is_recorded(self):
        self.sam.post('/team/sharing/', {'share': 'on'})
        self.assertEqual(self.admin.get('/people/%s/stop/' % self.maria).status_code, 200)
        self.sam.post('/team/sharing/', {})
        self.assertEqual(self.admin.get('/people/%s/stop/' % self.maria).status_code, 404)
        self.assertEqual(Activity.objects.filter(kind='shared').count(), 2)

    def test_the_administrators_own_household_is_fully_theirs(self):
        self.assertEqual(self.admin.get('/people/avery-example/stop/').status_code, 200)
        self.assertEqual(self.admin.get('/people/avery-example/edit/').status_code, 200)

    def test_another_household_never_reaches_a_relative_it_does_not_share(self):
        for url in ('/people/%s/' % self.maria, '/people/%s/stop/' % self.maria):
            self.assertEqual(self.dana.get(url).status_code, 404)


    def printed_by_the_weekly_run(self):
        status = {'state': 'on', 'next': timezone.now(), 'last': None, 'printed': 'Running for Maria Rivera.', 'problems': ''}
        with mock.patch('family_site.portal.weekly.status', return_value=status):
            return self.admin.get('/').content.decode()

    def test_the_activity_record_and_the_weekly_tail_name_nobody_of_a_household_that_does_not_share(self):
        self.sam.post('/team/accounts/%d/remove/' % accounts.find('maria@example.com').pk)
        page = self.admin.get('/activity/').content.decode()
        for leak in ('maria', 'Maria', 'Sam Rivera', 'sam@example.com'):
            self.assertNotIn(leak, page)
        self.assertIn('Removed access', page)
        home = self.printed_by_the_weekly_run()
        self.assertNotIn('Maria Rivera', home)
        self.assertIn('hidden until every household shares', home)

    def test_the_weekly_tail_shows_once_every_household_shares(self):
        self.share()
        Profile.objects.filter(user__email='dana@example.com').update(shares_with_admin=True)
        self.assertIn('Running for Maria Rivera.', self.printed_by_the_weekly_run())


class HelpersNeedTheAdministrator(Households):
    def test_a_helper_request_mails_nobody_and_makes_no_account_until_approved(self):
        before = len(mail.outbox)
        self.sam.post('/team/helpers/invite/', {'email': 'riley@example.com'})
        self.assertEqual(len(mail.outbox), before)
        self.assertIsNone(accounts.find('riley@example.com'))
        self.assertEqual(HelperRequest.objects.get(email='riley@example.com').state, 'pending')

    def test_a_member_cannot_approve_their_own_helper_request(self):
        self.sam.post('/team/helpers/invite/', {'email': 'riley@example.com'})
        asked = HelperRequest.objects.get(email='riley@example.com')
        self.assertEqual(self.sam.post('/team/helpers/%d/approve/' % asked.pk).status_code, 404)
        self.assertIsNone(accounts.find('riley@example.com'))
        self.assertEqual(self.helper.post('/team/helpers/%d/approve/' % asked.pk).status_code, 404)

    def test_the_administrator_declines_and_nothing_is_created(self):
        self.sam.post('/team/helpers/invite/', {'email': 'riley@example.com'})
        ask = HelperRequest.objects.get(email='riley@example.com')
        before = len(mail.outbox)
        self.admin.post('/team/helpers/%d/decline/' % ask.pk)
        self.assertEqual(len(mail.outbox), before)
        self.assertIsNone(accounts.find('riley@example.com'))
        self.assertEqual(HelperRequest.objects.get(pk=ask.pk).state, 'declined')

    def test_an_approved_helper_manages_the_household_and_nothing_beyond_it(self):
        helper = Profile.objects.get(user__email='casey@example.com')
        self.assertEqual((helper.role, helper.helps.email), ('helper', 'sam@example.com'))
        self.assertEqual(self.helper.get('/people/%s/edit/' % self.maria).status_code, 200)
        self.assertEqual(self.helper.get('/people/%s/' % self.slug('Dana Cole')).status_code, 404)

    def test_a_helper_cannot_invite_or_remove_other_helpers(self):
        self.assertEqual(self.helper.post('/team/helpers/invite/', {'email': 'riley@example.com'}).status_code, 404)
        other = self.make_helper('river@example.com')
        self.assertEqual(self.helper.post('/team/accounts/%d/remove/' % other.pk).status_code, 404)

    def make_helper(self, address):
        self.sam.post('/team/helpers/invite/', {'email': address})
        ask = HelperRequest.objects.get(email=address)
        self.admin.post('/team/helpers/%d/approve/' % ask.pk)
        return accounts.find(address)

    def answer(self, member, address):
        """The answer the member reads after asking; earlier notices from signing in show above it."""
        reply = member.post('/team/helpers/invite/', {'email': address}, follow=True)
        return [str(message) for message in reply.context['messages']][-1]

    def test_an_address_another_household_uses_gets_the_answer_any_address_gets_and_the_administrator_decides(self):
        # Shared names (DAR-68): whether an address has an account, or waits in another household's request, is the
        # administrator's to see at approval, never the asking member's.
        asked = 'Asked. The helper is invited once the administrator approves.'
        self.assertEqual(self.answer(self.sam, 'riley@example.com'), asked)
        self.assertEqual(self.answer(self.dana, 'riley@example.com'), asked)
        self.assertEqual(self.answer(self.sam, 'dana@example.com'), asked)
        request = HelperRequest.objects.get(email='dana@example.com')
        reply = self.admin.post('/team/helpers/%d/approve/' % request.pk, follow=True)
        self.assertIn('That address has an account already, so it cannot be a helper.', [str(m) for m in reply.context['messages']])
        self.assertEqual(Profile.objects.get(user__email='dana@example.com').role, Profile.MEMBER)

    def test_only_the_households_own_people_are_refused(self):
        self.answer(self.sam, 'riley@example.com')
        self.assertEqual(self.answer(self.sam, 'SAM@example.com'), 'That is your own address.')
        self.assertEqual(self.answer(self.sam, 'casey@example.com'), 'That address already helps this household.')
        self.assertEqual(self.answer(self.sam, 'riley@example.com'), 'You already asked for that address. The administrator has not answered yet.')
        self.assertEqual(HelperRequest.objects.filter(member=accounts.find('sam@example.com'), state='pending').count(), 1)


class RemovalEndsSignIns(Households):
    def assertSignedOut(self, client):
        reply = client.get('/')
        self.assertEqual(reply.status_code, 302)
        self.assertIn('/sign-in/', reply['Location'])

    def test_removing_a_helper_ends_their_session_at_once(self):
        self.assertEqual(self.helper.get('/').status_code, 200)
        helper = accounts.find('casey@example.com')
        self.assertEqual(self.sam.post('/team/accounts/%d/remove/' % helper.pk).status_code, 302)
        self.assertSignedOut(self.helper)
        self.assertIsNone(accounts.find('casey@example.com'))

    def test_the_administrator_removes_a_member_and_the_members_helper_goes_too(self):
        member = accounts.find('sam@example.com')
        self.admin.post('/team/accounts/%d/remove/' % member.pk)
        self.assertSignedOut(self.sam)
        self.assertSignedOut(self.helper)
        self.assertIsNone(accounts.find('casey@example.com'))

    def test_a_member_takes_back_view_access_held_by_another_household_s_member(self):
        dana = accounts.find('dana@example.com')
        accounts.grant_view(dana, self.maria, accounts.find('sam@example.com'))
        self.assertEqual(self.dana.get('/people/%s/' % self.maria).status_code, 200)
        self.assertEqual(self.sam.post('/team/accounts/%d/remove/' % dana.pk).status_code, 302)
        self.assertEqual(self.dana.get('/people/%s/' % self.maria).status_code, 404)
        self.assertEqual(self.dana.get('/').status_code, 200, 'only the access goes; the account and its session stay')

    def test_an_access_removal_is_filed_in_the_household_that_took_the_access_back(self):
        dana = accounts.find('dana@example.com')
        accounts.grant_view(dana, self.maria, accounts.find('sam@example.com'))
        self.sam.post('/team/accounts/%d/remove/' % dana.pk)
        self.assertEqual(Activity.objects.get(kind='removed').household, self.sam_slug)
        self.assertIn('Removed access', self.sam.get('/activity/').content.decode())

    def banner(self, client, user):
        return client.post('/team/accounts/%d/remove/' % user.pk, follow=True).content.decode()

    def test_the_removal_banner_pauses_only_for_an_ended_member_account_with_a_household(self):
        dana = accounts.find('dana@example.com')
        accounts.grant_view(dana, self.maria, accounts.find('sam@example.com'))
        access = self.banner(self.sam, dana)
        self.assertNotIn('paused', access)
        self.assertIn('Their access to this household ended.', access)
        accounts.create_account('newcomer@example.com', Profile.MEMBER, invited_by=accounts.find(OPERATOR_MAILBOX))
        self.assertNotIn('paused', self.banner(self.admin, accounts.find('newcomer@example.com')))
        self.assertIn('kept and paused', self.banner(self.admin, accounts.find('dana@example.com')))

    def test_the_banner_does_not_name_a_viewer_the_administrator_may_not_name(self):
        viewer = accounts.find('maria@example.com')
        page = self.banner(self.admin, viewer)
        self.assertNotIn('maria@example.com', page)
        self.assertIn('Removed a viewer', page)

    def test_the_banner_names_a_viewer_to_their_own_member(self):
        self.assertIn('Removed maria@example.com', self.banner(self.sam, accounts.find('maria@example.com')))

    def test_a_removal_is_filed_under_the_removed_accounts_household(self):
        self.admin.post('/team/accounts/%d/remove/' % accounts.find('casey@example.com').pk)
        self.assertEqual(Activity.objects.get(kind='removed').household, self.sam_slug)

    def test_a_member_removes_the_viewer_of_their_household_and_the_viewer_is_out(self):
        viewer = accounts.find('maria@example.com')
        self.sam.post('/team/accounts/%d/remove/' % viewer.pk)
        self.assertSignedOut(self.viewer)
        self.assertFalse(ViewAccess.objects.filter(person_slug=self.maria).exists())

    def test_a_viewer_shared_with_two_households_loses_only_this_ones(self):
        viewer = accounts.find('maria@example.com')
        self.add_relative(self.dana, 'Nia Cole', 'nia@example.com')
        nia = self.slug('Nia Cole')
        accounts.grant_view(viewer, nia, accounts.find('dana@example.com'))
        self.sam.post('/team/accounts/%d/remove/' % viewer.pk)
        self.assertEqual(self.viewer.get('/people/%s/' % nia).status_code, 200)
        self.assertEqual(self.viewer.get('/people/%s/' % self.maria).status_code, 404)

    def test_removal_is_each_roles_own_to_do(self):
        casey = accounts.find('casey@example.com')
        sam = accounts.find('sam@example.com')
        avery = accounts.find(OPERATOR_MAILBOX)
        self.assertEqual(self.dana.post('/team/accounts/%d/remove/' % casey.pk).status_code, 404)
        self.assertEqual(self.viewer.post('/team/accounts/%d/remove/' % casey.pk).status_code, 404)
        self.assertEqual(self.sam.post('/team/accounts/%d/remove/' % sam.pk).status_code, 404)
        self.assertEqual(self.sam.post('/team/accounts/%d/remove/' % avery.pk).status_code, 404)
        self.assertEqual(self.admin.post('/team/accounts/%d/remove/' % avery.pk).status_code, 404)
        self.assertIsNotNone(accounts.find(OPERATOR_MAILBOX))

    def test_a_removal_is_recorded_and_the_session_rows_are_gone(self):
        viewer = accounts.find('maria@example.com')
        self.sam.post('/team/accounts/%d/remove/' % viewer.pk)
        self.assertTrue(Activity.objects.filter(kind='removed', actor__email='sam@example.com').exists())
        left = [s for s in Session.objects.all() if s.get_decoded().get('_auth_user_id') == str(viewer.pk)]
        self.assertEqual(left, [])


class RemovingAMemberPausesTheHousehold(Households):
    """The captain's choice on the review: a removed member's household keeps its records and nothing runs for it."""

    def test_removing_a_member_keeps_the_household_and_stops_every_run_for_it(self):
        self.sign_off()
        self.assertIn('Sam Rivera', [p['name'] for p in household.eligible(household.load()[0])])
        self.admin.post('/team/accounts/%d/remove/' % accounts.find('sam@example.com').pk)
        data = household.load()[0]
        self.assertIsNotNone(household.find(data, 'Sam Rivera'))
        self.assertIsNotNone(household.find(data, 'Maria Rivera'))
        names = [p['name'] for p in household.eligible(data)]
        self.assertNotIn('Sam Rivera', names)
        self.assertNotIn('Maria Rivera', names)
        self.assertIn('Dana Cole', names)

    def test_the_recheck_clock_skips_a_paused_household(self):
        self.admin.post('/team/accounts/%d/remove/' % accounts.find('sam@example.com').pk)
        data = household.load()[0]
        with mock.patch.object(removals, 'start_recheck', return_value=None) as start:
            removals.run_due()
        asked = {call.args[1]['name'] for call in start.call_args_list}
        self.assertFalse(asked & {'Sam Rivera', 'Maria Rivera'}, asked)
        self.assertIn('Dana Cole', asked)

    def test_a_relative_signing_again_does_not_wake_a_paused_household(self):
        self.admin.post('/team/accounts/%d/remove/' % accounts.find('sam@example.com').pk)
        self.sign_off()
        self.assertNotIn('Maria Rivera', [p['name'] for p in household.eligible(household.load()[0])])


class PauseIsShownAndNamed(Households):
    """The captain's pause choice must be visible, and the administrator must not read a viewer's name from an address."""

    def remove_sam(self):
        reply = self.admin.post('/team/accounts/%d/remove/' % accounts.find('sam@example.com').pk, follow=True)
        return reply.content.decode()

    def test_the_member_remove_button_and_its_message_say_the_household_is_paused(self):
        self.assertIn('pauses the household', self.admin.get('/team/').content.decode())
        self.assertIn('kept and paused', self.remove_sam())

    def test_a_paused_household_is_marked_on_the_progress_row_progress_page_and_person_page(self):
        self.remove_sam()
        home = self.admin.get('/').content.decode()
        self.assertIn('Nothing runs for this household', home)
        link = re.search(r'href="(/households/[^"]+)"', home).group(1)
        self.assertIn('This household is paused', self.admin.get(link).content.decode())
        accounts.grant_view(accounts.find(OPERATOR_MAILBOX), self.maria, accounts.find(OPERATOR_MAILBOX))
        self.assertIn('This household is paused', self.admin.get('/people/%s/' % self.maria).content.decode())

    def test_the_administrators_team_page_leaves_out_a_viewer_address_of_a_household_that_does_not_share(self):
        page = self.admin.get('/team/').content.decode()
        self.assertNotIn('maria@example.com', page)
        self.assertIn('A viewer in a household that does not share', page)
        self.share()
        self.assertIn('maria@example.com', self.admin.get('/team/').content.decode())

    def test_a_withdrawn_member_cannot_answer_the_new_letters_warning(self):
        from family_site.portal import new_letters
        self.sam.post('/people/%s/withdraw/' % self.sam_slug)
        with mock.patch.object(new_letters, 'held', return_value=['Example Co']), \
                mock.patch('family_site.portal.jobs.start') as start:
            reply = self.sam.post('/people/%s/letters/new/' % self.sam_slug)
        self.assertEqual(reply.status_code, 302)
        start.assert_not_called()
        page = self.sam.get('/people/%s/' % self.sam_slug).content.decode()
        with mock.patch.object(new_letters, 'held', return_value=['Example Co']):
            page = self.sam.get('/people/%s/' % self.sam_slug).content.decode()
        self.assertNotIn('Write to them anyway', page)


class WithdrawnPeopleStopEverySiteRun(Households):
    def test_a_withdrawn_member_is_left_out_of_the_recheck_clock_and_cannot_start_searches(self):
        self.sam.post('/people/%s/withdraw/' % self.sam_slug)
        with mock.patch.object(removals, 'start_recheck', return_value=None) as start:
            removals.run_due()
        self.assertNotIn('Sam Rivera', {call.args[1]['name'] for call in start.call_args_list})
        data = household.load()[0]
        self.assertFalse(household.may_act(household.find(data, 'Sam Rivera')))
        self.assertEqual(self.sam.post('/people/%s/search/' % self.sam_slug, {}).status_code, 404)


class RelativeWithdraws(Households):
    def test_a_relative_withdraws_and_nothing_runs_for_them_until_they_sign_again(self):
        self.sign_off()
        data = household.load()[0]
        self.assertIn('Maria Rivera', [p['name'] for p in household.eligible(data)])
        self.viewer.post('/people/%s/withdraw/' % self.maria)
        data = household.load()[0]
        self.assertNotIn('Maria Rivera', [p['name'] for p in household.eligible(data)])
        self.assertIsNone(household.find(data, 'Maria Rivera')['signed_on'])
        self.assertTrue(Activity.objects.filter(kind='permission', person_slug=self.maria).exists())

    def test_the_managing_member_sees_a_withdrawal_not_an_unsigned_relative(self):
        data, file = household.load()
        household.find(data, 'Maria Rivera').update(signed_on='2026-12-01', signed_at='2026-12-01T10:00:00', signed_name='Maria Rivera')
        household.save(data, file)
        self.viewer.post('/people/%s/withdraw/' % self.maria)
        home = self.sam.get('/').content.decode()
        self.assertIn('withdrew on', home)
        self.assertNotIn('waiting for approval', home)
        self.assertNotIn('has not approved yet', home)
        for who in (self.sam, self.viewer):
            page = who.get('/people/%s/' % self.maria).content.decode()
            self.assertIn('Withdrew on', page)
            self.assertIn('Maria withdrew their permission', page)
            for wrong in ('Not signed yet', 'Signed December 1 as Maria Rivera', "Get Maria's approval"):
                self.assertNotIn(wrong, page)
        self.assertNotIn('Mail the approval link', self.sam.get('/people/%s/' % self.maria).content.decode())

    def test_a_relative_who_withdrew_signs_again_on_the_site_and_that_lifts_the_withdrawal(self):
        self.viewer.post('/people/%s/withdraw/' % self.maria)
        self.assertIn('action="/people/%s/sign-again/"' % self.maria, self.viewer.get('/people/%s/' % self.maria).content.decode())
        before = len(mail.outbox)
        self.assertEqual(self.viewer.post('/people/%s/sign-again/' % self.maria).status_code, 302)
        link = re.search(r'/approve/[\w-]+/', mail.outbox[before].body).group(0)
        self.assertEqual(mail.outbox[before].to, ['maria@example.com'])
        client = Client()
        reply = client.post(link, {'typed_name': 'Maria Rivera', 'agree': 'on'})
        self.assertEqual(reply.status_code, 200)
        person = household.find(household.load()[0], 'Maria Rivera')
        self.assertTrue(person['signed_on'])
        self.assertIsNone(person.get('withdrawn'))
        self.assertIn('Maria Rivera', [p['name'] for p in household.eligible(household.load()[0])])

    def test_only_the_relative_who_withdrew_can_ask_to_sign_again(self):
        self.assertEqual(self.viewer.post('/people/%s/sign-again/' % self.maria).status_code, 404)
        self.viewer.post('/people/%s/withdraw/' % self.maria)
        for who in (self.sam, self.dana, self.admin, self.helper):
            self.assertEqual(who.post('/people/%s/sign-again/' % self.maria).status_code, 404)

    def test_the_managing_member_can_still_upload_a_signed_form_for_a_withdrawn_relative(self):
        self.viewer.post('/people/%s/withdraw/' % self.maria)
        page = self.sam.get('/people/%s/' % self.maria).content.decode()
        self.assertIn('Upload a signed paper form', page)
        self.assertNotIn('Mail the approval link', page)

    def test_a_member_withdraws_their_own_permission_and_can_start_again(self):
        self.sam.post('/people/%s/withdraw/' % self.sam_slug)
        self.assertNotIn('Sam Rivera', [p['name'] for p in household.eligible(household.load()[0])])
        self.sam.post('/people/%s/withdraw/' % self.sam_slug, {'resume': '1'})
        self.assertIn('Sam Rivera', [p['name'] for p in household.eligible(household.load()[0])])


class ActivityRecordPerRole(Households):
    def lines(self, client):
        return client.get('/activity/').content.decode()

    def test_each_role_reads_its_own_share_of_the_record(self):
        self.dana.post('/team/sharing/', {'share': 'on'})
        admin_page, sam_page, dana_page, viewer_page = (self.lines(c) for c in (self.admin, self.sam, self.dana, self.viewer))
        self.assertIn('Approved a helper', admin_page)
        self.assertIn('Now shares details', admin_page)
        self.assertIn('Approved a helper', sam_page)
        self.assertNotIn('Now shares details', sam_page)
        self.assertIn('Now shares details', dana_page)
        self.assertNotIn('Approved a helper', dana_page)
        self.assertIn('Invited a viewer', viewer_page)
        self.assertNotIn('Approved a helper', viewer_page)
        self.assertNotIn('Now shares details', viewer_page)

    def test_an_invite_a_send_and_a_permission_change_are_all_recorded(self):
        self.sign_off()
        self.admin.post('/members/invite/', {'first_name': 'Pat', 'email': 'pat@example.com'})
        self.viewer.post('/people/%s/withdraw/' % self.maria)
        kinds = set(Activity.objects.values_list('kind', flat=True))
        self.assertTrue({'invited', 'helper_asked', 'helper_approved', 'permission'} <= kinds)


class FreshPasswordAndSessions(Households):
    def go_stale(self, client):
        session = client.session
        session[security.SIGNED_IN_KEY] = (timezone.now() - timedelta(minutes=16)).timestamp()
        session.save()

    def test_a_stale_sign_in_must_type_the_password_again_before_a_sensitive_change(self):
        self.go_stale(self.admin)
        reply = self.admin.post('/members/invite/', {'first_name': 'Pat', 'email': 'pat@example.com'})
        self.assertRedirects(reply, '/confirm/', fetch_redirect_response=False)
        self.assertIsNone(accounts.find('pat@example.com'))
        before = len(mail.outbox)
        wrong = self.admin.post('/confirm/', {'password': 'a-password-that-is-not-mine-at-all'})
        self.assertEqual(wrong.status_code, 200)
        self.assertContains(wrong, 'That password is not right.')
        self.assertRedirects(self.admin.post('/members/invite/', {'first_name': 'Pat', 'email': 'pat@example.com'}), '/confirm/', fetch_redirect_response=False)
        self.admin.post('/confirm/', {'password': PASSWORD})
        self.admin.post('/members/invite/', {'first_name': 'Pat', 'email': 'pat@example.com'})
        self.assertIsNotNone(accounts.find('pat@example.com'))
        self.assertEqual([m.subject for m in mail.outbox[before:]], ['You are invited to the family removal site'], 'no code is mailed to confirm a change')

    def test_each_sensitive_action_asks_for_the_password_when_stale(self):
        cases = [
            (self.admin, '/members/invite/', {'first_name': 'Pat', 'email': 'pat@example.com'}),
            (self.admin, '/weekly/on/', {}),
            (self.admin, '/weekly/off/', {}),
            (self.admin, '/team/handover/', {'member': accounts.find('sam@example.com').pk}),
            (self.admin, '/team/price/', {'price': '2'}),
            (self.admin, '/team/helpers/%d/decline/' % self.request.pk, {}),
            (self.admin, '/team/accounts/%d/remove/' % accounts.find('dana@example.com').pk, {}),
            (self.sam, '/team/helpers/invite/', {'email': 'riley@example.com'}),
            (self.sam, '/team/sharing/', {'share': 'on'}),
            (self.sam, '/people/%s/invite/' % self.maria, {'email': 'new@example.com'}),
            (self.sam, '/me/mailbox/', {'app_password': 'stand-in-app-password-1'}),
        ]
        for client, url, data in cases:
            self.go_stale(client)
            reply = client.post(url, data)
            self.assertEqual((url, reply.status_code, reply['Location']), (url, 302, '/confirm/'))
        self.assertIsNone(accounts.find('pat@example.com'))
        self.assertIsNotNone(accounts.find('dana@example.com'))
        self.assertTrue(self.household()['people'])

    def test_reading_a_page_never_asks_for_the_password(self):
        self.go_stale(self.admin)
        self.assertEqual(self.admin.get('/team/').status_code, 200)

    def test_sessions_last_twelve_hours_for_the_administrator_and_fourteen_days_for_everyone_else(self):
        self.assertAlmostEqual(self.admin.session.get_expiry_age(), 12 * 3600, delta=60)
        for who in (SAM, HELPER, VIEWER):
            self.assertAlmostEqual(self.clients[who].session.get_expiry_age(), 14 * 24 * 3600, delta=60, msg=who)


class HandOverTheAdministratorRole(Households):
    def administrators(self):
        return list(Profile.objects.filter(role=Profile.ADMINISTRATOR).values_list('user__email', flat=True))

    def test_the_role_moves_to_a_member_and_the_site_always_has_one_administrator(self):
        sam = accounts.find('sam@example.com')
        self.admin.post('/team/handover/', {'member': sam.pk})
        self.assertEqual(self.administrators(), ['sam@example.com'])
        self.assertEqual(Profile.objects.get(user__email=OPERATOR_MAILBOX).role, 'member')
        self.assertEqual(household.captain(self.household())['name'], 'Sam Rivera')
        self.assertEqual(self.sam.get('/').status_code, 302)
        fresh = self.sign_in('sam@example.com')
        self.assertEqual(fresh.get('/team/').status_code, 200)
        self.assertAlmostEqual(fresh.session.get_expiry_age(), 12 * 3600, delta=60)

    def test_the_old_administrators_sign_in_ends_and_they_can_no_longer_run_the_site(self):
        self.admin.post('/team/handover/', {'member': accounts.find('sam@example.com').pk})
        again = self.sign_in(OPERATOR_MAILBOX)
        self.assertEqual(again.post('/weekly/on/').status_code, 404)

    def test_relatives_added_from_the_command_line_stay_with_the_old_administrator(self):
        data, file = household.load()
        data['people'].append({'slug': 'lee-example', 'name': 'Lee Example', 'role': 'relative', 'city': 'Sampleville',
                               'state': 'California', 'emails': []})
        household.save(data, file)
        self.admin.post('/team/handover/', {'member': accounts.find('sam@example.com').pk})
        data = household.load()[0]
        self.assertEqual(policy.head_of(data, household.find(data, 'Lee Example')), 'avery-example')

    def test_a_restart_after_a_handover_to_a_member_with_another_mailbox_makes_no_second_administrator(self):
        sam = accounts.find('sam@example.com')
        self.admin.post('/team/handover/', {'member': sam.pk})
        data, file = household.load()
        household.captain(data)['mailbox'] = 'sam.letters@example.com'
        household.save(data, file)
        accounts.ensure_operator()
        self.assertEqual(self.administrators(), ['sam@example.com'])

    def test_only_a_member_with_details_can_take_the_role(self):
        for target in (accounts.find('casey@example.com'), accounts.find('maria@example.com')):
            self.admin.post('/team/handover/', {'member': target.pk})
        self.assertEqual(self.administrators(), [OPERATOR_MAILBOX])
