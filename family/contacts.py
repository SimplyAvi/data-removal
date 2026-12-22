"""Unwanted calls, texts and letters: what looks like a scam, what a stop request says, and the counts per month.

Nothing here touches the household record, the letters tool or the network. The site calls it with plain values.
"""

import re
from datetime import date, timedelta

KINDS = {'call': 'Call', 'text': 'Text', 'letter': 'Letter'}
KIND_PLURAL = {'call': 'Calls', 'text': 'Texts', 'letter': 'Letters'}

# The four things the page asks about. Each is a reason to write nothing: the FTC says a real agency or company never
# asks for gift cards, a code or a wire, and threats and a claimed government office are the usual scam openers.
SCAM_FLAGS = {
    'money': 'Asked for money, gift cards, cryptocurrency or a wire',
    'code': 'Asked for a code, password, PIN or account number',
    'threat': 'Threatened arrest, a lawsuit, a fine or closing an account',
    'agency': 'Said they were from the government, such as the IRS, Social Security, Medicare, the police or the FBI',
}

# Words in the company name or the note that give the same reasons away, for when the boxes were not ticked.
_WORDS = {
    'money': r'gift ?cards?|bitcoin|crypto(?:currency)?|wire transfer|western union|money ?gram|zelle|cash ?app|prepaid card|send money|pay (?:a |the )?(?:fine|fee)',
    'code': r'verification code|one[- ]time (?:code|passcode)|security code|\bpin\b|password|social security number|\bssn\b|account number|routing number',
    'threat': r'arrest|warrant|lawsuit|sue you|legal action|deport|jail|suspend(?:ed)? your|account (?:will be )?(?:closed|frozen|locked)|final notice|last warning',
    'agency': r'\birs\b|internal revenue|social security|\bssa\b|medicare|medicaid|\bfbi\b|\bdea\b|homeland security|treasury|sheriff|police|u\.?s\.? marshal|\bftc\b|\bfcc\b|\bcbp\b|customs|government|department of',
}
_COMPILED = {flag: re.compile(pattern, re.I) for flag, pattern in _WORDS.items()}

REPORT_SITES = (
    ('ReportFraud.ftc.gov', 'https://reportfraud.ftc.gov', 'Report a scam call, text or letter to the Federal Trade Commission, with the date, the number and what was said.'),
    ('donotcall.gov', 'https://www.donotcall.gov/report.html', 'Report an unwanted or robocall with its date and number. The FTC uses these reports against callers.'),
)

STAMP = '82 cents'
FOLLOW_UP_DAYS = 30
CALLER_DAYS = 10  # business days a caller has to honour a company-specific do-not-call request, under FCC rules


def scam_reasons(flags, company='', note=''):
    """The reasons this contact looks like a scam: ticked boxes, then words in the company name or the note."""
    found = [flag for flag in SCAM_FLAGS if flag in set(flags or ())]
    text = company + ' ' + note
    found += [flag for flag, pattern in _COMPILED.items() if flag not in found and pattern.search(text)]
    return found


def block_steps(number=''):
    """How to block one number. The person's own phone does it, so these are phone steps, not site steps."""
    which = ('the number ' + number) if number else 'the number'
    return [
        'On an iPhone, open Phone, Recents, tap the (i) beside ' + which + ', then Block this Caller. For a text, open the message, tap the name or number at the top, then Block this Caller.',
        'On an Android phone, open Phone, Recents, touch and hold ' + which + ', then choose Block or Report spam. For a text, open the message, then its menu, then Block and report spam.',
        'Do not call back or reply STOP. A reply tells a scammer that the number works. Delete the text after reporting it.',
        'If the carrier offers a free spam blocker, turn it on from the Stop page.',
    ]


def subject(company):
    return 'Stop calling, texting and mailing me: ' + clean_line(company)


def clean_line(text, limit=120):
    """One line, no control characters: a company name goes in a mail subject and must not be able to add headers."""
    return re.sub(r'[\x00-\x1f\x7f]+', ' ', str(text)).strip()[:limit]


