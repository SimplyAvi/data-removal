"""What the home and person pages say about where each person stands, from data the site already reads.

Five stages, in order: Permission, Letters, Search, Removing, Watching. The first one not done is the person's
current stage, and the one next step on their page.
"""

from .templatetags.look import plain_date
from family import report, stop

from . import brokers, hh, removals, searches

STAGES = ['Permission', 'Letters', 'Search', 'Removing', 'Watching']
INITIALS_SKIP = {'jr', 'sr', 'ii', 'iii'}


def initials(name):
    words = [word for word in str(name).split() if word.strip('.').lower() not in INITIALS_SKIP]
    if not words:
        return '?'
    return (words[0][0] + (words[-1][0] if len(words) > 1 else '')).upper()


def facts(person):
    """The counts the stages are judged from. Reads the person's saved state, their searches and their removals."""
    state = report.load_state(person)
    counts = removals.counts(person['slug'])
    done_searches = [record for record in searches.all_for(person['slug']) if record.get('state') == 'done']
    steps_done, steps_total = stop.progress(person)
    return {
        'outcomes': report.outcomes(state), 'removals': counts, 'searched': len(done_searches),
        'steps': (steps_done, steps_total),
    }


def stage_track(person, known):
    """[(name, 'done'|'now'|'todo')]. Permission needs the signed form unless the person asks for themselves."""
    signed = bool(hh.runs_alone(person) or person.get('signed_on'))
    done = [
        signed, known['outcomes']['sent'] > 0, known['searched'] > 0, known['removals']['sent'] > 0,
        known['removals']['gone'] > 0,
    ]
    track, current = [], False
    for name, finished in zip(STAGES, done):
        if finished:
            track.append((name, 'done'))
        elif not current:
            track.append((name, 'now'))
            current = True
        else:
            track.append((name, 'todo'))
    return track


def bar(outcomes):
    """The answers to a person's letters as one bar: [(label, count, percent, class)], and the total."""
    parts = [('said deleted', outcomes['said_deleted'], 'seg-ok'), ('had no record', outcomes['no_record'], 'seg-muted'),
             ('refused', outcomes['refused'], 'seg-bad'), ('asked for ID', outcomes['id_demanded'], 'seg-warn'),
             ('waiting for an answer', outcomes['waiting'], 'seg-wait')]
    total = sum(count for _label, count, _cls in parts)
    return [{'label': label, 'count': count, 'percent': round(count * 100 / total, 1) if total else 0, 'cls': cls}
            for label, count, cls in parts if count], total


def household_groups(people):
    """The people grouped by whose household they belong to: the operator or a member, then the relatives they added."""
    heads = [person for person in people if hh.runs_alone(person)]
    head_slugs = {person['slug'] for person in heads}
    captain = next((person for person in heads if person.get('role') == 'captain'), None)
    groups = {person['slug']: [person] for person in heads}
    loose = []
    for person in people:
        if person['slug'] in head_slugs:
            continue
        owner = person.get('added_by')
        if owner in groups:
            groups[owner].append(person)
        elif captain and captain['slug'] in groups:
            groups[captain['slug']].append(person)
        else:
            loose.append(person)
    result = [(group[0], group) for group in groups.values()]
    if loose:
        result.append((None, loose))
    return result


STEP_NAMES = ['Permission', 'Letters to brokers', 'Find their listings', 'Removing the listings', 'Stop calls, texts and mail']


def next_step(person, known, *, manage, first, again, forms_waiting, new_letters_waiting, due):
    """The one next step on a person's page, and each of the five steps as done, now or todo.

    Returns (next, states). next is {'step': 1-5 or 0 when nothing waits, 'title', 'text', 'to'}; 'to' is the in-page link to its step.
    """
    signed = bool(hh.runs_alone(person) or person.get('signed_on'))
    withdrew = bool(person.get('withdrawn'))
    sent = known['outcomes']['sent'] > 0
    searched = known['searched'] > 0
    counts = known['removals']
    steps_done, steps_total = known['steps']
    finished = [
        signed and not again and not withdrew, sent and not new_letters_waiting and not forms_waiting, searched,
        searched and counts['found'] == counts['gone'], steps_done >= steps_total,
    ]
    if withdrew:
        step, title, text = 1, first + ' withdrew their permission', (
            'Nothing is sent or searched for ' + first + ' since ' + plain_date(person['withdrawn']) + '. They can start again with Sign again on their own page.')
    elif not signed:
        step, title, text = 1, 'Get ' + first + "'s approval", (
            'Nothing runs for ' + first + ' until they approve. ' + ('Mail them the approval link, or upload a signed paper form.' if manage else 'They have to approve first.'))
    elif again:
        step, title, text = 1, 'Mail ' + first + ' a new approval link', (
            'The permission they signed covers data brokers only. The steps that stop marketing calls, texts and mail wait for the wider one.')
    elif new_letters_waiting:
        step, title, text = 2, 'Answer about the new letters', (
            str(new_letters_waiting) + ' new letters wait for your answer. Some of these companies may not hold ' + first + "'s details yet.")
    elif forms_waiting:
        step, title, text = 2, 'Fill in ' + str(forms_waiting) + ' form' + ('s' if forms_waiting != 1 else ''), (
            'Some companies take requests only through their own form. Fill each one in, then record it so the time they have to answer starts.')
    elif not sent:
        step, title, text = 2, 'Send the first letters', 'A deletion letter goes to every registered broker, from the saved mailbox.'
    elif not searched:
        step, title, text = 3, 'Search the people-search sites', (
            'A Chrome window on this Mac looks ' + first + ' up on ' + str(len(brokers.BROKERS)) + ' sites and saves a picture and a copy of every page.')
    elif due:
        step, title, text = 4, 'Search again the ' + str(due) + ' listing' + ('s' if due != 1 else '') + ' due now', (
            'Thirty days have passed since the removal went out. A listing no longer shown is gone, with a saved page as proof.')
    elif steps_done < steps_total:
        step, title, text = 5, 'Do the next steps to stop calls, texts and mail', (
            str(steps_done) + ' of ' + str(steps_total) + ' steps are done. Each one says what it stops, what it costs and who does it.')
    else:
        step, title, text = 0, 'Nothing waits on you', 'The site keeps watching. The weekly run writes new letters and searches again when a removal is due.'
    states = []
    for number, finished_step in enumerate(finished, 1):
        states.append('now' if number == step else 'done' if finished_step else 'todo')
    return {'step': step, 'title': title, 'text': text, 'to': '#step-%d' % step if step else ''}, states
