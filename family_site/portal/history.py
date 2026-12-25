"""What was sent to each broker and when, read from the letters tool's own state file."""

import json
from datetime import date

from family import report

from . import chips, companies, hh
from .plain import day_words

WORDS = {
    'id_wall': 'their only form demands ID', 'form': 'they want their form filled in', 'draft': 'written, not sent yet',
    'sent': 'sent, waiting for an answer', 'acknowledged': 'they said it was received', 'answered': 'answered their excuse',
    'answer_waiting': 'answer written, not sent', 'refused': 'refused twice', 'bounced': 'their address is dead',
    'done': 'they say it is deleted', 'no_record': 'they say they hold nothing', 'suppressed': 'opted out, deletion not confirmed',
    'form_blocked': 'on hold, no email follow-up', 'form_followup': 'form follow-up written, not sent',
}


def _when(stamp):
    return day_words(date.fromtimestamp(stamp)) if stamp else ''


def rows(person):
    """One row per broker request, newest send first. The letter itself is kept as the record of what was sent."""
    state = report.load_state(person)
    brokers = state.get('brokers') or {}
    found = []
    first = hh.first_name(person['name'])
    for ref, request in (state.get('requests') or {}).items():
        if not isinstance(request, dict):
            continue
        key = request.get('broker', '')
        broker = brokers.get(key) or {}
        chip = chips.chip(chips.letter_chip(request.get('state', ''), request.get('via', '')))
        found.append({
            'ref': ref, 'request': request, 'broker': broker.get('name') or key, 'status': WORDS.get(request.get('state'), request.get('state', '')),
            'sent': _when(request.get('sent_at')), 'sent_at': request.get('sent_at') or 0,
            'to': broker.get('email', ''), 'subject': request.get('subject', ''), 'letter': request.get('body', ''),
            'via_form': request.get('via') == 'form', 'chip': chip,
            'when': chips.letter_due(request, chip['key']), 'sentence': chips.letter_sentence(request, first), 'company': companies.for_broker(state, key),
        })
    found.sort(key=lambda row: (-row['sent_at'], row['broker'].casefold()))
    return found


def summary(rows):
    """How many rows sit on each chip, in the chips' order, and the one line that says how many are deleted."""
    counts = [{'chip': chips.chip(key), 'count': sum(1 for row in rows if row['chip']['key'] == key)} for key, _, _ in chips.CHIPS]
    deleted = next(item['count'] for item in counts if item['chip']['key'] == chips.DELETED)
    return {'counts': counts, 'total': len(rows), 'deleted': deleted,
            'percent': round(100 * deleted / len(rows)) if rows else 0}
