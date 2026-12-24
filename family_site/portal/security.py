"""Sessions and the password: how long a sign-in lasts, how an account's sessions end, when the password is asked again, and the lock after 100 wrong tries."""

from datetime import timedelta

from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.contrib.sessions.models import Session
from django.core.mail import send_mail
from django.db.models import F
from django.dispatch import receiver
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from allauth.account.signals import password_reset

from .models import Profile

LOCK_AT = 100
ADMIN_SESSION = 12 * 3600
OTHER_SESSION = 14 * 24 * 3600
FRESH = timedelta(minutes=15)
SIGNED_IN_KEY = 'signed_in_at'


def session_seconds(user):
    profile = getattr(user, 'profile', None)
    return ADMIN_SESSION if profile and profile.role == Profile.ADMINISTRATOR else OTHER_SESSION


@receiver(user_logged_in)
def start_session(sender, request, user, **kwargs):
    """Sets how long this sign-in lasts and marks the moment the password was typed, and a good sign-in clears the count of wrong tries."""
    if request is None:
        return
    request.session.set_expiry(session_seconds(user))
    request.session[SIGNED_IN_KEY] = timezone.now().timestamp()
    Profile.objects.filter(user=user, failed_in_a_row__gt=0).update(failed_in_a_row=0)


def count_failure(profile):
    """One more wrong password in a row; the hundredth turns the password off, ends the sessions and mails a notice."""
    Profile.objects.filter(pk=profile.pk).update(failed_in_a_row=F('failed_in_a_row') + 1)
    profile.refresh_from_db()
    if profile.failed_in_a_row >= LOCK_AT:
        profile.user.set_unusable_password()
        profile.user.save(update_fields=['password'])
        end_sessions(profile.user)
        send_mail('Your password was turned off', 'There were ' + str(LOCK_AT) + ' wrong passwords in a row for ' + profile.user.email + ', so the password was turned off.\n\n'
                  'Press Forgot your password on the sign-in page to choose a new one.\n', None, [profile.user.email], fail_silently=True)


@receiver(user_login_failed)
def count_wrong_password(sender, credentials, **kwargs):
    """The 100th wrong password in a row turns the account's password off, and a mail says so. Only Forgot your password turns it back on.

    The count is per account, not per address, so a stranger cannot lock an account faster than the rate limits allow:
    allauth already holds an account after 5 wrong tries in 5 minutes.
    """
    address = (credentials.get('email') or credentials.get('username') or '').strip().lower()
    profile = Profile.objects.filter(user__email__iexact=address).select_related('user').first() if address else None
    if profile is None or not profile.user.has_usable_password():
        return
    count_failure(profile)


@receiver(password_reset)
def after_reset(sender, request, user, **kwargs):
    """A reset ends every sign-in of the account and lifts the lock: the person types the new password to get back in."""
    end_sessions(user)
    Profile.objects.filter(user=user).update(failed_in_a_row=0)


def confirm_password(request, typed):
    """Whether the typed password is this account's. A right one makes this sign-in fresh again, for another 15 minutes."""
    if not password_is_right(request.user, typed):
        return False
    request.session[SIGNED_IN_KEY] = timezone.now().timestamp()
    return True


def password_is_right(user, typed):
    """Every place the site asks for the password counts a wrong one toward the lock, so a stolen session cannot guess it without end."""
    if user.check_password(typed or ''):
        Profile.objects.filter(user=user, failed_in_a_row__gt=0).update(failed_in_a_row=0)
        return True
    profile = Profile.objects.filter(user=user).select_related('user').first()
    if profile is not None and user.has_usable_password():
        count_failure(profile)
    return False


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


