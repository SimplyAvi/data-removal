"""One set of five status chips for the whole site, and the plain sentence each row gets.

Every state the letters tool records for a request, and every state the listing check records for a listing, lands on
one chip, so a person reads the same words on the sending page, What was sent and step 4.
"""

from datetime import date

from .plain import day_words

NOT_SENT, REQUESTED, PROGRESS, DELETED, NEEDS = 'not_sent', 'requested', 'progress', 'deleted', 'needs'
# In the order the filter chips and the summary list them. `tone` picks the colour class in base.html.
CHIPS = [
    (NOT_SENT, 'Not sent yet', 'idle'), (REQUESTED, 'Requested', 'req'), (PROGRESS, 'In progress', 'prog'),
    (DELETED, 'Deleted', 'ok'), (NEEDS, 'Needs you', 'ask'),
]
WORDS = {key: words for key, words, _ in CHIPS}
TONES = {key: tone for key, _, tone in CHIPS}
# How far along the three-dot path (Requested, In progress, Deleted) a row's dots are lit. A row that needs a person lights
# only the first dot, in the colour of that chip, because nothing has been asked of the company yet.
STEPS = {NOT_SENT: 0, REQUESTED: 1, PROGRESS: 2, DELETED: 3, NEEDS: 1}

LETTER_STATES = {
    'draft': NOT_SENT, 'form_followup': NOT_SENT,
    'sent': REQUESTED,
    'acknowledged': PROGRESS, 'answered': PROGRESS, 'answer_waiting': PROGRESS, 'suppressed': PROGRESS,
    'done': DELETED, 'no_record': DELETED,
    'form': NEEDS, 'id_wall': NEEDS, 'bounced': NEEDS, 'refused': NEEDS, 'form_blocked': NEEDS,
}
LISTING_STATES = {'found': NOT_SENT, 'sent': REQUESTED, 'still_listed': PROGRESS, 'gone': DELETED, 'needs_person': NEEDS}


def letter_chip(state, via=''):
    """A state the letters tool adds later reads as In progress, never as an error: the request still exists.

    A draft written as a form sheet waits for a person to fill the form in, as the tool's own forms count says, so it is
    Needs you, not Not sent yet."""
    if state == 'draft' and via == 'form':
        state = 'form'
    return LETTER_STATES.get(state, PROGRESS)


def listing_chip(state):
    return LISTING_STATES.get(state, PROGRESS)


def chip(key):
    return {'key': key, 'words': WORDS[key], 'tone': TONES[key], 'steps': STEPS[key]}


def short_day(day):
    """Jan 21: the form the tracker's due column uses."""
    return day.strftime('%b ') + str(day.day)


def _day(stamp):
    return day_words(date.fromtimestamp(stamp)) if stamp else ''


def last_change(request):
    """The day of the newest line in the request's own log (the tool writes YYYY-MM-DD at the start of each), as a day in words."""
    for line in reversed(request.get('log') or []):
        try:
            return day_words(date.fromisoformat(str(line)[:10]))
        except ValueError:
            continue
    return ''


def letter_sentence(request, first):
    """One dated sentence about where this request stands, from the fields the tool keeps. `first` is the person's first name."""
    state = request.get('state', '')
    if state == 'draft' and request.get('via') == 'form':
        state = 'form'
    sent, due, changed = _day(request.get('sent_at')), _day(request.get('due_at')), last_change(request)
    until = ' They have until ' + due + ' to answer.' if due else ''
    if state == 'draft':
        return 'Written for ' + first + ', ready to send. Nothing has gone out yet.'
    if state == 'form_followup':
        return 'A follow-up form is written for ' + first + ' but not sent yet.'
    if state == 'sent':
        return ('Asked on ' + sent + '. No reply yet.' if sent else 'Asked. No reply yet.') + until
    if state == 'acknowledged':
        return ('They said on ' + changed + ' that the request arrived.' if changed else 'They said the request arrived.') + (
            ' Their answer is due by ' + due + '.' if due else '')
    if state == 'answered':
        return ('They wrote back on ' + changed + '.' if changed else 'They wrote back.') + ' The site answered for ' + first + '.'
    if state == 'answer_waiting':
        return ('They wrote back on ' + changed + '.' if changed else 'They wrote back.') + ' An answer is written and goes out on the next send.'
    if state == 'suppressed':
        return ('They said on ' + changed + ' that ' if changed else 'They said ') + first + ' is opted out. Deletion is not confirmed.'
    if state == 'done':
        return ('They wrote on ' + changed + ' that ' if changed else 'They wrote that ') + first + "'s details are deleted."
    if state == 'no_record':
        return ('They said on ' + changed + ' that ' if changed else 'They said ') + 'they hold nothing on ' + first + '.'
    if state == 'form':
        return 'Takes requests only through its own form. The forms page has ' + first + "'s details ready to copy."
    if state == 'id_wall':
        return 'Its only form asks for an ID document. The site never sends one, so this one is yours to decide.'
    if state == 'bounced':
        return 'The email address for requests no longer works. The letter did not arrive.'
    if state == 'refused':
        return 'They refused twice. The site has what it needs to complain to the regulator.'
    if state == 'form_blocked':
        return 'On hold: its form needs a person, and no email follow-up is possible.'
    return 'Recorded' + (' on ' + changed if changed else '') + '.'


def listing_sentence(row, first):
    """One dated sentence for a listing row (a portal.models.Removal); never an address."""
    state = row.state
    found = day_words(row.found_on)
    if state == 'found':
        return 'Found on ' + found + '. The removal is not sent yet.'
    sent = ' Removal sent ' + day_words(row.sent_on) + '.' if row.sent_on else ''
    again = ' The site looks again on ' + day_words(row.recheck_on) + '.' if row.recheck_on else ''
    if state == 'sent':
        return 'Found on ' + found + '.' + sent + again
    if state == 'still_listed':
        return 'Still showing after the removal, so it went again.' + sent + again
    if state == 'gone':
        return ('Gone on ' + day_words(row.gone_on) + '. A fresh search no longer showed ' + first + '.') if row.gone_on else 'Gone.'
    if row.sends > 1:
        return first + ' was still listed after ' + str(row.sends) + ' removals. Ask the site yourself on its own opt-out page.'
    return row.detail or 'The site cannot reach this one. Its own form takes the request.'


def letter_due(request, key):
    """The right-hand column of a letter row: a date and what it is the date of, or the words Your turn. `key` is the row's chip."""
    due = request.get('due_at')
    if key == NEEDS:
        return {'when': 'Your turn', 'label': 'details ready' if request.get('via') == 'form' or request.get('state') == 'form' else '', 'turn': True}
    if key in (REQUESTED, PROGRESS) and due:
        return {'when': short_day(date.fromtimestamp(due)), 'label': 'answer due'}
    if key == DELETED:
        for line in reversed(request.get('log') or []):
            try:
                return {'when': short_day(date.fromisoformat(str(line)[:10])), 'label': 'deleted'}
            except ValueError:
                continue
    return {'when': '', 'label': ''}


def listing_due(row, key):
    """The same column for a listing row: when its next check is, when it went, or Your turn."""
    if key == NEEDS:
        return {'when': 'Your turn', 'label': 'opt-out page', 'turn': True}
    if key == DELETED and row.gone_on:
        return {'when': short_day(row.gone_on), 'label': 'gone'}
    if key in (REQUESTED, PROGRESS) and row.recheck_on:
        return {'when': short_day(row.recheck_on), 'label': 'next check'}
    return {'when': '', 'label': ''}
