"""What the signed-in page frame needs: the side menu for the account's role, and who is signed in.

The menu is built from the role, so a role is never offered a page it cannot open; the policy still decides each request.
"""

from family import household

from . import company_forms, hh, overview, policy
from .models import HelperRequest, Profile, ViewAccess

ROLE_NAMES = {Profile.ADMINISTRATOR: 'Administrator', Profile.MEMBER: 'Member', Profile.HELPER: 'Helper', Profile.VIEWER: 'Your own results'}


def _item(label, url, icon, names=(), badge=0):
    return {'label': label, 'url': url, 'icon': icon, 'names': names, 'badge': badge}


def _own_slug(user):
    if user.profile.role == Profile.VIEWER:
        access = ViewAccess.objects.filter(user=user).order_by('id').first()
        return access.person_slug if access else ''
    return policy.own_household(user)


def nav(request):
    user = request.user
    if not user.is_authenticated or not hasattr(user, 'profile'):
        return {'shell': None}
    from django.urls import reverse
    role = user.profile.role
    data = household.load()[0]
    slug = _own_slug(user)
    head = hh.person_by_slug(data, slug) if slug else None
    first = hh.first_name(head['name']) if head else ''
    family = head['name'].split()[-1] if head else ''
    own = ''
    if role == Profile.VIEWER:
        own = reverse('person', args=[slug]) if slug else ''
        items = [_item('My results', reverse('index'), 'eye', ('index',))]
        if own:
            items += [_item('Proof', own + '#step-4', 'search'), _item('My permission', own + '#permission', 'shield')]
        items.append(_item('Activity', reverse('activity'), 'activity', ('activity',)))
        return {'shell': {'links': items, 'role': role, 'badge': ROLE_NAMES[role] + ' · read only', 'who': first or user.email, 'initials': overview.initials(head['name']) if head else user.email[:2].upper(), 'sections': []}}
    sections = []
    if role == Profile.ADMINISTRATOR:
        waiting = HelperRequest.objects.filter(state=HelperRequest.PENDING).count()
        items = [_item('Overview', reverse('index'), 'home', ('index',)), _item('Households', reverse('index') + '#households', 'users'),
                 _item('People and access', reverse('team'), 'key', ('team', 'decide_helper'), waiting),
                 _item('Weekly run', reverse('index') + '#weekly-run', 'clock'), _item('Mail setup', reverse('my_mailbox'), 'mail', ('my_mailbox',)),
                 _item('Settings', reverse('settings'), 'gear', ('settings',)),
                 _item('Activity', reverse('activity'), 'activity', ('activity',))]
        if head:
            sections.append({'title': 'Your own household', 'links': [_item(head['name'], reverse('person', args=[slug]), 'home', ('person',))]})
        badge = ROLE_NAMES[role]
    else:
        items = [_item('Home', reverse('index'), 'home', ('index',))]
        if head:
            waiting = company_forms.count(head)
            items += [_item(family + ' household', reverse('person', args=[slug]), 'users', ('person',)),
                      _item('Forms to fill in', reverse('forms', args=[slug]), 'form', ('forms',), waiting),
                      _item('Calls and mail', reverse('stop', args=[slug]), 'phone', ('stop',))]
        items += [_item('Helpers and viewers', reverse('team'), 'key', ('team',)), _item('Activity', reverse('activity'), 'activity', ('activity',))]
        if role == Profile.MEMBER:
            items.append(_item('Stop and delete', reverse('leave'), 'stop', ('leave',)))
        badge = ROLE_NAMES[role] + (' · ' + family + ' household' if family else '')
    return {'shell': {'links': items, 'sections': sections, 'role': role, 'badge': badge, 'who': first or user.email,
                      'initials': overview.initials(head['name']) if head else user.email[:2].upper()}}


def confirmation(request):
    """Whether the signed-in account still has to press the link mailed to its address, so every page can say so."""
    from . import accounts
    user = request.user
    if not user.is_authenticated or not hasattr(user, 'profile'):
        return {}
    return {'address_unconfirmed': not accounts.is_confirmed(user)}
