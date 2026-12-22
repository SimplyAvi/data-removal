"""The people-search and reverse-phone sites the quick search visits, and how each one's pages are read.

These sites publish home addresses and phone numbers for anyone to copy, which is how marketing mail,
sales calls and scam calls find people. Each one is searched the way a person would: one results page
for the name and place, one for the phone number, and the listing that looks like the person.

A results page is read with one rule for every site (see browse.CARDS): each link to a listing that
carries the searched name marks a listing, and its text is the largest block around it that holds no
other such link. A site only adds the pattern of its listing links and, where its page says so, the
words or status of its own "no results" page. Patterns were read on each site's live pages in
December 2026; a site that changes its links shows up as "could not tell", never as "not listed".
"""

import re
from urllib.parse import quote

from fuck_data_brokers import coverage


class Broker:
    def __init__(self, key, name, listing, name_url=None, phone_url=None, not_found=None, card='', checked=True, named_links=True):
        self.key, self.name = key, name
        self.listing = listing
        # False: the site's listing links carry only a number, not the person's name, so they cannot be told
        # from relatives' links by name and the site's card selector marks each listing instead.
        self.named_links = named_links
        self.name_url, self.phone_url = name_url, phone_url
        # (HTTP status, words) on the site's own empty results page; either may be None.
        self.not_found = not_found
        self.card = card
        # False: the listing pattern was not seen on a live results page, because the site always asked
        # for a person check first. Its listings are still read when the person answers that check.
        self.checked = checked

    def says_not_found(self, status, title, text):
        """The site's own "no results" page, read from its title and text: USPhonebook's title says "0 Public Records Found"."""
        if not self.not_found:
            return False
        wanted_status, words = self.not_found
        if wanted_status is not None and status != wanted_status:
            return False
        return words is None or re.search(words, (title or '') + '\n' + (text or ''), re.I) is not None


def slug(text):
    return re.sub(r'[^a-z0-9]+', '-', text.casefold()).strip('-')


def title_slug(text):
    return '-'.join(part.capitalize() for part in slug(text).split('-') if part)


def state_name(code):
    return coverage.STATES[code].replace('_', ' ')


def _phone_parts(digits):
    return digits[:3], digits[3:6], digits[6:]


def _dashed(digits):
    return '-'.join(_phone_parts(digits))


