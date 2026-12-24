"""The person page's part about the broker search, so the page's own view stays as it is."""

from datetime import datetime

from django import template

from .. import brokers, removals, searches
from ..models import Job
from .look import plain_date

register = template.Library()


@register.filter
def when(text):
    """A saved time (UTC, ISO 8601) as a day in this site's time zone, such as November 16."""
    try:
        datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return ''
    return plain_date(text)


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


@register.inclusion_tag('portal/_company.html')
def company(card):
    """A company's name that opens its card on hover, tap or focus: see companies.card for what the card holds."""
    return {'company': card}
