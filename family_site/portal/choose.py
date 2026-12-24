"""The mailed one-time link that lets an invited person choose their first password.

It lasts 7 days and works once, and only a digest of it is stored, like the links for a relative's permission and a phone page.
Opening it proves the person owns the mailbox, so it also confirms the address.
"""

import hashlib
import secrets
from datetime import timedelta

from django.contrib.auth import login
from django.db import transaction
from django.utils import timezone

from allauth.account.models import EmailAddress

from .models import PasswordLink

LINK_DAYS = 7


def _digest(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def issue(user):
    """A new link for the account; an earlier unused one stops working. Returns the token to mail."""
    PasswordLink.objects.filter(user=user, used_at__isnull=True).delete()
    token = secrets.token_urlsafe(32)
    PasswordLink.objects.create(user=user, token_digest=_digest(token), expires=timezone.now() + timedelta(days=LINK_DAYS))
    return token


def lookup(token):
    link = PasswordLink.objects.filter(token_digest=_digest(token or '')).select_related('user').first()
    if link is None or link.used_at or link.expires < timezone.now():
        return None
    return link


def finish(request, link, password):
    """Set the password, confirm the address, spend the link and sign the person in."""
    user = link.user
    with transaction.atomic():
        claimed = PasswordLink.objects.filter(pk=link.pk, used_at__isnull=True).update(used_at=timezone.now())
        if not claimed:
            return None
        user.set_password(password)
        user.save(update_fields=['password'])
        EmailAddress.objects.filter(user=user).update(verified=True)
    login(request, user, backend='allauth.account.auth_backends.AuthenticationBackend')
    return user