BROKERS = [
    Broker('fastpeoplesearch', 'FastPeopleSearch', r'^https://www\.fastpeoplesearch\.com/[a-z0-9-]+_id_[A-Z]-?\d+',
           name_url=lambda f, l, city, st: 'https://www.fastpeoplesearch.com/name/%s-%s_%s-%s' % (slug(f), slug(l), slug(city), st.lower()),
           phone_url=lambda d: 'https://www.fastpeoplesearch.com/' + _dashed(d),
           not_found=(404, r'No results found')),
    Broker('truepeoplesearch', 'TruePeopleSearch', r'^https://www\.truepeoplesearch\.com/find/person/[A-Za-z0-9]+',
           name_url=lambda f, l, city, st: 'https://www.truepeoplesearch.com/results?name=%s&citystatezip=%s' % (
               quote(f + ' ' + l), quote(city + ', ' + st)),
           card='.card-summary', checked=False, named_links=False),
    Broker('spokeo', 'Spokeo', r'^https://www\.spokeo\.com/[A-Za-z-]+/[A-Za-z-]+/[A-Za-z-]+/p\d{6,}',
           name_url=lambda f, l, city, st: 'https://www.spokeo.com/%s-%s/%s/%s' % (title_slug(f), title_slug(l), title_slug(state_name(st)), title_slug(city)),
           phone_url=lambda d: 'https://www.spokeo.com/' + _dashed(d),
           not_found=(404, r'did not match any results')),
    Broker('whitepages', 'Whitepages (411.com)', r'^https://www\.whitepages\.com/person/[a-z]{2}/[a-z0-9-]+/[a-z0-9-]+/[A-Za-z0-9]+',
           name_url=lambda f, l, city, st: 'https://www.411.com/name/%s-%s/%s-%s' % (title_slug(f), title_slug(l), title_slug(city), st),
           phone_url=lambda d: 'https://www.411.com/phone/1-' + _dashed(d),
           not_found=(404, r'Not Found|can.t find')),
    Broker('searchpeoplefree', 'SearchPeopleFree', r'^https://www\.searchpeoplefree\.com/find/[a-z0-9-]+/[A-Za-z0-9]{8,}$',
           name_url=lambda f, l, city, st: 'https://www.searchpeoplefree.com/find/%s-%s/%s/%s' % (slug(f), slug(l), st.lower(), slug(city)),
           phone_url=lambda d: 'https://www.searchpeoplefree.com/phone-lookup/' + _dashed(d),
           not_found=(404, r'Not Found')),
    Broker('fastbackgroundcheck', 'FastBackgroundCheck', r'^https://www\.fastbackgroundcheck\.com/people/[a-z0-9-]+/id/[a-z]-?\d+',
           name_url=lambda f, l, city, st: 'https://www.fastbackgroundcheck.com/people/%s-%s/%s-%s' % (slug(f), slug(l), slug(city), st.lower()),
           phone_url=lambda d: 'https://www.fastbackgroundcheck.com/phone/' + _dashed(d),
           not_found=(404, r'Not Found')),
    Broker('usphonebook', 'USPhonebook', r'^https://www\.usphonebook\.com/[a-z0-9-]+/U[A-Za-z0-9]{15,}',
           name_url=lambda f, l, city, st: 'https://www.usphonebook.com/%s-%s/%s/%s' % (slug(f), slug(l), slug(state_name(st)), slug(city)),
           phone_url=lambda d: 'https://www.usphonebook.com/' + _dashed(d),
           not_found=(404, r'0 Public Records Found|did not return a valid result|unknown phone')),
    # Radaris searches the whole country by name, so its listings are matched by place afterwards.
    Broker('radaris', 'Radaris', r'^https://radaris\.com/person/[A-Za-z-]+/[A-Za-z0-9.]+',
           name_url=lambda f, l, city, st: 'https://radaris.com/p/%s/%s/' % (title_slug(f), title_slug(l)),
           not_found=(404, None), card='section.teaser-profile-info-wrap, div.teaser-card'),
]

# These stop every automated visit before showing a result, even in a visible window, so the search
# names them with a link for the person to open in their own browser instead of waiting on each one.
BY_HAND = [
    ('ThatsThem', 'https://thatsthem.com/name/{First}-{Last}/{City}-{ST}'),
    ('Nuwber', 'https://nuwber.com/search?name={First}%20{Last}&city={City}&state={ST}'),
    ('CyberBackgroundChecks', 'https://www.cyberbackgroundchecks.com/people/{first}-{last}/{st}/{city}'),
    ('SmartBackgroundChecks', 'https://www.smartbackgroundchecks.com/people/{first}-{last}/{city}/{st}'),
    ('PeopleFinders', 'https://www.peoplefinders.com/name/{first}-{last}/{st}/{city}'),
    ('AdvancedBackgroundChecks', 'https://www.advancedbackgroundchecks.com/names/{first}-{last}_{city}-{st}'),
    ('PeopleSearchNow', 'https://www.peoplesearchnow.com/person/{first}-{last}_{city}-{st}'),
]


def by_key(key):
    return next((broker for broker in BROKERS if broker.key == key), None)


def where(person):
    """First and last name, city and two-letter state, the way every search address is built."""
    parts = person['name'].split()
    code = coverage.state_code(person['state'])
    return parts[0], parts[-1], person['city'], code


def plan(person):
    """(broker, kind, address) for each search: by name and place everywhere, by phone where a site looks numbers up."""
    first, last, city, code = where(person)
    searches = []
    if code and len(person['name'].split()) > 1:
        searches += [(broker, 'name', broker.name_url(first, last, city, code)) for broker in BROKERS if broker.name_url]
    phone = person.get('phone') or ''
    if len(phone) == 10:
        searches += [(broker, 'phone', broker.phone_url(phone)) for broker in BROKERS if broker.phone_url]
    return searches


def by_hand_links(person):
    first, last, city, code = where(person)
    if not code:
        return []
    values = {'First': title_slug(first), 'Last': title_slug(last), 'first': slug(first), 'last': slug(last),
              'City': quote(city), 'city': slug(city), 'ST': code, 'st': code.lower()}
    return [(name, template.format(**values)) for name, template in BY_HAND]
