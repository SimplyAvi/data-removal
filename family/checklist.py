"""Seventeen free anti-scam steps, plus the one paid option with its price.

The three steps the tools do themselves are marked tool=True. Caller-ID
unlisting waits for the people-search pass. Carrier opt-out is the letters
tool's telecom command, run by family.py in the person's own folder. The
password leak check is the tool's password command, which reads no one's
folder and writes no letter, so it is the same command for everyone.
"""

from .errors import HouseholdError


STEPS = (
    {'id': 'do-not-call', 'group': 'Phone', 'title': 'National Do Not Call Registry',
     'url': 'https://www.donotcall.gov/', 'tool': False,
     'detail': 'Register the number you want listed. It is free and does not expire. It does not stop scammers.'},
    {'id': 'carrier-spam', 'group': 'Phone', 'title': 'Carrier spam filter',
     'url': 'https://www.fcc.gov/consumers/guides/stop-unwanted-robocalls-and-texts', 'tool': False,
     'detail': 'Turn on the free spam and scam filter in your phone carrier’s app or account.'},
    {'id': 'screen-unknown', 'group': 'Phone', 'title': 'Screen unknown callers, set to Ask Reason',
     'url': 'https://support.apple.com/guide/iphone/screen-unknown-callers-iphe4b3f7838/ios', 'tool': False,
     'detail': 'On an iPhone with iOS 26: Settings, Apps, Phone, Screen Unknown Callers, then Ask Reason. An unknown caller has to say why they call before the phone rings.'},
    {'id': 'caller-id', 'group': 'Phone', 'title': 'Caller-ID unlisting',
     'url': 'https://www.fcc.gov/consumers/guides/stop-unwanted-robocalls-and-texts', 'tool': True,
     'detail': 'The people-search pass unlists caller-ID apps once that part is installed. This letters tool does not.'},
    {'id': 'scam-texts', 'group': 'Phone', 'title': 'Forward scam texts to 7726',
     'url': 'https://www.fcc.gov/consumers/guides/stop-unwanted-robocalls-and-texts', 'tool': False,
     'detail': 'Forward the scam text to 7726 (SPAM). That reports it to your carrier. Do not reply to the text.'},
    {'id': 'carrier-data', 'group': 'Phone', 'title': 'Carrier data opt-out',
     'url': 'https://www.fcc.gov/consumers/guides/protecting-your-privacy', 'tool': True,
     'detail': 'Stop the carrier selling or sharing customer data. In the project folder, run: python3 family.py telecom {person}'},
    {'id': 'password-leak', 'group': 'Email', 'title': 'Password leak check',
     'url': 'https://haveibeenpwned.com/Passwords', 'tool': True,
     'detail': 'Check a password without sending it whole. It reads no one’s records. In the project folder, run: python3 fuck_data_brokers.py password'},
    {'id': 'breach-alerts', 'group': 'Email', 'title': 'Breach alerts',
     'url': 'https://haveibeenpwned.com/NotifyMe', 'tool': False,
     'detail': 'Get a free email when an address shows up in a new breach. Use the mailbox you send these requests from, not an address brokers already know, if you can.'},
    {'id': 'report-phishing', 'group': 'Email', 'title': 'Report phishing to the FTC',
     'url': 'https://reportfraud.ftc.gov/', 'tool': False,
     'detail': 'Report a phishing email or text at ReportFraud.ftc.gov. Also forward the email to your mail provider’s phishing address if it has one.'},
    {'id': 'aliases', 'group': 'Email', 'title': 'Aliases for sign-ups',
     'url': 'https://support.apple.com/guide/icloud/use-hide-my-email-mm6f6c9f8c/icloud', 'tool': False,
     'detail': 'Use a free alias, such as iCloud Hide My Email, for new sign-ups so a leak does not expose the main inbox.'},
    {'id': 'freeze-credit', 'group': 'Identity', 'title': 'Freeze credit at three bureaus',
     'url': 'https://consumer.ftc.gov/articles/credit-freezes-and-fraud-alerts', 'tool': False,
     'detail': 'Freeze credit free at Equifax, Experian and TransUnion, each one separately.'},
    {'id': 'prescreen', 'group': 'Identity', 'title': 'Stop prescreened offers',
     'url': 'https://consumer.ftc.gov/articles/prescreened-credit-insurance-offers', 'tool': False,
     'detail': 'Opt out of prescreened credit and insurance offers for five years, free, at OptOutPrescreen.com, linked from the FTC page.'},
    {'id': 'irs-pin', 'group': 'Identity', 'title': 'IRS Identity Protection PIN',
     'url': 'https://www.irs.gov/identity-theft-fraud-scams/get-an-identity-protection-pin', 'tool': False,
     'detail': 'Get a free IRS IP PIN so a filed return needs the PIN. The IRS issues a new one each year.'},
    {'id': 'google-results', 'group': 'Identity', 'title': 'Google Results about you',
     'url': 'https://support.google.com/websearch/answer/12719076', 'tool': False,
     'detail': 'Ask Google to remove results that show your phone number, home address or email.'},
    {'id': 'identity-plan', 'group': 'Identity', 'title': 'IdentityTheft.gov recovery plan',
     'url': 'https://www.identitytheft.gov/', 'tool': False,
     'detail': 'If identity is stolen, report it and get a free recovery plan with the letters filled in.'},
    {'id': 'code-word', 'group': 'Family', 'title': 'Family code word for calls',
     'url': 'https://consumer.ftc.gov/consumer-alerts/2023/03/scammers-use-ai-enhance-their-family-emergency-schemes', 'tool': False,
     'detail': 'Agree a code word only the family knows. A caller who cannot say it is not the relative, even if the voice matches.'},
    {'id': 'hang-up', 'group': 'Family', 'title': 'Hang up and call back',
     'url': 'https://consumer.ftc.gov/articles/phone-scams', 'tool': False,
     'detail': 'Hang up and call the company or relative on a number you look up yourself. Do not use a number the caller gives you.'},
)

