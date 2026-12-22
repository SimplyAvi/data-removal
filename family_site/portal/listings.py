"""Read what a broker's listing says, decide whether it is the person, and gather what to suggest.

A listing's text is what a person reads on the page, one line per block. Every site labels its parts
in its own words ("Used to live in", "Prior addresses", "AKA", "May go by"), so the labels are matched
by meaning here, and places, street addresses and phone numbers are recognised by their shape.
"""

import re

from fuck_data_brokers import coverage

from .names import NICKNAMES, SUFFIXES

STATE_CODES = set(coverage.STATES)
PLACE_LABELS = ('used to live in', 'prior addresses', 'previous addresses', 'past addresses', 'other addresses', 'addresses',
                'locations', 'has lived in', 'lived in', 'lives in', 'resided in', 'current address', 'previously lived in')
NAME_LABELS = ('also known as', 'akas', 'aka', 'aliases', 'may go by', 'other names', 'known as')
PHONE_LABELS = ('phone numbers', 'phone number', 'phones', 'current phone', 'previous phone numbers')
# Other people's names: read past, never kept.
OTHER_LABELS = ('relatives', 'related to', 'family', 'associates', 'possible relatives', 'possible associates', 'spouse',
                'friends', 'name variants', 'neighbors', 'includes', 'full name', 'emails', 'email addresses', 'connections')
LABELS = [(label, kind) for kinds, kind in ((PLACE_LABELS, 'places'), (NAME_LABELS, 'names'), (PHONE_LABELS, 'phones'), (OTHER_LABELS, 'other'))
          for label in kinds]
LABELS.sort(key=lambda item: -len(item[0]))

# Spaces within one line only: a place, street or number never runs across two lines of a listing.
SP = r"[ \t\xa0]"
CITY_STATE = re.compile(r"((?:[A-Z][A-Za-z.'\-]*" + SP + r"){0,3}[A-Z][A-Za-z.'\-]*),?" + SP + r"([A-Z]{2})(?![A-Za-z])")
STREET = re.compile(r"\b(\d{1,6}(?:" + SP + r"1/2)?(?:" + SP + r"+[A-Za-z0-9#.'/\-]+){1,8}?)," + SP + r"+((?:[A-Za-z.'\-]+" + SP + r"?){1,4})," + SP +
                    r"+([A-Z]{2})" + SP + r"+(\d{5})(?:-\d{4})?\b")
PHONE = re.compile(r"\(?\b(\d{3})\)?(?:" + SP + r"|[.\-])?(\d{3})(?:" + SP + r"|[.\-])(\d{4})\b")
# "Age 40s" is a range some sites show instead of an age, so a number followed by "s" is no age.
AGE = re.compile(r"\bage\b\s*:?\s*(\d{1,3})(?![\ds])", re.I)
WORD = re.compile(r"^[A-Za-z][A-Za-z.'\-]*$")
# Words of the site's own buttons and links ("View Free Details", "Full Report"), which follow a list of names.
NOT_NAMES = {'view', 'free', 'details', 'detail', 'report', 'reports', 'records', 'record', 'profile', 'see', 'full', 'more',
             'show', 'open', 'click', 'here', 'background', 'check', 'unlock', 'search', 'results'}
# A detail page lists neighbours with their addresses under a heading of its own; nothing after it is the
# person's. Only a line that is the heading alone counts: the page's list of sections near the top names it
# too ("Neighbors & Associates"), long before the person's own addresses.
NEIGHBOURS = re.compile(r"^[ \t]*(?:possible[ \t]+)?(?:neighbors|neighbours|nearby people|people nearby)[ \t]*(?:\(\d+\))?[ \t]*$", re.I | re.M)
MORE = re.compile(r"\+\s*\d+\s*more|view more|show more|\band \d+ more\b", re.I)


# Some sites put several labelled parts on one line ("Locations: ... Relatives: ... Aliases: ... Includes
# Address(12)"), so a label with a colon, or the word Includes, starts a new line wherever it appears.
INLINE = re.compile(r'(?<=\S)\s+(?=(?:' + '|'.join(re.escape(label) for label, _kind in LABELS) + r')\s*:|includes\b)', re.I)


def _label(line):
    """(kind, rest of the line) when the line starts with a label, else None."""
    low = line.casefold()
    for label, kind in LABELS:
        if low == label or low.startswith((label + ':', label + ' ', label + ',')):
            return kind, line[len(label):].lstrip(' :,')
    return None


def sections(text):
    """The text before any label (name, age, current place), and each labelled part's text, by kind."""
    head, parts, kind = [], {'places': [], 'names': [], 'phones': [], 'other': []}, None
    for raw in INLINE.sub('\n', text).splitlines():
        line = ' '.join(raw.split())
        if not line:
            continue
        found = _label(line)
        if found:
            kind, rest = found
            if rest:
                parts[kind].append(rest)
            continue
        (parts[kind] if kind else head).append(line)
    return head, parts


