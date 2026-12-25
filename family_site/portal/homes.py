"""What each role's home page opens with: a greeting, one ring of companies done, one next step, the companies that already
deleted someone and, for the administrator, one line per household.

The administrator's lines follow the progress-only answer: a household that has not shared shows initials and counts, never a name.
"""

from django.urls import reverse
from django.utils import timezone

from . import chips, hh, removals
from .models import HelperRequest, Profile


def greeting():
    hour = timezone.localtime().hour
    return 'Good morning' if hour < 12 else 'Good afternoon' if hour < 18 else 'Good evening'


def ring(rows):
    """The one count the home page's ring shows: of every company asked for these people, how many have deleted them. A company is
    a letter or a people-search listing, counted as the tracker counts them, so the ring and each tracker agree."""
    total = sum(row['tally']['total'] for row in rows)
    deleted = sum(row['tally']['deleted'] for row in rows)
    # A household that does not share has no tracker the reader may open, so the ring leaves it out and says so.
    hidden = sum(1 for row in rows if not row['detail'])
    return {'deleted': deleted, 'total': total, 'percent': round(deleted * 100 / total) if total else 0, 'hidden': hidden}


def wins(rows, limit=6):
    """([item], how many more): companies on the Deleted chip, each with the first name of the person it deleted. Only people
    whose details the reader may see are counted, the same rule as the tracker link on their card."""
    found = [dict(item, first=row['first']) for row in rows if row['detail'] for item in row['company_items'] if item['chip']['key'] == chips.DELETED]
    return found[:limit], max(len(found) - limit, 0)


def households(groups):
    """One summary per household for the administrator: who, how many people, how many listings are gone, how many need the manager."""
    lines = []
    for group in groups:
        group_rows = group['rows']
        if not group_rows:
            continue
        shares = bool(group['head'] and group_rows[0]['detail'])
        found = sum(row['known']['removals']['found'] for row in group_rows)
        gone = sum(row['known']['removals']['gone'] for row in group_rows)
        head = group['head']
        lines.append({
            'name': (head['name'].split()[-1] + ' household') if shares else 'A household that does not share', 'shares': shares,
            'by': head['name'] if shares else '', 'initials': (group_rows[0]['initials'] if group_rows else '?'), 'hue': group['hue'],
            'people': len(group_rows), 'found': found, 'gone': gone, 'percent': round(gone * 100 / found) if found else 0,
            'waiting': sum(1 for row in group_rows if row['needs']), 'paused': any(row['paused'] for row in group_rows),
            'url': reverse('person', args=[group_rows[0]['person']['slug']]) if shares else reverse('progress', args=[group_rows[0]['token']])})
    return lines


def next_box(role, needs, weekly, pending):
    """The one next step, in the order the person would take it. Every box names what to press and why."""
    if role == Profile.ADMINISTRATOR and pending:
        return {'icon': 'users', 'kicker': 'Next for you', 'title': 'A member asked to add a helper' if pending == 1 else str(pending) + ' members asked to add a helper',
                'text': 'A helper would manage a household with its member. Nobody gets an account until you approve.', 'url': reverse('team'), 'button': 'Review the request'}
    if needs:
        item = needs[0]
        person, first = item['person'], item['first']
        more = ' ' + str(len(needs) - 1) + ' more wait below.' if len(needs) > 1 else ''
        if item['kind'] in ('again', 'unsigned'):
            return {'icon': 'pen', 'kicker': 'Next for you', 'title': 'Get ' + first + "'s approval" if item['kind'] == 'unsigned' else 'Mail ' + first + ' a new approval link',
                    'text': 'Nothing runs for ' + first + ' until they sign.' + more, 'url': reverse('person', args=[person['slug']]) + '#step-1', 'button': 'Open ' + first + "'s permission"}
        if item['kind'] == 'new_letters':
            return {'icon': 'mail', 'kicker': 'Next for you', 'title': 'Answer about ' + first + "'s new letters", 'text': str(item['count']) + ' new letters wait for your answer.' + more,
                    'url': reverse('person', args=[person['slug']]) + '#new-letters', 'button': 'Review the companies'}
        return {'icon': 'form', 'kicker': 'Next for you', 'title': 'Fill in ' + str(item['count']) + ' form' + ('s' if item['count'] != 1 else '') + ' for ' + first,
                'text': 'Some companies take requests only through their own form.' + more, 'url': reverse('forms', args=[person['slug']]), 'button': 'Open the forms'}
    if role == Profile.ADMINISTRATOR and weekly and weekly.get('state') != 'on':
        return {'icon': 'clock', 'kicker': 'Next for you', 'title': 'Turn on the weekly run', 'text': 'Every Monday the site writes new letters and reminders, sends them and reads replies, for every household.',
                'url': '#weekly-run', 'button': 'See the weekly run'}
    return {'icon': 'check', 'kicker': 'All clear', 'title': 'Nothing waits on you', 'text': 'The site keeps watching. It writes new letters each week and searches again when a removal is due.', 'url': '', 'button': '', 'quiet': True}


def pending_helpers():
    return HelperRequest.objects.filter(state=HelperRequest.PENDING).count()


def own_listings(person):
    """A relative's listings with their state, for their own page. Nothing here leaves the person's own record."""
    listings = []
    for item in removals.rows(person):
        row = item['row']
        listings.append({'name': row.site_name, 'gone': row.state == 'gone', 'when': row.gone_on if row.state == 'gone' else row.recheck_on, 'state': item['state']})
    return listings


def first_of(user, data):
    from . import policy
    slug = policy.own_household(user)
    person = hh.person_by_slug(data, slug) if slug else None
    return hh.first_name(person['name']) if person else user.email.split('@')[0]
