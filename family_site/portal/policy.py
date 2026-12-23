"""The one access policy. Every view is wrapped by guard() with a named action, and anything that is not is refused.

Roles: administrator (runs the site), member (manages one household), helper (a second manager of a member's household,
added with the administrator's approval), viewer (a relative who reads their own page). A denied request answers
"not found", never "forbidden", so a page's existence is not revealed to a role that may not use it.

What the administrator sees of another household follows the admin_sees answer, progress-only: counts and progress
for every household, and personal details only for a household that shares with the administrator or is on the
We handle it plan.
"""

import hashlib
import hmac
from dataclasses import dataclass
from functools import wraps

from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse

from family import household

from . import hh
from .models import Profile, ViewAccess

ADMIN, MEMBER, HELPER, VIEWER = Profile.ADMINISTRATOR, Profile.MEMBER, Profile.HELPER, Profile.VIEWER
EVERYONE = frozenset({ADMIN, MEMBER, HELPER, VIEWER})
MANAGERS = frozenset({ADMIN, MEMBER, HELPER})

# How much of one person a role may see. Each level includes the ones below it.
NONE, PROGRESS, VIEW, MANAGE = 0, 1, 2, 3


@dataclass(frozen=True)
class Rule:
    roles: frozenset = EVERYONE
    # The least a role must reach for the person in the URL; None when the action names no person.
    level: int = None
    # A POST needs a code mailed in the last 15 minutes of sign-in.
    fresh: bool = False
    # Reachable by a member who has not yet entered their own details.
    early: bool = False


RULES = {
    'home': Rule(),
    'activity': Rule(),
    'team': Rule(roles=MANAGERS),
    'confirm': Rule(early=True),
    'my_details': Rule(roles=frozenset({MEMBER}), early=True),
    'add_relative': Rule(roles=MANAGERS),
    'person_progress': Rule(level=PROGRESS),
    'person_read': Rule(level=VIEW),
    'person_manage': Rule(level=MANAGE),
    'withdraw': Rule(level=VIEW),
    'sign_again': Rule(level=VIEW),
    'invite_member': Rule(roles=frozenset({ADMIN}), fresh=True),
    'invite_helper': Rule(roles=frozenset({MEMBER}), fresh=True),
    'decide_helper': Rule(roles=frozenset({ADMIN}), fresh=True),
    'invite_viewer': Rule(level=MANAGE, fresh=True),
    'remove_account': Rule(roles=MANAGERS, fresh=True),
    'share_household': Rule(roles=frozenset({MEMBER}), fresh=True),
    'weekly_run': Rule(roles=frozenset({ADMIN}), fresh=True),
    'set_pace': Rule(roles=frozenset({ADMIN})),
    'mailbox': Rule(roles=frozenset({ADMIN, MEMBER}), fresh=True),
    'prices': Rule(roles=frozenset({ADMIN}), fresh=True),
    'settings': Rule(roles=frozenset({ADMIN})),
    'checkout': Rule(roles=frozenset({MEMBER}), early=True),
    'leave': Rule(roles=frozenset({MEMBER}), fresh=True, early=True),
    'handover': Rule(roles=frozenset({ADMIN}), fresh=True),
    'resign_all': Rule(roles=MANAGERS),
}

def role_of(user):
    profile = getattr(user, 'profile', None)
    return profile.role if profile else None


def can(user, action):
    """Whether the account's role may use a role-only action. Person actions are decided by level()."""
    rule = RULES[action]
    return bool(user.is_authenticated and role_of(user) in rule.roles)


def head_of(data, person):
    """The slug of the person whose household this person belongs to."""
    if hh.runs_alone(person):
        return person['slug']
    owner = person.get('added_by')
    if owner and hh.person_by_slug(data, owner):
        return owner
    operator = household.captain(data)
    return operator['slug'] if operator else ''


def own_household(user):
    """The head of the household the account manages, or '' for a viewer or a member with no details yet."""
    profile = user.profile
    if profile.role == HELPER:
        return profile.helps.profile.person_slug if profile.helps_id else ''
    if profile.role in (ADMIN, MEMBER):
        return profile.person_slug
    return ''