def intro(person, sender_sentence=''):
    place = ', '.join(part for part in (person.get('city', ''), person.get('state', '')) if part)
    if person.get('zip'):
        place += ' ' + person['zip']
    lines = ['Name: ' + person['name']]
    if place:
        lines.append('City, state and ZIP: ' + place)
    if person.get('phone'):
        lines.append('Phone number on file with you, if any: ' + person['phone'])
    emails = [address for address in person.get('emails') or [] if address]
    if emails:
        lines.append('Email addresses you may have: ' + ', '.join(emails))
    if person.get('aliases'):
        lines.append('Other names I use: ' + ', '.join(person['aliases']))
    return lines


def request_body(person, company, kind, when, number='', permission_sentence='', letter=False):
    """The stop request, in the person's own words. It names what reached them and asks for four things."""
    reached = {'call': 'a call', 'text': 'a text message', 'letter': 'a letter'}[kind]
    if number and kind != 'letter':
        reached += ' from ' + clean_line(number, 40)
    paragraphs = [
        'To ' + clean_line(company) + ':',
        'On ' + when + ' I received ' + reached + ' that I believe came from you or on your behalf. Please stop contacting me.',
        '1. Stop calling me. Add my number to your company-specific do-not-call list and stop all marketing calls, including automated and prerecorded calls, '
        'and revoke any consent you believe I gave. Under the FCC\'s rules a company must honour a request to stop calls within ' + str(CALLER_DAYS) + ' business days.',
        '2. Stop texting me. Treat this as my request to stop all marketing text messages to every number of mine you hold.',
        '3. Stop mailing me. Remove my name and address from your mailing lists.',
        '4. Stop selling, renting or sharing my name, phone number, email and address with anyone else, and delete them from your marketing lists where the law lets me ask.',
        'Please confirm in writing that you did these four things, and reply to the address this came from.',
        'The details below let you find me. Please use them only for this request.',
        '\n'.join(intro(person)),
    ]
    if permission_sentence:
        paragraphs.append(permission_sentence)
    return '\n\n'.join(paragraphs) + '\n\nThank you,\n' + person['name'] + '\n'


def follow_up_on(sent_on):
    return sent_on + timedelta(days=FOLLOW_UP_DAYS)


def months(rows):
    """Counts per month and kind, newest month first. `rows` are (date, kind). A month with nothing in it between two
    that have something still appears, so a quiet month reads as zero and not as a missing one."""
    counts = {}
    for day, kind in rows:
        counts.setdefault((day.year, day.month), {key: 0 for key in KINDS})[kind] += 1
    if not counts:
        return []
    first, last = min(counts), max(counts)
    out, year, month = [], first[0], first[1]
    while (year, month) <= last:
        row = counts.get((year, month)) or {key: 0 for key in KINDS}
        out.append({'month': date(year, month, 1), 'label': date(year, month, 1).strftime('%B %Y'), 'counts': dict(row), 'total': sum(row.values())})
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    out.reverse()
    for number, row in enumerate(out):
        older = out[number + 1] if number + 1 < len(out) else None
        row['cells'] = [{'count': row['counts'][kind], 'change': _change(row['counts'][kind] - older['counts'][kind]) if older else ''} for kind in KINDS]
    return out


def _change(difference):
    return '' if difference == 0 else ('up ' if difference > 0 else 'down ') + str(abs(difference))


def broker_key(name, brokers):
    """The broker-list entry for a company name, or None. A match is the same name once legal endings and punctuation are
    dropped; one word of a longer name is not a match, so 'Data' never picks a broker."""
    wanted = _norm(name)
    if not wanted:
        return None
    for key, broker in brokers.items():
        if broker.get('same_as') or broker.get('left_out'):
            continue
        if _norm(broker.get('name', '')) == wanted:
            return key
    return None


_ENDINGS = {'inc', 'llc', 'ltd', 'limited', 'co', 'corp', 'corporation', 'lp', 'llp', 'plc', 'gmbh', 'the', 'company'}


def _norm(name):
    words = re.findall(r'[a-z0-9]+', str(name).lower().replace('&', ' and '))
    while words and words[-1] in _ENDINGS:
        words.pop()
    return ' '.join(word for word in words if word not in ('the',))
