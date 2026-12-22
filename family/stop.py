"""Steps that stop calls, texts and mail, beside the 17 in checklist.py.

Every step, old or new, is kept in person['checklist'] as {step id: date done}, the one record that
`family.py checklist` also reads and writes. The 17 ids in checklist.STEPS and their dates are never touched here.

`who` is the one who does the step: 'site' (the tools do it), 'member' (the member, on the web) or
'person' (the person, on their own phone). `agent` marks a step that asks a company or a list to act for the
person; for a relative it waits until they have signed the permission that names those companies.
"""

from . import checklist, form
from .errors import HouseholdError

WHO = {'site': 'The site', 'member': 'The member, on the web', 'person': 'The person, on their phone'}

# What the older 17 stop, who does them. Their wording lives in checklist.STEPS and stays there.
LEGACY = {
    'do-not-call': ('member', 'Telemarketing calls from companies that obey the list'),
    'carrier-spam': ('person', 'Spam and scam calls the carrier can spot'),
    'screen-unknown': ('person', 'Calls from numbers not in contacts'),
    'caller-id': ('site', 'Your number showing in caller-ID apps'),
    'scam-texts': ('person', 'Repeat scam texts, by reporting them'),
    'carrier-data': ('site', 'The carrier selling or sharing customer data'),
    'password-leak': ('site', 'Nothing by itself; it finds a reused password'),
    'breach-alerts': ('member', 'Nothing by itself; it warns of a leak'),
    'report-phishing': ('member', 'Phishing mail and texts, by reporting them'),
    'aliases': ('member', 'A leak exposing the main inbox'),
    'freeze-credit': ('member', 'New accounts opened in the person’s name'),
    'prescreen': ('member', 'Prescreened credit and insurance offers by mail'),
    'irs-pin': ('member', 'A thief filing a tax return'),
    'google-results': ('member', 'Your phone number and address in search results'),
    'identity-plan': ('member', 'Nothing by itself; it is the recovery plan'),
    'code-word': ('person', 'Family-emergency voice scams'),
    'hang-up': ('person', 'Callers who pretend to be a company or relative'),
}

CARRIERS = {
    'tmobile': 'T-Mobile', 'metro': 'Metro by T-Mobile', 'mint': 'Mint Mobile', 'xfinity': 'Xfinity Mobile',
    'spectrum': 'Spectrum Mobile', 'verizon': 'Verizon', 'att': 'AT&T', 'other': 'Another carrier',
}
OSES = {'iphone': 'iPhone', 'android': 'Android phone'}
MAIL_FOR = {'': 'Mail for a living person', 'deceased': 'Mail for someone who has died', 'caregiver': 'Mail for someone in my care'}

CHECKED = '2026-12-22'

# State lists run by the state itself. Each page was read or searched on CHECKED; `note` says what to watch.
STATE_LISTS = {
    'CO': ('Colorado No-Call List', 'https://www.coloradonocall.com/default.aspx', 'Free. Online, or by phone.'),
    'FL': ('Florida Do Not Call list', 'https://www.fdacs.gov/Consumer-Resources/Florida-Do-Not-Call', 'Free, and the number stays listed.'),
    'IN': ('Indiana Do Not Call list', 'https://www.in.gov/attorneygeneral/consumer-protection-division/id-theft-prevention/do-not-call', 'Free. The list is published each quarter.'),
    'LA': ('Louisiana Do Not Call list', 'https://lpsc.louisiana.gov/DNCForm', 'Free. Home numbers only, not business lines.'),
    'MA': ('Massachusetts Do Not Call registry', 'https://www.mass.gov/how-to/register-for-the-ma-do-not-call-list', 'Free, once. Up to 31 days to take effect.'),
    'MS': ('Mississippi No Call list', 'https://www.psc.ms.gov/', 'Free. A 2023 notice said Mississippi now uses the national list, so the page may send you to donotcall.gov.'),
    'MO': ('Missouri No-Call list', 'https://ago.mo.gov/get-help/no-call/', 'Free. Online, by mail or by phone.'),
    'OK': ('Oklahoma Telemarketer Restriction Act registry', 'https://oklahoma.gov/oag/resources/telemarketer-restriction-act.html', 'Free. Online or by phone.'),
    'PA': ('Pennsylvania Do Not Call list', 'https://www.attorneygeneral.gov/for-the-public/do-not-call-list/', 'Free. Up to seven numbers.'),
    'TN': ('Tennessee Do Not Call/Text program', 'https://www.tn.gov/tpuc/tennessee-do-not-call-program.html', 'Free. Covers texts too.'),
    'TX': ('Texas No Call list', 'https://www.texasnocall.com', 'Free for residents. Covers texts too.'),
    'WY': ('Wyoming Do-Not-Call list', 'https://ag.wyo.gov/law-office-division/consumer-protection-and-antitrust-unit/telephone-solicitation', 'Free. Online.'),
}