def _city(text):
    words = text.split()
    while words and words[0].casefold() in ('in', 'of', 'near'):
        words = words[1:]
    city = ' '.join(words)
    return city.title() if city.isupper() else city


def places_in(text):
    """Every "City, ST" or "City ST". A street address gives only its city, so a street suffix such as CT or NE is never read as a state."""
    text = STREET.sub(lambda match: '\n' + match.group(2).strip() + ', ' + match.group(3) + '\n', text)
    found = []
    for city, code in CITY_STATE.findall(text):
        if code in STATE_CODES:
            place = _city(city) + ', ' + code
            if place.casefold() not in (item.casefold() for item in found):
                found.append(place)
    return found


CITY_LINE = r"((?:[A-Z][A-Za-z.'\-]*" + SP + r"){0,3}[A-Z][A-Za-z.'\-]*),?" + SP + r"+([A-Z]{2})" + SP + r"+(\d{5})"
# FastPeopleSearch writes an address without commas, the street on one line and "City ST ZIP" on the next,
# or both on one line; the street then ends at its suffix (St, Ave, Ct ...), with any direction or unit after it.
TWO_LINES = re.compile(r"(?m)^" + SP + r"*(\d{1,6}" + SP + r"+[^\n,]*[A-Za-z][^\n,]*?)" + SP + r"*\n" + SP + r"*" + CITY_LINE)
SUFFIX = (r"(?:st|street|ave|avenue|rd|road|dr|drive|ln|lane|ct|court|blvd|boulevard|way|pl|place|cir|circle|ter|terrace|pkwy|"
          r"parkway|hwy|highway|trl|trail|loop|sq|square|pike|run|path|row|xing|crossing|cv|cove|pt|point|bnd|bend|rdg|ridge|"
          r"aly|alley|plz|plaza|expy|tpke|mnr|manor|hts|heights|vw|view|walk|grv|grove|spur)")
ONE_LINE = re.compile(r"\b(\d{1,6}" + SP + r"+[^\n,]{1,60}?" + SP + r"(?i:" + SUFFIX + r")\.?(?:" + SP + r"+(?i:n|s|e|w|ne|nw|se|sw))?"
                      r"(?:" + SP + r"+(?i:apt|unit|ste|suite|lot|#)" + SP + r"*#?[A-Za-z0-9\-]+)?)" + SP + r"+" + CITY_LINE)


def streets_in(text):
    """Street addresses with city, state and ZIP, written the same way whichever way the site wrote them."""
    text = TWO_LINES.sub(lambda m: m.group(1) + ', ' + m.group(2) + ', ' + m.group(3) + ' ' + m.group(4), text)
    text = ONE_LINE.sub(lambda m: m.group(1) + ', ' + m.group(2) + ', ' + m.group(3) + ' ' + m.group(4), text)
    found = []
    for match in STREET.finditer(text):
        street, city, code, zip_code = match.groups()
        if code not in STATE_CODES:
            continue
        street = ' '.join(street.split())
        address = (street.title() if street.isupper() else street) + ', ' + _city(city.strip()) + ', ' + code + ' ' + zip_code
        if address.casefold() not in (item.casefold() for item in found):
            found.append(address)
    return found


def phones_in(text):
    found = []
    for area, exchange, line in PHONE.findall(text):
        digits = area + exchange + line
        if digits[0] not in '01' and digits not in found:
            found.append(digits)
    return found


def names_in(texts):
    found = []
    for text in texts:
        for piece in re.split(r'[•\n,;|]', MORE.sub('', text)):
            words = piece.split()
            if 2 <= len(words) <= 5 and all(WORD.match(word) and word.casefold() not in NOT_NAMES for word in words):
                name = ' '.join(words)
                if name.casefold() not in (item.casefold() for item in found):
                    found.append(name)
    return found


def _name_line(line):
    """The listed name from a listing's first line, and any name the site writes beside it ("also ...")."""
    also = ''
    match = re.search(r'\s+also\s+(.+)$', line)
    if match:
        line, also = line[:match.start()], match.group(1)
    line = re.split(r',\s*age\b|\s+age\s+\d|\s+in\s+[A-Z]|\s+living in\s', line, maxsplit=1, flags=re.I)[0]
    return ' '.join(line.split()).strip(' ,'), also


def read(text, link=''):
    """One listing: its name, age, places, street addresses, phone numbers and other names."""
    head, parts = sections(text)
    name, also = _name_line(head[0]) if head else ('', '')
    head_text = '\n'.join(head[1:] + ([head[0][len(name):]] if head else []))
    age = AGE.search('\n'.join(head))
    places = places_in(head_text + '\n' + '\n'.join(parts['places']))
    streets = streets_in(text)
    phones = phones_in('\n'.join(head + parts['phones']))
    others = names_in(parts['names'] + ([also] if also else []))
    return {
        'name': name, 'age': int(age.group(1)) if age else None, 'link': link,
        'places': places, 'addresses': streets, 'phones': phones,
        'other_names': [item for item in others if item.casefold() != name.casefold()],
    }


