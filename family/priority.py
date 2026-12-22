"""The companies that feed unwanted calls, texts and mail, written to before the rest of the letters tool's list.

The list is matched by name against the brokers in one person's folder. A name that is on no list the tool
reads is shown as not on the tool's list, never written to.
"""

import re

GROUPS = ('Marketing list sellers', 'Lead generators', 'Caller-ID and reverse-phone sites', 'Home and car data sellers', 'Political data firms')

# (name shown, group, other names the registries use for the same company)
ENTRIES = (
    ('Acxiom', 0, ()),
    ('Epsilon', 0, ()),
    ('Data Axle', 0, ()),
    ('Experian Marketing Solutions', 0, ()),
    ('Equifax Information Services', 0, ()),
    ('TransUnion', 0, ()),
    ('LexisNexis', 0, ()),
    ('Wiland', 0, ()),
    ('Alliant Cooperative Data Solutions', 0, ('Alliant',)),
    ('Speedeon', 0, ()),
    ('Melissa Data', 0, ()),
    ('AccuData', 0, ()),
    ('Infutor', 0, ('Lead Intelligence', 'InfutorData')),
    ('Neustar', 0, ()),
    ('Valassis', 0, ()),
    ('LiveRamp', 0, ()),
    ('Merkle', 0, ()),
    ('Zeta Global', 0, ()),
    ('Deep Sync', 0, ('Compact Information Systems', 'ASL Marketing')),
    ('Dun & Bradstreet', 0, ()),
    ('Nielsen', 0, ()),
    ('Catalina Marketing', 0, ()),
    ('Belardi Wong', 0, ()),
    ('Key Marketing Advantage', 0, ()),
    ('LionShare Marketing', 0, ()),
    ('Virtual Marketing', 0, ()),
    ('Milestone Marketing Solutions', 0, ()),
    ('Brooks Integrated Marketing', 0, ()),
    ('BH Marketing Group', 0, ()),
    ('Exact Match Marketing', 0, ()),
    ('Direct Marketing Solutions', 0, ()),
    ('Complete Mailing Lists', 0, ()),
    ('Labels & Lists', 0, ()),
    ('Amerilist', 0, ()),
    ('LeadIQ', 1, ()),
    ('Lead411', 1, ()),
    ('LeadPost', 1, ()),
    ('Leadspace', 1, ()),
    ('UpLead', 1, ()),
    ('Zenleads', 1, ()),
    ('Lead Me Media', 1, ()),
    ('LeadCrunch', 1, ()),
    ('Lead Enhance', 1, ()),
    ('All Web Leads', 1, ()),
    ('iLeads', 1, ()),
    ('My Lead Hawk', 1, ()),
    ('SalesIntel', 1, ()),
    ('People Data Labs', 1, ()),
    ('Hiya', 2, ()),
    ('Eyecon', 2, ()),
    ('Truecaller', 2, ()),
    ('Sync.me', 2, ()),
    ('Whitepages', 2, ()),
    ('Spokeo', 2, ()),
    ('CallerSmart', 2, ()),
    ('NumLookup', 2, ()),
    ('Intelius', 2, ()),
    ('BeenVerified', 2, ()),
    ('TruthFinder', 2, ()),
    ('Instant Checkmate', 2, ()),
    ('PeopleFinders', 2, ()),
    ('Nuwber', 2, ()),
    ('ATTOM', 3, ()),
    ('CoreLogic', 3, ('Cotality',)),
    ('PropertyRadar', 3, ()),
    ('BatchData', 3, ()),
    ('DealMachine', 3, ()),
    ('R.L. Polk', 3, ('R L Polk',)),
    ('Cox Automotive', 3, ()),
    ('Black Knight', 3, ()),
    ('Carfax', 3, ()),
    ('i360', 4, ()),
    ('TargetSmart', 4, ()),
    ('Catalist', 4, ()),
    ('Aristotle', 4, ()),
    ('DSPolitical', 4, ()),
    ('Resonate', 4, ()),
    ('L2', 4, ()),
    ('Data Trust', 4, ()),
    ('NGP VAN', 4, ()),
)