PRIVACY = {
    'tmobile': ('T-Mobile', 'https://www.t-mobile.com/privacy-center'),
    'metro': ('Metro by T-Mobile', 'https://www.t-mobile.com/privacy-center'),
    'mint': ('Mint Mobile', 'https://www.mintmobile.com/privacy-policy/'),
    'xfinity': ('Xfinity Mobile', 'https://www.xfinity.com/privacy/your-privacy-choices'),
    'spectrum': ('Spectrum Mobile', 'https://www.spectrum.com/policies/your-privacy-choices'),
}

BLOCKERS = {
    'tmobile': ('T-Mobile Scam Shield', 'https://www.t-mobile.com/benefits/scam-shield', 'Free'),
    'verizon': ('Verizon Call Filter', 'https://www.verizon.com/solutions-and-services/add-ons/protection-and-security/call-filter/', 'Free basic tier'),
    'att': ('AT&T ActiveArmor', 'https://www.att.com/security/active-armor/', 'Free basic tier'),
}

FREE = 'Free'
FALLBACK_URL = 'https://www.fcc.gov/consumers/guides/stop-unwanted-robocalls-and-texts'


def _s(step_id, group, title, stops, price, url, who, detail, agent=False, optional=False, when=None):
    return {'id': step_id, 'group': group, 'title': title, 'stops': stops, 'price': price, 'url': url, 'who': who,
            'detail': detail, 'agent': agent, 'optional': optional, 'when': when, 'tool': False}


