"""Write and send one broker's first letter for one person, now, with the letters tool's own code.

The letters tool has no command for one named broker, so this runs its functions in a process of its own, in the
person's folder (FDB_HOME), after the same letter hook launch.py adds. It never edits the tool.

    python3 family/stop_letter.py look KEY      prints what the tool would do for that broker: JSON, nothing changed
    python3 family/stop_letter.py form KEY      writes the form sheet for a broker that takes no email
    python3 family/stop_letter.py send KEY      the mailbox password comes on standard input; prints JSON

Only the one first letter is sent. Follow-ups already waiting in the folder are left for the weekly run.
"""

import json
import sys

from launch import lookup, sender  # also puts the tool's source on the path

from fuck_data_brokers import errors, records, regions, roster, storage, tracker


def _asked(state, key):
    """The earlier request for this broker, newest first, or None."""
    found = [request for request in state['requests'].values() if request.get('broker') == key
             or state['brokers'].get(request.get('broker'), {}).get('same_as') == key]
    return max(found, key=lambda request: request.get('sent_at') or 0, default=None)


def look(state, key):
    broker = state['brokers'].get(key)
    if not broker:
        return {'result': 'unknown'}
    base = {'broker': broker['name'], 'email': broker.get('email', '')}
    if not state.get('profile'):
        return dict(base, result='no_profile')
    earlier = _asked(state, key)
    if earlier and earlier.get('state') == 'draft' and earlier.get('via') != 'form' and not earlier.get('sent_at'):
        # Written but never sent (a held first batch, or a send that failed): it goes now, so it is not "already sent".
        return dict(base, result='not_started' if tracker.needs_letters_warning(state) else 'draft', ref=earlier['ref'])
    if earlier:
        sent_at, request_state = earlier.get('sent_at') or 0, earlier.get('state', '')
        # A form the person still has to fill in shows on the forms page; one they marked as demanding ID or not working does not.
        form = 'waiting' if records.form_waiting(earlier) else 'submitted' if earlier.get('via') == 'form' and sent_at and request_state not in ('id_wall', 'form_blocked') else ''
        return dict(base, result='already', ref=earlier['ref'], sent_at=sent_at, state=request_state, form=form,
                    state_words=tracker.STATE_WORDS.get(request_state, request_state))
    if tracker.needs_letters_warning(state):
        return dict(base, result='not_started')
    if key in state.get('skip', []):
        return dict(base, result='skipped')
    # A platform such as a retailer's app account is asked to close the account, which a nuisance call is no reason for.
    # Naming a broker in full is how the tool lets a letter go to a business-contact seller, and the person did name it.
    want = broker['name'].lower()
    if roster.is_app(key):
        return dict(base, result='not_eligible')
    if tracker.eligible_first(state, key, broker, want, False):
        return dict(base, result='ready')
    return dict(base, result='ready_form' if tracker.eligible_first(state, key, broker, want, True) else 'not_eligible')


def send(state, key, password):
    seen = look(state, key)
    if seen['result'] not in ('ready', 'draft'):
        return seen
    if seen['result'] == 'draft':
        ref = seen['ref']
    else:
        made = tracker.prepare(state, 1, match=state['brokers'][key]['name'].lower(), keys={key})
        if not made:
            return dict(seen, result='not_eligible')
        ref = made[0]['ref']
        storage.save(state)  # the draft is kept even if the mail server then refuses it
    try:
        tracker.send_all(state, 1, password, first_letters=True, first_refs={ref})
    except errors.Oops as problem:
        return dict(seen, result='not_sent', ref=ref, why=str(problem))
    except OSError as problem:
        return dict(seen, result='not_sent', ref=ref, why=str(problem)[:300])
    request = state['requests'][ref]
    if request.get('state') in ('bounced', 'form'):  # the server refused the broker's address, so nothing reached them
        return dict(seen, result=request['state'], ref=ref)
    if request.get('state') == 'draft' or not request.get('sent_at'):
        return dict(seen, result='not_sent', ref=ref, why='The mail server did not take it.')
    return dict(seen, result='sent', ref=ref, sent_at=request['sent_at'], state=request.get('state', ''))


def form_sheet(state, key):
    """The broker takes no email: write its form sheet, which the person's forms page lists."""
    seen = look(state, key)
    if seen['result'] != 'ready_form':
        return seen
    made = tracker.prepare(state, 1, match=state['brokers'][key]['name'].lower(), forms=True, keys={key})
    if not made:
        return dict(seen, result='not_eligible')
    storage.save(state)
    return dict(seen, result='form', ref=made[0]['ref'])


def main(argv):
    command, key = argv[0], argv[1]
    note = sender.from_env()
    if note:
        sender.install(note)
    lookup.install(lookup.from_env())
    password = sys.stdin.readline().rstrip('\n') if command == 'send' else ''
    try:
        with storage.one_at_a_time():
            state = storage.load()
            if regions.region(state.get('profile')):
                answer = {'result': 'not_eligible'}
            elif command == 'look':
                answer = look(state, key)
            elif command == 'form':
                answer = form_sheet(state, key)
            else:
                answer = send(state, key, password)
    except errors.Oops as problem:
        answer = {'result': 'busy', 'why': str(problem)}
    print(json.dumps(answer))
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
