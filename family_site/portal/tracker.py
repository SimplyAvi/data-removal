"""The tracker: every company asked for one person, grouped by what stands, and one page per company with its dated history.

A company is one letters-tool request or one people-search listing. Both land on the same five chips (chips.py), so the
tracker, What was sent and step 4 word a row the same way. Nothing here shows an address or a code.
"""

import re
from datetime import date

from django.urls import reverse

from . import chips, history, hh, removals

# Needs you first because it is the only group that asks anything of the person; Deleted last because it is done.
ORDER = [chips.NEEDS, chips.PROGRESS, chips.REQUESTED, chips.NOT_SENT, chips.DELETED]
REPLY_WORDS = {
    'deleted': ('{co} wrote that {first}\'s details are deleted', ''), 'acknowledged': ('{co} said the request arrived', ''),
    'no_record': ('{co} said it holds nothing on {first}', ''), 'suppressed': ('{co} said {first} is opted out', 'Deletion is not confirmed.'),
    'bounced': ('The request did not arrive', 'The email address for requests no longer works.'),
}
PRIVATE = re.compile(r'@|https?:|www\.', re.I)


def _day(text):
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _letter_item(row, person):
    request = row['request']
    due = request.get('due_at')
    return {'kind': 'letter', 'key': row['ref'], 'name': row['broker'], 'company': row['company'], 'chip': row['chip'], 'when': row['when'],
            'sentence': row['sentence'], 'due': date.fromtimestamp(due) if due and row['chip']['key'] in (chips.REQUESTED, chips.PROGRESS) else None,
            'url': reverse('company', args=[person['slug'], 'letter', row['ref']])}


def _listing_item(item, person):
    row = item['row']
    return {'kind': 'listing', 'key': row.site_key, 'name': row.site_name, 'company': item['company'], 'chip': item['chip'], 'when': item['when'],
            'sentence': item['sentence'] + (' This is try ' + item['tries'] + '.' if item['tries'] else ''),
            'due': row.recheck_on if item['chip']['key'] in (chips.REQUESTED, chips.PROGRESS) else None,
            'url': reverse('company', args=[person['slug'], 'listing', row.site_key])}


def items(person):
    found = [_letter_item(row, person) for row in history.rows(person)] + [_listing_item(item, person) for item in removals.rows(person)]
    found.sort(key=lambda item: item['name'].casefold())
    return found


def groups(found):
    """[{chip, items}] in ORDER, leaving out a group with nothing in it."""
    return [{'chip': chips.chip(key), 'items': [item for item in found if item['chip']['key'] == key]} for key in ORDER
            if any(item['chip']['key'] == key for item in found)]


def counts(found):
    """How many companies sit on each chip, and the three numbers the home page cards show."""
    by = {key: sum(1 for item in found if item['chip']['key'] == key) for key in ORDER}
    return {'total': len(found), 'by': by, 'requested': by[chips.REQUESTED], 'progress': by[chips.PROGRESS], 'deleted': by[chips.DELETED],
            'needs': by[chips.NEEDS], 'not_sent': by[chips.NOT_SENT]}


def next_due(found):
    """The soonest answer date still ahead, and the companies due that day. Only letters count: a listing's recheck day is the
    site's own search, not a company's answer. None when no letter waits on an answer."""
    today = date.today()
    dated = [item for item in found if item['due'] and item['kind'] == 'letter' and item['due'] >= today]
    if not dated:
        return None
    soonest = min(item['due'] for item in dated)
    return {'day': soonest, 'names': [item['name'] for item in dated if item['due'] == soonest]}


def _event(day, tone, title, text='', link=None):
    return {'sort': day.toordinal() if day else 0, 'day': chips.short_day(day) if day else '', 'tone': tone, 'title': title, 'text': text, 'link': link}


