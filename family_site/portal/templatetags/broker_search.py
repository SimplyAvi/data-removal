"""The person page's part about the broker search, so the page's own view stays as it is."""

from datetime import datetime

from django import template
from django.utils import formats, timezone

from .. import brokers, removals, searches
from ..models import Job

register = template.Library()


@register.filter
def when(text):
    """A saved time (UTC, ISO 8601) in this site's time zone, as people read it."""
    try:
        moment = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return ''
    return formats.date_format(timezone.localtime(moment), 'M j, Y, g:i A')


@register.inclusion_tag('portal/search_card.html')
def search_card(person, manage):
    found = searches.all_for(person['slug'])
    last = next((record for record in found if record['state'] == 'done'), None)
    return {
        'person': person, 'manage': manage, 'last': last, 'count': len(found), 'sites': len(brokers.BROKERS),
        'summary': searches.summary(last) if last else None,
        'running': Job.objects.filter(person_slug=person['slug'], kind='broker_search', state='running').first(),
        'may_search': manage and (person.get('alone') or person.get('signed_on')),
        'past': person.get('past_addresses') or [],
    }


@register.inclusion_tag('portal/removals_card.html', takes_context=True)
def removals_card(context, person, manage):
    shown = removals.rows(person)
    return {
        'request': context['request'], 'csrf_token': context['csrf_token'], 'person': person, 'manage': manage, 'rows': shown,
        'counts': removals.counts(person['slug']), 'due': [item for item in shown if item['due']],
        'may_search': manage and (person.get('alone') or person.get('signed_on')),
        'max_resends': removals.MAX_RESENDS, 'days': removals.RECHECK_DAYS, 'pass_note': removals.pass_note(),
    }
