"""Words and shapes the pages share: plain dates and a person's initials."""

from datetime import date, datetime

from django import template
from django.utils import timezone

from ..plain import day_words

register = template.Library()


@register.filter
def plain_date(value):
    """A saved day or time (ISO 8601, or a date) as people say it: November 16."""
    if isinstance(value, datetime):
        day = timezone.localtime(value).date() if timezone.is_aware(value) else value.date()
    elif isinstance(value, date):
        day = value
    else:
        try:
            moment = datetime.fromisoformat(str(value))
        except (TypeError, ValueError):
            return str(value or '')
        day = timezone.localtime(moment).date() if timezone.is_aware(moment) else moment.date()
    return day_words(day)


@register.filter
def initials(name):
    from .. import overview
    return overview.initials(name)