PAID = {
    'id': 'dmachoice',
    'title': 'DMAchoice junk-mail opt-out',
    'price': '$8 per person for 10 years',
    'url': 'https://www.dmachoice.org/static/consumer_choice_tools.php',
    'detail': 'Optional. It covers member marketers only. It is not one of the 17 free steps.',
}

BY_ID = {step['id']: step for step in STEPS}


def step(step_id):
    found = BY_ID.get(step_id)
    if not found:
        # The newer steps live in stop.py and share this record. Imported here because stop.py imports this module.
        from . import stop
        found = stop.by_id(step_id)
    if not found:
        from . import stop
        raise HouseholdError('Unknown step ' + step_id + '. Steps: ' + ', '.join(list(BY_ID) + [item['id'] for item in stop.NEW_STEPS]) + '.')
    return found


def mark(person, step_id, done, today):
    found = step(step_id)
    from . import stop
    stop.check_mark(person, stop.by_id(found["id"]), done)
    done_map = person.setdefault('checklist', {})
    if done:
        done_map[found['id']] = today
    else:
        done_map.pop(found['id'], None)
    return found


def progress(person):
    done_map = person.get('checklist') or {}
    return sum(1 for item in STEPS if item['id'] in done_map), len(STEPS)


def lines_for(person, extra=()):
    done_map = person.get('checklist') or {}
    done, total = progress(person)
    rows = [person['name'] + ': ' + str(done) + ' of ' + str(total) + ' free steps done.']
    group = ''
    for number, item in enumerate(STEPS, 1):
        if item['group'] != group:
            group = item['group']
            rows.append('')
            rows.append(group)
        mark_word = 'done ' + done_map[item['id']] if item['id'] in done_map else 'not done'
        tool = ' The tool does this.' if item['tool'] else ''
        rows.append(str(number) + '. ' + item['title'] + ' [' + mark_word + ']' + tool)
        rows.append('   ' + item['url'])
        # The slug, not the name: family.py finds a person by either, and a slug needs no shell quoting.
        rows.append('   ' + item['detail'].replace('{person}', person['slug']))
    rows.append('')
    rows.append('Paid, optional: ' + PAID['title'] + ', ' + PAID['price'])
    rows.append('   ' + PAID['url'])
    rows.append('   ' + PAID['detail'])
    from . import stop
    newer = [row for row in stop.steps_for(person) if row['id'] not in BY_ID]
    rows.append('')
    rows.append('More steps for calls, texts and mail are on the family site, on each person’s Stop calls, texts and mail page. '
                'Mark one here with: python3 family.py checklist ' + person['slug'] + ' --done STEP, using the id before its title.')
    for row in newer:
        mark_word = 'done ' + row['done'] if row['done'] else ('waiting for a signature' if row['waiting'] else 'not done')
        rows.append('   ' + row['id'] + ': ' + row['title'] + ' [' + mark_word + ']')
    if extra:
        rows.append('')
        rows.append('Also, from the letters tool for this state:')
        rows.extend(extra)
    return rows