def read_detail(text):
    """What a listing's own page adds: every street address and phone number before the neighbours, and its other names."""
    cut = NEIGHBOURS.search(text)
    text = text[:cut.start()] if cut else text
    _head, parts = sections(text)
    return {'addresses': streets_in(text)[:20], 'phones': phones_in(text)[:15], 'other_names': names_in(parts['names'])[:15]}


def _tokens(name):
    words = [word.strip('.,').casefold() for word in name.split()]
    if len(words) > 2 and words[-1] in SUFFIXES:
        words = words[:-1]
    return words


def first_names(person):
    """The person's first name, its common short forms, the long forms it is short for, and the first names of their other names."""
    names = [person['name']] + list(person.get('aliases') or [])
    firsts = set()
    for name in names:
        words = _tokens(name)
        if not words:
            continue
        first = words[0]
        firsts.add(first)
        firsts.update(nick.casefold() for nick in NICKNAMES.get(first, []))
        firsts.update(long for long, nicks in NICKNAMES.items() if first in (nick.casefold() for nick in nicks))
    return sorted(firsts)


def last_names(person):
    names = [person['name']] + list(person.get('aliases') or [])
    return sorted({_tokens(name)[-1] for name in names if len(_tokens(name)) > 1})


def _place_key(place):
    city, _comma, code = place.rpartition(',')
    city = re.sub(r'[^a-z ]', '', city.casefold()).replace('saint ', 'st ')
    return ' '.join(city.split()) + '|' + code.strip().upper()


def home_places(person):
    """The person's own city and every saved past place, as comparable keys."""
    code = coverage.state_code(person['state'])
    keys = {_place_key(person['city'] + ', ' + code)} if code else set()
    for address in person.get('past_addresses') or []:
        keys.update(_place_key(place) for place in places_in(address))
    return keys


def name_fits(person, name):
    """The first name, or a short or long form of it, and the last name match one of the person's names."""
    words = _tokens(name)
    return len(words) >= 2 and words[0] in first_names(person) and words[-1] in last_names(person)


def match(person, listing):
    """Why a listing looks like the person, or '' when it does not. The name must fit and so must a place, a phone or a ZIP."""
    if not name_fits(person, listing['name']):
        return ''
    reasons = []
    places = {_place_key(place) for place in listing['places'] + places_in('\n'.join(listing['addresses']))}
    shared = places & home_places(person)
    if shared:
        reasons.append('lists ' + ', '.join(sorted(key.split('|')[0].title() + ', ' + key.split('|')[1] for key in shared)))
    if person.get('phone') and person['phone'] in listing['phones']:
        reasons.append('lists their phone number')
    if person.get('zip') and any(address.endswith(' ' + person['zip']) for address in listing['addresses']):
        reasons.append('lists their ZIP code')
    return ' and '.join(reasons)


def phone_shown(digits):
    return '(' + digits[:3] + ') ' + digits[3:6] + '-' + digits[6:]


def suggestions(person, searches):
    """Other names and addresses from listings that look like the person, each with the sites that show it.

    Only what is not saved yet is offered, and nothing is saved until the person ticks it.
    """
    have_names = {name.casefold() for name in [person['name']] + list(person.get('aliases') or [])}
    have_addresses = {address.casefold() for address in person.get('past_addresses') or []}
    code = coverage.state_code(person['state'])
    here = _place_key(person['city'] + ', ' + code) if code else ''
    names, addresses = {}, {}
    for result in searches:
        for listing in result.get('listings') or []:
            if not listing.get('likely'):
                continue
            for name in [listing['name']] + listing.get('other_names', []):
                if name and name.casefold() not in have_names:
                    names.setdefault(name.casefold(), [name, []])[1].append(result['broker_name'])
            for address in listing.get('addresses', []) + [place for place in listing.get('places', []) if _place_key(place) != here]:
                if address.casefold() not in have_addresses:
                    addresses.setdefault(address.casefold(), [address, []])[1].append(result['broker_name'])
    def ordered(found):
        rows = [{'text': text, 'sites': sorted(set(sites))} for text, sites in found.values()]
        streets = [row for row in rows if STREET.search(row['text'])]
        rest = [row for row in rows if row not in streets]
        key = lambda row: (-len(row['sites']), row['text'].casefold())
        return sorted(streets, key=key) + sorted(rest, key=key)
    return {'names': ordered(names)[:20], 'addresses': ordered(addresses)[:30]}