NEW_STEPS = (
    _s('state-dnc', 'Calls', 'State do-not-call list', 'Telemarketing calls, and in some states texts, from companies that obey the state list',
       FREE, '', 'member', 'Add the person’s numbers to their own state’s list, as well as the national one.', agent=True, when=('state_list',)),
    _s('report-calls', 'Calls', 'Report unwanted calls at donotcall.gov', 'Nothing at once; it feeds the cases against callers',
       FREE, 'https://www.donotcall.gov/report.html', 'member', 'Report each unwanted call with the date, number and what was said. The FTC uses reports to pursue callers.'),
    _s('carrier-blocker', 'Calls', 'The carrier’s free call blocker', 'Spam and scam calls the carrier can recognise',
       FREE, '', 'person', 'Turn on the free blocker from the carrier, in its app.'),
    _s('iphone-screen', 'Calls', 'iPhone: Screen Unknown Callers, set to Ask Reason', 'Calls from numbers not in contacts, until the caller says why they call',
       FREE, 'https://support.apple.com/guide/iphone/screen-unknown-callers-iphe4b3f7838/ios', 'person',
       'Settings, then Apps, then Phone, then Screen Unknown Callers, then Ask Reason (iOS 26). Needs iOS 26.', when=('os', 'iphone')),
    _s('android-screen', 'Calls', 'Android: call screening', 'Unknown callers, answered by the Google Phone app’s assistant',
       FREE, 'https://support.google.com/phoneapp/answer/9118387', 'person',
       'In the Phone app, open Settings, then Caller ID and spam, and turn on spam filtering and Call Screen where the phone offers it.', when=('os', 'android')),
    _s('truecaller', 'Calls', 'Truecaller unlisting', 'The number showing in the Truecaller caller-ID app',
       FREE, 'https://www.truecaller.com/unlisting', 'person',
       'Truecaller checks the number by sending a text or a WhatsApp message to that phone, so it has to be done from the phone itself. It can take up to a day.',
       ),
    _s('privacy-tmobile', 'Calls', 'T-Mobile privacy switches', 'T-Mobile using or selling the account’s data for ads and marketing',
       FREE, PRIVACY['tmobile'][1], 'member', 'Open the privacy center, and turn off advertising and marketing use of the account’s data.', agent=True, when=('carrier', 'tmobile')),
    _s('privacy-metro', 'Calls', 'Metro by T-Mobile privacy switches', 'Metro using or selling the account’s data for ads and marketing',
       FREE, PRIVACY['metro'][1], 'member', 'Open the privacy center, and turn off advertising and marketing use of the account’s data.', agent=True, when=('carrier', 'metro')),
    _s('privacy-mint', 'Calls', 'Mint Mobile privacy switches', 'Mint using or selling the account’s data for ads and marketing',
       FREE, PRIVACY['mint'][1], 'member', 'Use the privacy choices in the account, and turn off sharing and marketing use.', agent=True, when=('carrier', 'mint')),
    _s('privacy-xfinity', 'Calls', 'Xfinity Mobile privacy switches', 'Xfinity using or selling the account’s data for ads and marketing',
       FREE, PRIVACY['xfinity'][1], 'member', 'Open your privacy choices, and turn off sharing and marketing use.', agent=True, when=('carrier', 'xfinity')),
    _s('privacy-spectrum', 'Calls', 'Spectrum Mobile privacy switches', 'Spectrum using or selling the account’s data for ads and marketing',
       FREE, PRIVACY['spectrum'][1], 'member', 'Open your privacy choices, and turn off sharing and marketing use.', agent=True, when=('carrier', 'spectrum')),
    _s('landline-star77', 'Calls', 'Landline: *77', 'Calls from numbers that hide their caller ID',
       FREE, 'https://www.fcc.gov/consumers/guides/stop-unwanted-robocalls-and-texts', 'person',
       'Where the phone company offers it, pick up the landline and dial *77 to turn on anonymous call rejection. Dial *87 to turn it off.', when=('landline',)),
    _s('landline-blocking', 'Calls', 'Landline: the line’s free call blocking', 'Calls from numbers the phone company flags or the person adds',
       FREE, 'https://www.fcc.gov/consumers/guides/stop-unwanted-robocalls-and-texts', 'person',
       'Ask the phone company which blocking it includes at no charge, and turn it on.', when=('landline',)),
    _s('blocker-box', 'Calls', 'Optional: a call-blocker box for the landline', 'Nearly every call from a number not on the person’s list',
       'About $80 to $100, once', 'https://www.fcc.gov/consumers/guides/stop-unwanted-robocalls-and-texts', 'person',
       'A small box between the phone and the wall. Optional; it is the only paid step here that works on a landline.', optional=True, when=('landline',)),
    _s('iphone-filter', 'Texts', 'iPhone: Screen Unknown Senders and Filter Spam', 'Texts from numbers not in contacts, and spam texts',
       FREE, 'https://support.apple.com/guide/iphone/screen-and-filter-texts-iph203ab0be4/ios', 'person',
       'Settings, then Apps, then Messages, then Unknown & Spam: turn on Filter Unknown Senders and the spam filter.', when=('os', 'iphone')),
    _s('android-spam', 'Texts', 'Android: spam protection in Messages', 'Spam texts, which go to a spam folder',
       FREE, 'https://support.google.com/messages/answer/9061432', 'person',
       'In Google Messages, open Settings, then Spam protection, and turn on Enable spam protection.', when=('os', 'android')),
    _s('reply-stop', 'Texts', 'Reply STOP only to senders you know', 'Texts from a store or service the person really uses',
       FREE, 'https://www.fcc.gov/consumers/guides/stop-unwanted-robocalls-and-texts', 'person',
       'Reply STOP only when the sender is a company the person deals with. To an unknown sender, a reply tells a scammer the number works. Report and delete those.'),
    _s('optoutprescreen-permanent', 'Mail', 'OptOutPrescreen permanent mail-in form', 'Prescreened credit and insurance offers, for good',
       FREE + ', plus a stamp', 'https://www.optoutprescreen.com/', 'member',
       'Start the opt-out on the site, which gives a form for the person to sign and mail. The five-year online opt-out is already on the older steps; this one does not expire.',
       agent=True),
    _s('catalog-choice', 'Mail', 'Catalog Choice', 'Catalogs and other mail from companies the person picks',
       FREE, 'https://www.catalogchoice.org/', 'member', 'Make a free account and ask each catalog to stop. Allow up to 90 days.', agent=True),
    _s('yellow-pages', 'Mail', 'YellowPagesOptOut', 'Printed phone books left at the door',
       FREE, 'https://yellowpagesoptout.com/', 'member', 'Choose the directories to stop, by the person’s address.', agent=True),
    _s('valpak', 'Mail', 'Valpak address removal', 'Valpak coupon envelopes',
       FREE, 'https://www.valpak.com/remove-address', 'member', 'Enter the address and say you are the one authorised for it. It can take several weeks.', agent=True),
    _s('dmachoice', 'Mail', 'DMAchoice, optional', 'Promotional mail from the marketers that belong to DMAchoice',
       '$8 online or $9 by mail, for 10 years', 'https://www.dmachoice.org/register.php', 'member',
       'Optional. It covers member marketers only, not prescreened offers, charities or "Current Resident" mail. Use a separate registration for each person.',
       agent=True, optional=True),
    _s('dmachoice-deceased', 'Mail', 'DMAchoice Deceased Do Not Contact list', 'Mail to someone who has died',
       '$6', 'https://www.ims-dm.com/cgi/ddnc.php', 'member', 'A relative or caregiver registers the name once. Allow about three months.',
       agent=True, optional=True, when=('mail_for', 'deceased')),
    _s('dmachoice-caregiver', 'Mail', 'DMAchoice Do Not Contact for Caretakers', 'Mail to someone who is in a caregiver’s care',
       '$7', 'https://www.ims-dm.com/cgi/dncc.php', 'member', 'A caregiver registers the person once. Allow about three months.',
       agent=True, optional=True, when=('mail_for', 'caregiver')),
    _s('california-drop', 'Mail', 'California DROP', 'Data brokers holding and selling a California resident’s details, which feeds calls and mail',
       FREE, 'https://consumer.drop.privacy.ca.gov', 'member',
       'For California residents only. The resident verifies through the California Identity Gateway; a parent may submit for a child. It can be updated every 45 days.',
       agent=True, when=('state', 'CA')),
)