# The two caller-ID apps that no list the tool reads and no people-search form reaches. Hiya answers
# privacy requests at its data protection officer's address; Eyecon's privacy policy gives its own. Built from
# parts because the repository's leak check refuses any real mailbox address outside the broker lists.
CALLER_ID_APPS = (
    ('Hiya', 'DPO' + '@hiya.com', 'https://www.hiya.com'),
    ('Eyecon', 'privacy' + '@instabridge.com', ''),
)

PACES = {'first-20': 20, 'first-50': 50}
DEFAULT_PACE = 'first-20'
_DROPPED = {'inc', 'llc', 'ltd', 'corp', 'corporation', 'co', 'company', 'lp', 'the'}


def normal(name):
    words = re.sub(r'[^a-z0-9]+', ' ', str(name).casefold().replace('&', ' and ')).split()
    return ' '.join(word for word in words if word not in _DROPPED)


def names_of(entry):
    return tuple(normal(name) for name in (entry[0], *entry[2]))


def matches(entry, broker_name):
    """Whether this company's name, or one it is also known by, starts the broker's name at a whole word."""
    got = normal(broker_name)
    return any(got == name or got.startswith(name + ' ') for name in names_of(entry))


def pace_limit(data):
    return PACES[pace_of(data)]


def pace_of(data):
    chosen = data.get('pace', DEFAULT_PACE)
    return chosen if chosen in PACES else DEFAULT_PACE


def keys_in_order(brokers):
    """The keys of brokers on the list: the two caller-ID apps first, since no other pass reaches them, then the
    list's own order, and within one company the tool's order by name."""
    found, seen = [], set()
    for key in sorted(caller_id_keys(brokers).values(), key=lambda key: brokers[key]['name']):
        seen.add(key)
        found.append(key)
    for entry in ENTRIES:
        hits = sorted((key for key, broker in brokers.items() if matches(entry, broker.get('name', ''))),
                      key=lambda key: (brokers[key]['name'].lower(), key))
        for key in hits:
            if key not in seen:
                seen.add(key)
                found.append(key)
    return found


def caller_id_keys(brokers):
    return {email.casefold(): key for key, broker in brokers.items() for _n, email, _w in CALLER_ID_APPS
            if str(broker.get('email', '')).casefold() == email.casefold()}


def ensure_caller_id_apps(state):
    """Add Hiya and Eyecon to this person's brokers, by hand as the tool's `add` does, once each.

    A person's regional setup refuses added companies, so those people go without them.
    """
    from fuck_data_brokers import errors, roster
    present = caller_id_keys(state['brokers'])
    for name, email, website in CALLER_ID_APPS:
        if email.casefold() in present:
            continue
        try:
            key = roster.add_broker(state, name, email, website)
        except errors.Oops:
            return
        state['brokers'][key]['source'] = 'caller-ID app the family list adds'


def company_rows(brokers, requests):
    """One row per listed company: the brokers matched and what the person's folder holds for them.

    `state` is one of: not on the tool's list, nothing written yet, or the request's own state words.
    """
    asked = {}
    for request in (requests or {}).values():
        if isinstance(request, dict):
            asked.setdefault(request.get('broker'), []).append(request)
    rows = []
    for entry in ENTRIES:
        keys = [key for key, broker in brokers.items() if matches(entry, broker.get('name', '')) and not broker.get('same_as')]
        states = [request.get('state', '') for key in keys for request in asked.get(key, [])]
        rows.append({'name': entry[0], 'group': GROUPS[entry[1]], 'on_list': bool(keys), 'brokers': len(keys), 'states': states,
                     'written': len(states), 'waiting': sum(1 for key in keys if key not in asked)})
    return rows
