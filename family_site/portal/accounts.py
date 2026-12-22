"""Accounts exist only because someone invited them: the operator, or a member inviting a viewer."""

from django.contrib.auth import get_user_model
from django.db import transaction

from allauth.account.models import EmailAddress

from . import hh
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
        create_account(address, Profile.OPERATOR, person_slug=slug)
        made.append(normal(address))
    return made


def grant_view(user, person_slug, granted_by):
    return ViewAccess.objects.get_or_create(user=user, person_slug=person_slug, defaults={'granted_by': granted_by})[0]