def shares_with_admin(head):
    """A household shares when its member turned sharing on or chose We handle it. The administrator's own household always does."""
    profile = Profile.objects.filter(person_slug=head, role__in=[MEMBER, ADMIN]).first()
    if profile is None:
        return False
    return profile.role == ADMIN or profile.shares_with_admin or profile.plan == Profile.WE_HANDLE


def level(user, data, person):
    if person is None or role_of(user) is None:
        return NONE
    role = role_of(user)
    head = head_of(data, person)
    if role in MANAGERS:
        if head and head == own_household(user):
            return MANAGE
    granted = ViewAccess.objects.filter(user=user, person_slug=person['slug']).exists()
    if granted:
        return VIEW
    if role == ADMIN:
        return VIEW if shares_with_admin(head) else PROGRESS
    return NONE


def owns_permission(user, person):
    """Whether this account is the person themselves: their own record, or an address the household record lists for them."""
    address = user.email.lower()
    return person['slug'] == getattr(user.profile, 'person_slug', None) or address in {
        (person.get('approval_email') or '').lower(), *[item.lower() for item in person.get('emails') or []]}


def opaque(slug):
    """A link id for a household the administrator may not read: a person's slug is their name in lower case, so it is never put in a link."""
    from django.conf import settings
    return hmac.new(settings.SECRET_KEY.encode(), slug.encode(), hashlib.sha256).hexdigest()[:20]


def slug_from_opaque(token):
    data = household.load()[0]
    return next((person['slug'] for person in data['people'] if hmac.compare_digest(opaque(person['slug']), token or '')), None)


def household_slugs(data, head):
    return {person['slug'] for person in data['people'] if head_of(data, person) == head}


def visible(user, data):
    """The people this account may at least see progress for."""
    return [person for person in data['people'] if level(user, data, person) >= PROGRESS]


def can_manage(user, person, data=None):
    data = data or household.load()[0]
    return level(user, data, person) >= MANAGE


def can_read_details(user, person, data=None):
    data = data or household.load()[0]
    return level(user, data, person) >= VIEW


def public(view):
    """A page that is open on purpose: a mailed link, the health check, the first setup. Its own token is its check."""
    view.policy_action = 'public'
    return view


def _sign_in(request):
    from django.contrib.auth.views import redirect_to_login
    return redirect_to_login(request.get_full_path(), reverse('account_login'))


def guard(action, via=None):
    """Wrap a view so it runs only for a role the action allows, and, for a person, only at the level it needs.

    via maps the URL's arguments to a person slug for a view whose URL has none, such as a job.
    """
    rule = RULES[action]

    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            from . import activity, security
            user = request.user
            if not user.is_authenticated:
                return _sign_in(request)
            if role_of(user) not in rule.roles:
                raise Http404()
            if user.profile.role == MEMBER and not user.profile.person_slug and not rule.early:
                return redirect('my_details')
            if rule.level is not None:
                slug = via(kwargs) if via else kwargs.get('slug')
                data = household.load()[0]
                person = hh.person_by_slug(data, slug) if slug else None
                got = level(user, data, person)
                if got < rule.level:
                    raise Http404()
                if got >= VIEW and role_of(user) == ADMIN and head_of(data, person) != own_household(user) and request.method == 'GET':
                    activity.record_opening(user, person, data, detail='Opened the details of ' + hh.first_name(person['name']) + "'s household")
            if rule.fresh and request.method not in ('GET', 'HEAD') and not security.is_fresh(request):
                security.remember_page(request)
                return redirect('confirm')
            return view(request, *args, **kwargs)
        wrapped.policy_action = action
        return wrapped
    return decorate


class RefuseUnguarded:
    """Deny by default: a page that no policy action wraps, and is not marked public, answers not found."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        module = getattr(view, '__module__', '') or ''
        if getattr(view, 'policy_action', None) or module.startswith('allauth.'):
            return None
        raise Http404()
