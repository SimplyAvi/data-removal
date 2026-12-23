"""Sessions and the fresh code: how long a sign-in lasts, how an account's sessions end, and when a mailed code is asked again."""

import hashlib
import secrets
from datetime import timedelta

from django.contrib.auth.signals import user_logged_in
from django.contrib.sessions.models import Session
from django.core.mail import send_mail
from django.dispatch import receiver
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from .models import Confirmation, Profile

ADMIN_SESSION = 12 * 3600
OTHER_SESSION = 14 * 24 * 3600
FRESH = timedelta(minutes=15)
CODE_LIFE = timedelta(minutes=10)
MAX_TRIES = 3
MAX_CODES_PER_HOUR = 5
SIGNED_IN_KEY = 'signed_in_at'


def session_seconds(user):
    profile = getattr(user, 'profile', None)
    return ADMIN_SESSION if profile and profile.role == Profile.ADMINISTRATOR else OTHER_SESSION


@receiver(user_logged_in)
def start_session(sender, request, user, **kwargs):
    """Sets how long this sign-in lasts and marks the moment the mailed sign-in code was typed."""
    if request is None:
        return
    request.session.set_expiry(session_seconds(user))
    request.session[SIGNED_IN_KEY] = timezone.now().timestamp()


def is_fresh(request):
    stamp = request.session.get(SIGNED_IN_KEY)
    return bool(stamp) and timezone.now().timestamp() - stamp <= FRESH.total_seconds()


def end_sessions(user):
    """Every sign-in of the account ends now, so a removed or demoted account cannot keep a session."""
    ours = str(user.pk)
    for session in Session.objects.filter(expire_date__gte=timezone.now()):
        if session.get_decoded().get('_auth_user_id') == ours:
            session.delete()


def remember_page(request):
    back = request.META.get('HTTP_REFERER', '')
    host_ok = url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()})
    request.session['after_confirm'] = back if back and host_ok else '/'


def _digest(user, code):
    return hashlib.sha256((str(user.pk) + ':' + code + ':' + user.email).encode('utf-8')).hexdigest()


class ConfirmError(Exception):
    pass


def send_code(user):
    now = timezone.now()
    if Confirmation.objects.filter(user=user, created__gte=now - timedelta(hours=1)).count() >= MAX_CODES_PER_HOUR:
        raise ConfirmError('Too many codes were sent in the last hour. Try again later.')
    if Confirmation.objects.filter(user=user, created__gte=now - timedelta(seconds=30)).exists():
        raise ConfirmError('A code was just sent. Wait half a minute before asking again.')
    code = ''.join(secrets.choice('0123456789') for _ in range(6))
    send_mail('Your confirmation code: ' + code, 'Your 6-digit code is ' + code + '. It works for 10 minutes. '
              'Type it on the page that asked. If you did not ask for it, ignore this mail.\n', None, [user.email])
    Confirmation.objects.create(user=user, code_digest=_digest(user, code))


def check_code(request, code):
    """Accept the newest unexpired code, three tries each. A good code makes this sign-in fresh again."""
    row = Confirmation.objects.filter(user=request.user, created__gte=timezone.now() - CODE_LIFE).order_by('-created', '-id').first()
    if row is None or row.attempts >= MAX_TRIES:
        raise ConfirmError('That code has expired or was tried too many times. Ask for a new one.')
    row.attempts += 1
    row.save(update_fields=['attempts'])
    if not secrets.compare_digest(row.code_digest, _digest(request.user, code.strip())):
        raise ConfirmError('That code is not right.')
    Confirmation.objects.filter(user=request.user).delete()
    request.session[SIGNED_IN_KEY] = timezone.now().timestamp()
