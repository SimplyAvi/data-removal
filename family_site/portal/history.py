"""What was sent to each broker and when, read from the letters tool's own state file."""

import json
from datetime import date

from family import report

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
    for request in (state.get('requests') or {}).values():
        if not isinstance(request, dict):
            continue
        key = request.get('broker', '')
        broker = brokers.get(key) or {}
        found.append({
            'broker': broker.get('name') or key, 'status': WORDS.get(request.get('state'), request.get('state', '')),
            'sent': _when(request.get('sent_at')), 'sent_at': request.get('sent_at') or 0,
            'to': broker.get('email', ''), 'subject': request.get('subject', ''), 'letter': request.get('body', ''),
            'via_form': request.get('via') == 'form',
        })
    found.sort(key=lambda row: (-row['sent_at'], row['broker'].casefold()))
    return found
