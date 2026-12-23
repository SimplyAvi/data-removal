"""Open sign-up lets a stranger try names and addresses, so every refusal that would show one is already held elsewhere reads the same,
and each member may be refused only a few times a day."""

from datetime import timedelta

from django.utils import timezone

from .models import Refusal

PER_DAY = 5
TOO_MANY = 'Too many names or addresses were refused today. Try again tomorrow.'


def exhausted(user):
    return Refusal.objects.filter(user=user, created__gte=timezone.now() - timedelta(days=1)).count() >= PER_DAY


def note(user):
    Refusal.objects.create(user=user)