def _letter_events(row, person, first):
    """Dated lines for a letter. The sent event comes from sent_at, in local time like every other date on the page; the tool's own
    log lines are in UTC days and in its own words, so only the ones that read plainly are shown, reworded."""
    request, name = row['request'], row['broker']
    events = []
    for line in request.get('log') or []:
        day, text = _day(str(line)), str(line)[10:].strip()
        if not day or PRIVATE.search(text):
            continue
        reply = re.match(r'Reply: (\w+)\.', text)
        if reply:
            title, more = REPLY_WORDS.get(reply.group(1), ('{co} wrote back', ''))
            events.append(_event(day, 'reply', title.format(co=name, first=first), more))
        elif text.startswith('Answer written'):
            events.append(_event(day, 'site', 'The site answered for ' + first))
        elif text.startswith('Final notice written'):
            events.append(_event(day, 'site', 'The site wrote a final notice', 'It goes out on the next send.'))
        elif text.startswith('Reminder written'):
            events.append(_event(day, 'site', 'The site wrote a reminder'))
    if request.get('sent_at'):
        sent = date.fromtimestamp(request['sent_at'])
        if row['via_form']:
            events.append(_event(sent, 'sent', 'Form submitted for ' + first, 'Filled in on ' + name + "'s own form.", ('Read the form text', reverse('history', args=[person['slug']]))))
        else:
            events.append(_event(sent, 'sent', 'Letter sent in ' + first + "'s name", 'Asked ' + name + ' to delete ' + first + "'s details and stop selling them.",
                                 ('Read the letter', reverse('history', args=[person['slug']]))))
    events.sort(key=lambda event: event['sort'])
    return list(reversed(events))


def _listing_events(item, person, first):
    row, events = item['row'], []
    if row.found_on:
        events.append(_event(row.found_on, 'found', 'Found in a search', first + ' showed on ' + row.site_name + '.',
                             ('See the listing', row.listing_url) if row.listing_url and row.state != 'gone' else None))
    if row.sent_on:
        events.append(_event(row.sent_on, 'sent', 'Removal sent' + (' again' if row.sends > 1 else ''), 'Asked ' + row.site_name + ' to take ' + first + ' off.'))
    if row.gone_on:
        proof = item['snapshot']
        events.append(_event(row.gone_on, 'done', 'A fresh search no longer finds ' + first, 'The picture of the search is kept as proof.',
                             ('See the proof', reverse('search', args=[person['slug'], proof[0]])) if proof else None))
    return list(reversed(events))


def company_page(person, kind, key):
    """Everything the company page shows, or None when this person has no such request or listing."""
    first = hh.first_name(person['name'])
    if kind == 'letter':
        row = next((row for row in history.rows(person) if row['ref'] == key), None)
        if row is None:
            return None
        item, events = _letter_item(row, person), _letter_events(row, person, first)
        sent = date.fromtimestamp(row['request']['sent_at']) if row['request'].get('sent_at') else None
        done = row['chip']['key'] == chips.DELETED
        newest = next((event['day'] for event in events if event['tone'] in ('reply', 'site')), '')
        marks = [chips.short_day(sent) if sent else '', newest if row['chip']['key'] == chips.PROGRESS else '', events[0]['day'] if done and events else '']
    else:
        found = next((item for item in removals.rows(person) if item['row'].site_key == key), None)
        if found is None:
            return None
        item, events = _listing_item(found, person), _listing_events(found, person, first)
        row = found['row']
        done = row.state == 'gone'
        marks = [chips.short_day(row.sent_on) if row.sent_on else '', '', chips.short_day(row.gone_on) if row.gone_on else '']
    if item['due'] and not done:
        events.insert(0, {'day': chips.short_day(item['due']), 'tone': 'later', 'title': 'The deadline' if kind == 'letter' else 'Next search', 'text': (
            'The date ' + item['name'] + ' must answer by.' if kind == 'letter' else 'The site searches again on this day.'), 'link': None})
    steps = [('Requested', marks[0]), ('In progress', marks[1]), ('Deleted', marks[2] or ('expected by ' + chips.short_day(item['due']) if item['due'] else ''))]
    return {'item': item, 'events': events, 'steps': steps, 'first': first,
            'answer_by': ('Answer due by ' + item['due'].strftime('%A, %B ') + str(item['due'].day)) if item['due'] and kind == 'letter' else ''}