NEW_BY_ID = {item['id']: item for item in NEW_STEPS}


def _legacy_step(item):
    who, stops = LEGACY[item['id']]
    return dict(item, who=who, stops=stops, price=FREE, agent=False, optional=False, when=None)


def all_steps():
    return [_legacy_step(item) for item in checklist.STEPS] + list(NEW_STEPS)


def by_id(step_id):
    return next((item for item in all_steps() if item['id'] == step_id), None)


def state_code(person):
    from fuck_data_brokers import coverage
    return coverage.state_code(person.get('state', ''))


def applies(item, person):
    when = item['when']
    if not when:
        return True
    kind = when[0]
    if kind == 'state':
        return state_code(person) == when[1]
    if kind == 'state_list':
        return state_code(person) in STATE_LISTS
    if kind == 'carrier':
        return person.get('carrier') == when[1]
    if kind == 'os':
        return person.get('phone_os', '') in ('', when[1])
    if kind == 'landline':
        return bool(person.get('landline'))
    if kind == 'mail_for':
        return person.get('mail_for', '') == when[1]
    return False


def permission_current(person):
    """The operator and a member on their own mailbox ask for themselves. A relative has to have signed the current wording."""
    if person.get('role') == 'captain' or person.get('self'):
        return True
    return bool(person.get('signed_on')) and int(person.get('signed_scope') or 1) >= form.SCOPE


def waiting(person, item):
    return bool(item['agent']) and not permission_current(person)


def _titled(item, person):
    """The blocker step names the carrier's own app; the state step names the state's own list."""
    item = dict(item)
    if item['id'] == 'carrier-blocker':
        name, url, price = BLOCKERS.get(person.get('carrier', ''), ('the carrier’s own app', FALLBACK_URL, FREE))
        item.update(title='Carrier call blocker: ' + name, url=url, price=price)
    if item['id'] == 'state-dnc':
        name, url, note = STATE_LISTS[state_code(person)]
        item.update(title='State list: ' + name, url=url, detail=item['detail'] + ' ' + note)
    return item


def steps_for(person):
    """Every step that applies to this person, with its done date and whether it waits for a signature."""
    done = person.get('checklist') or {}
    rows = []
    for item in all_steps():
        if not applies(item, person):
            continue
        item = _titled(item, person)
        item['done'] = done.get(item['id'], '')
        item['waiting'] = waiting(person, item)
        item['who_label'] = WHO[item['who']]
        rows.append(item)
    return rows


def phone_steps(person):
    return [row for row in steps_for(person) if row['who'] == 'person']


def progress(person):
    rows = steps_for(person)
    return sum(1 for row in rows if row['done']), len(rows)


def check_mark(person, step_id, done):
    """Refuse a mark that the permission does not yet allow. The one place both the site and the terminal ask."""
    item = by_id(step_id)
    if item is None:
        raise HouseholdError('Unknown step ' + step_id + '.')
    if done and waiting(person, item):
        raise HouseholdError(item['title'] + ' waits until ' + person['name'] + ' signs the wider permission.')
    if not applies(item, person):
        raise HouseholdError(item['title'] + ' does not apply to ' + person['name'] + '.')
    return item
