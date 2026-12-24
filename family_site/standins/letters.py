"""A stand-in for the letters tool that sends nothing: it records what family.py would have asked it.

family.upstream runs this in place of the real tool when FAMILY_UPSTREAM_SCRIPT names it. Standard input
carries the answers, and the password is only counted, never written down.

Like the real tool, it reads the person's state.json when it starts and writes it back when it ends, creating their
folder if it is gone. STAND_IN_HOLD names a folder: while a file named after the person's folder is in it, their
weekly `auto` waits after reading its state, with a `<folder name>.waiting` file beside it, so a test can do
something mid-turn.
"""

import json
import os
import sys
import time
from pathlib import Path

BROKERS = {'acme-people': 'Acme People Finder', 'example-data': 'Example Data Co'}


def main(argv):
    home = Path(os.environ['FDB_HOME'])
    home.mkdir(parents=True, exist_ok=True)
    lines = sys.stdin.read().split('\n')
    state_file = home / 'state.json'
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    if argv[:1] == ['setup'] and '--mail' in argv:
        (home / 'mail-seen.json').write_text(json.dumps({'password_length': len(lines[7]) if len(lines) > 7 else 0, 'transport': argv[argv.index('--mail') + 1],
                                                          'sender_name': os.environ.get('FAMILY_SENDER_NAME', ''), 'sender_address': os.environ.get('FAMILY_SENDER_ADDRESS', '')}))
        server = os.environ.get('SIM_SMTP_HOSTPORT')
        # The simulation points the site's own mail at its stand-in server, as setup --mail would have saved it. The
        # real tool keeps these settings in mail.json alone: its state.json "mail" is the list of letters waiting to go.
        if server:
            address = state['profile']['email']
            settings = {'email': address, 'transport': 'smtp', 'remember': False,
                        'SMTP': {'server': server, 'security': 'ssl', 'user': address},
                        'IMAP': {'server': 'localhost:1', 'security': 'ssl', 'user': address}}
            (home / 'mail.json').write_text(json.dumps(settings))
    elif argv[:1] == ['setup']:
        state['profile'] = {'name': lines[0], 'email': lines[1]}
        state_file.write_text(json.dumps(state))
    elif argv[:1] == ['auto']:
        hold = os.environ.get('STAND_IN_HOLD')
        if hold and (Path(hold) / home.name).exists():
            (Path(hold) / (home.name + '.waiting')).write_text('')
            while (Path(hold) / home.name).exists():
                time.sleep(0.1)
        state['weekly_runs'] = state.get('weekly_runs', 0) + 1
        home.mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps(state))
        print('Read the replies. No new letters.')
    elif argv[:1] == ['optout-all']:
        now = int(time.time())
        state['brokers'] = {key: {'name': name, 'email': key + '@example.com'} for key, name in BROKERS.items()}
        state['requests'] = {key: {'ref': key, 'broker': key, 'state': 'sent', 'sent_at': now, 'due_at': now + 45 * 86400,
                                   'subject': 'Deletion request', 'body': 'Please delete the personal information of ' + state['profile']['name'] + '.'}
                             for key in BROKERS}
        state_file.write_text(json.dumps(state))
        print('Sent ' + str(len(BROKERS)) + ' letters.')
    else:
        print('unknown command', argv, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
