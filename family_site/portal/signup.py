"""Sign up: a form with a password, and the account works at once.

The household record is not touched until the new member enters their own details. The address is confirmed afterwards by
one press of a mailed link, because a password reset code goes only to a confirmed address.
"""

from django.contrib.auth import get_user_model, login
from django.db import transaction
from django.utils import timezone

from . import accounts
from .models import Profile

PLANS = {Profile.DIY: 'Do it yourself', Profile.WE_HANDLE: 'We handle it'}

# What the person ticks the box to agree to. The page lists these; keep them true of what the site does.
AGREEMENT = [
    'The site writes and sends deletion requests to data brokers and people-search sites in my name and my relatives\' names, only after each person has signed their own permission.',
    'My details go only to the companies being asked to delete them, and are kept in this household\'s records on the computer that runs this site.',
    'Each household sees only its own people. The administrator sees counts and progress for mine, and my details only if I choose We handle it or share them, and I see each time they look.',
    'I can stop at any time from the Stop and delete page, which ends every request and deletes my household\'s records. A request already sent is not undone.',
    'No payment is taken yet: the checkout is a stand-in that charges nothing.',
]


class SignupError(Exception):
    pass


def is_open():
    """People can sign up only once the site has an administrator to run it."""
    return accounts.administrator() is not None


def create(request, first_name, email, password, plan):
    """Make the member with their password and sign them in. The caller mails the address-confirmation link, because the account stands even when that mail fails. Raises SignupError for an address that has an account."""
    email = accounts.normal(email)
    if plan not in PLANS:
        raise SignupError('Choose a plan.')
    with transaction.atomic():
        if accounts.find(email):
            raise SignupError('That address already has an account. Sign in, press Forgot your password, or, if an invitation link ran out, ask whoever invited you to invite you again.')
        user = accounts.create_account(email, Profile.MEMBER, password=password)
        get_user_model().objects.filter(pk=user.pk).update(first_name=first_name)
        Profile.objects.filter(user=user).update(plan=plan, agreed_at=timezone.now())
    user.refresh_from_db()
    login(request, user, backend='allauth.account.auth_backends.AuthenticationBackend')
    return user
