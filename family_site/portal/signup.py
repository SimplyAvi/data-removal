"""Sign up: a form, then a 6-digit code mailed to the address, and only then an account.

Nothing exists until the code is typed: the form is held as a PendingSignup row, with a digest of the code, and the
household record is not touched until the new member enters their own details.
"""

import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from allauth.account.models import EmailAddress

from . import accounts
from .models import PendingSignup, Profile

CODE_LIFE = timedelta(minutes=10)
MAX_TRIES = 3
SESSION_KEY = 'signup_pending'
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


def _digest(pending_id, email, code):
    message = (str(pending_id) + ':' + code + ':' + email).encode('utf-8')
    return hmac.new(settings.SECRET_KEY.encode('utf-8'), message, hashlib.sha256).hexdigest()


def is_open():
    """People can sign up only once the site has an administrator to run it."""
    return accounts.administrator() is not None


def _expire():
    PendingSignup.objects.filter(created__lt=timezone.now() - CODE_LIFE).delete()


def start(first_name, email, plan):
    """Hold the form and mail its code. An address that already has an account is told so by mail and gets no second account.

    Returns the pending row, or None for an existing account; the page reads the same either way, so it never says which.
    """
    email = accounts.normal(email)
    if plan not in PLANS:
        raise SignupError('Choose a plan.')
    _expire()
    PendingSignup.objects.filter(email=email).delete()
    if accounts.find(email):
        send_mail('You already have an account', 'Hi ' + first_name + ',\n\nSomeone used this address to sign up, and it already has an account. '
                  'Sign in at ' + settings.SITE_URL + '/sign-in/ and a 6-digit code is mailed to you. If it was not you, ignore this mail.\n', None, [email])
        return None
    code = ''.join(secrets.choice('0123456789') for _ in range(6))
    with transaction.atomic():
        pending = PendingSignup.objects.create(first_name=first_name.strip(), email=email, plan=plan, agreed_at=timezone.now(), code_digest='x')
        pending.code_digest = _digest(pending.pk, email, code)
        pending.save(update_fields=['code_digest'])
    send_mail('Your sign-up code: ' + code, 'Hi ' + first_name + ',\n\nYour 6-digit code is ' + code + '. It works for 10 minutes. '
              'Type it on the Sign up page to finish. If you did not ask for it, ignore this mail and nothing is created.\n', None, [email])
    return pending


def remember(request, form, pending):
    """What the code page needs, kept in the session whether or not a pending row exists, so the page reads the same for every address."""
    request.session[SESSION_KEY] = {'pending': pending.pk if pending else 0, 'email': accounts.normal(form['email']),
                                    'first_name': form['first_name'], 'plan': form['plan']}


def pending_of(request):
    _expire()
    held = request.session.get(SESSION_KEY) or {}
    return PendingSignup.objects.filter(pk=held.get('pending') or 0).first()


def accept(request, pending, code):
    """Check the code (three tries), then make the account, sign it in and return it. The pending row ends here."""
    if pending.attempts >= MAX_TRIES:
        pending.delete()
        raise SignupError('That code was tried too many times. Start again.')
    pending.attempts += 1
    pending.save(update_fields=['attempts'])
    if not secrets.compare_digest(pending.code_digest, _digest(pending.pk, pending.email, code.strip())):
        if pending.attempts >= MAX_TRIES:
            pending.delete()
            raise SignupError('That code is not right, and it was tried three times. Start again.')
        raise SignupError('That code is not right.')
    with transaction.atomic():
        if accounts.find(pending.email):
            pending.delete()
            raise SignupError('That code is not right.')
        user = accounts.create_account(pending.email, Profile.MEMBER)
        get_user_model().objects.filter(pk=user.pk).update(first_name=pending.first_name)
        Profile.objects.filter(user=user).update(plan=pending.plan, agreed_at=pending.agreed_at)
        EmailAddress.objects.filter(user=user).update(verified=True)
        pending.delete()
    request.session.pop(SESSION_KEY, None)
    user.refresh_from_db()
    login(request, user, backend='allauth.account.auth_backends.AuthenticationBackend')
    return user
