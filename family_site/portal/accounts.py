"""Accounts exist only because someone invited them: the administrator, a member, or an approved helper."""

from django.contrib.auth import get_user_model
from django.db import transaction

from allauth.account.models import EmailAddress

from . import hh, security
from .models import Profile, ViewAccess

User = get_user_model()


def normal(email):
    return email.strip().lower()


def create_account(email, role, invited_by=None, person_slug=''):
    """A user with no password. The mailed code is the only way in, so owning the mailbox is the proof."""
    email = normal(email)
    with transaction.atomic():
        user = User(username=email, email=email)
        user.set_unusable_password()
        user.save()
        EmailAddress.objects.create(user=user, email=email, primary=True, verified=False)
        Profile.objects.create(user=user, role=role, invited_by=invited_by, person_slug=person_slug)
    return user


def find(email):
    return User.objects.filter(email__iexact=normal(email)).first()


def ensure_operator():
    """The operator signs in with the mailbox that sends for the household. Returns the addresses made."""
    try:
        with hh.session() as data:
            from family import household
            captain = household.captain(data)
            if not captain:
                return []
            address, slug = captain['mailbox'], captain['slug']
    except hh.HouseholdError:
        return []
    made = []
    user = find(address)
    if user is None:
        create_account(address, Profile.ADMINISTRATOR, person_slug=slug)
        made.append(normal(address))
    return made


def grant_view(user, person_slug, granted_by):
    return ViewAccess.objects.get_or_create(user=user, person_slug=person_slug, defaults={'granted_by': granted_by})[0]


def create_helper(email, member, invited_by):
    """A second manager of the member's household. Only an administrator's approval reaches this."""
    user = create_account(email, Profile.HELPER, invited_by=invited_by)
    Profile.objects.filter(user=user).update(helps=member)
    return user


def remove(user):
    """Take an account away. Its sessions end at once, and a member's helpers go with them."""
    for helper in User.objects.filter(profile__helps=user):
        security.end_sessions(helper)
        helper.delete()
    security.end_sessions(user)
    user.delete()


def administrator():
    return User.objects.filter(profile__role=Profile.ADMINISTRATOR).first()


def hand_over(current, successor):
    """Make a member the administrator and the current administrator a member, so the site never has none.

    The household record names its operator too: that record's captain role moves with it, because the site's own
    mail goes from the captain's mailbox.
    """
    if successor.profile.role != Profile.MEMBER or not successor.profile.person_slug:
        raise ValueError('Only a member who has entered their details can take over.')
    with transaction.atomic():
        with hh.session() as data:
            old = hh.person_by_slug(data, current.profile.person_slug)
            new = hh.person_by_slug(data, successor.profile.person_slug)
            if old is None or new is None:
                raise ValueError('The household record is missing one of them.')
            old['role'] = 'member'
            old['self'] = True
            new['role'] = 'captain'
            new.pop('added_by', None)
            old['added_by'] = new['slug']
        Profile.objects.filter(user=successor).update(role=Profile.ADMINISTRATOR, invited_by=None)
        Profile.objects.filter(user=current).update(role=Profile.MEMBER, invited_by=successor)
    security.end_sessions(successor)
    security.end_sessions(current)
