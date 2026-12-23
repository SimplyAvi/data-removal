"""The activity record: who invited, approved, removed, shared, opened another household, sent or changed a permission.

Each role reads its own share of it: the administrator the whole site, a member or helper their household, a
viewer what concerns their own page.
"""

from . import policy
from .models import Activity, ViewAccess

KINDS = {
    'invited': 'Invited', 'helper_asked': 'Asked to add a helper', 'helper_approved': 'Approved a helper', 'helper_declined': 'Declined a helper',
    'removed': 'Removed access', 'shared': 'Sharing changed', 'opened': 'Opened another household', 'sent': 'Sent',
    'permission': 'Permission changed', 'handover': 'Handed over the administrator role', 'price': 'Price changed',
    'weekly': 'Weekly run changed', 'mailbox': 'Mailbox changed', 'signed': 'Permission signed',
}


def _record():
    from family import household
    return household.load()[0]


def record(user, kind, *, person=None, data=None, household='', detail=''):
    """Write one line. The head of the household comes from the person unless it is given."""
    if person is not None and not household:
        household = policy.head_of(data or _record(), person)
    return Activity.objects.create(
        kind=kind, actor=user if user is not None and user.is_authenticated else None,
        actor_email=user.email if user is not None and user.is_authenticated else '',
        household=household, person_slug=person['slug'] if person else '', detail=detail[:300])


def visible_to(user, limit=200):
    role = policy.role_of(user)
    rows = Activity.objects.all()
    if role == policy.ADMIN:
        return list(rows[:limit])
    if role in (policy.MEMBER, policy.HELPER):
        return list(rows.filter(household=policy.own_household(user))[:limit])
    mine = list(ViewAccess.objects.filter(user=user).values_list('person_slug', flat=True))
    return [row for row in rows.filter(person_slug__in=mine)[:limit]]
