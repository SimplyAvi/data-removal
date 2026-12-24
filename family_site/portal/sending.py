"""What the sending page shows: a count that moves while letters go out, named steps, one chip per company.

The count is read from the person's own letters-tool state file, the way history.py reads it, not from the printout:
the tool saves that file after each letter it sends, so the number changes while the one long step runs.
"""

import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone as utc_zone

from django.utils import timezone

from family import report

from . import chips, companies
from .plain import day_words

LETTER_KINDS = ('first_letters', 'new_letters')
# These jobs print nothing: they write their own plain lines with jobs.note(), so the page shows those lines as they are.
QUIET_KINDS = ('broker_search', 'removal_pass')

# The letters tool's step labels (portal/jobs.py) in plain words: what it is doing, and what it did.
PLAIN_STEPS = {
    'Saving the details in the letters tool': ('Saving the details', 'Saved the details', 'Where the letters tool keeps them for this person.'),
    'Saving the mailbox password in the Keychain': ('Locking the mailbox password away', 'Locked the mailbox password away',
                                                    "It is kept in this Mac's Keychain, never on the site."),
    'Writing and sending the first letters': ('Writing and sending the letters', 'Wrote and sent the letters', ''),
    'Saving the answer in the letters tool': ('Saving your answer', 'Saved your answer', ''),
    'Sending the letters that waited': ('Sending the letters that waited', 'Sent the letters that waited', ''),
    'Saving the changed details in the letters tool': ('Saving the changed details', 'Saved the changed details', ''),
}
DAYS_FALLBACK = 45
# outbound.explain's sentence for a refused password; the tool prints it at the end of the failed step's output, long after the
# company list that fills the first 400 characters job.reason keeps.
REFUSED_PASSWORD = re.compile(r'email provider refused that password', re.I)
STEP_LINE = re.compile(r'^Step \d+ of \d+:.*$', re.M)


def steps(job):
    """Each step with its plain name, what it did or is doing, and whether it is done, current, waiting or stopped."""
    try:
        labels = json.loads(job.step_labels or '[]')
    except ValueError:
        labels = []
    shown = []
    for number, label in enumerate(labels, 1):
        doing, done, detail = PLAIN_STEPS.get(label, (label, label, ''))
        if number < job.step or job.state == 'done':
            status = 'done'
        elif number == job.step:
            status = 'stopped' if job.state == 'failed' else 'current'
        else:
            status = 'waiting'
        shown.append({'number': number, 'status': status, 'name': done if status == 'done' else doing, 'detail': detail})
    return shown


def _started(job):
    return int(job.created.timestamp())


def _clock(stamp):
    return timezone.localtime(datetime.fromtimestamp(stamp, utc_zone.utc)).strftime('%-I:%M %p') if stamp else ''


def letters(person, job, first):
    """The letters this send covers: those sent since it started, and those still waiting to go out.

    A request written as a form sheet is not a letter, so it is not counted. Returns the count and one row per company."""
    state = report.load_state(person)
    started = _started(job)
    ended = int(job.finished.timestamp()) if job.finished else None
    rows = []
    for request in (state.get('requests') or {}).values():
        if not isinstance(request, dict):
            continue
        sent_at = request.get('sent_at') or 0
        sent_now = sent_at >= started and (ended is None or sent_at <= ended)
        waiting = request.get('state') == 'draft' and request.get('via') != 'form'
        if not (sent_now or waiting):
            continue
        key = request.get('broker', '')
        chip = chips.chip(chips.letter_chip(request.get('state', ''), request.get('via', '')))
        if waiting:
            sentence = 'Waiting its turn.' if job.state == 'running' else 'Not sent. It goes out when the send is tried again.'
        else:
            sentence = chips.letter_sentence(request, first)
        rows.append({'company': companies.for_broker(state, key), 'chip': chip, 'sentence': sentence, 'sent': sent_now,
                     'law': request.get('law', ''), 'when': chips.letter_due(request, chip['key']),
                     'sent_time': _clock(request.get('sent_at')) if sent_now else ''})
    rows.sort(key=lambda row: (not row['sent'], row['company']['name'].casefold()))
    first_waiting = next((row for row in rows if not row['sent']), None)
    for row in rows:
        if row['sent']:
            row['tile'], row['note'] = 'sent', ('Sent ' + row['sent_time'] if row['chip']['key'] == chips.REQUESTED and row['sent_time'] else row['chip']['words'])
        elif job.state != 'running':
            row['tile'], row['note'] = 'stop', 'Not sent'
        elif row is first_waiting:
            row['tile'], row['note'] = 'now', 'Sending now'
        else:
            row['tile'], row['note'] = 'wait', 'Waiting'
    sent = sum(1 for row in rows if row['sent'])
    return {'sent': sent, 'total': len(rows), 'waiting': len(rows) - sent, 'percent': round(100 * sent / len(rows)) if rows else 0, 'rows': rows}


def deadline(job, rows):
    """Days the companies have to answer and about when that ends: the commonest period in the law tables for these letters."""
    from fuck_data_brokers import laws
    periods = Counter(laws.DEADLINE_DAYS.get(row['law'], DAYS_FALLBACK) for row in rows if row['sent'])
    days = periods.most_common(1)[0][0] if periods else DAYS_FALLBACK
    start = timezone.localtime(job.finished or timezone.now()).date()
    return {'days': days, 'by': day_words(start + timedelta(days=days)), 'all_same': len(periods) <= 1}


def stop_words(job):
    """A plain sentence for why a run stopped, and whether saving the mailbox password again is the fix.

    Anything the tool said that is not clearly about the mailbox stays in Technical details; this never repeats it."""
    reason = job.reason or ''
    if job.kind in QUIET_KINDS:
        return reason or 'It stopped before it finished.', False
    failed_step = STEP_LINE.split(job.log or '')[-1]
    if REFUSED_PASSWORD.search(failed_step) or REFUSED_PASSWORD.search(reason):
        return 'The mailbox turned the password down.', True
    return 'The letters tool stopped before it finished.', False


def lines(job):
    """What a quiet job has said so far, one plain line each. A letters-tool job's printout is technical and stays in Technical details."""
    if job.kind not in QUIET_KINDS:
        return []
    return [line for line in job.log.splitlines() if line.strip() and not line.startswith(('Step ', 'Stopped: '))]
