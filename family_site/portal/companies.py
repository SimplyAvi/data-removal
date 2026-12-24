"""What a company card says about a company: where its website and opt-out page are, where it is based, what else it is
called, and what the California data broker registry says it reports.

The registry facts are the company's own answers to the state (data/ca_registry.json, made by data/make_ca_registry.py);
a company the registry does not list shows its website, its opt-out page and a line on what kind of company it is, taken from
the letters tool's own record of where it came from. Nothing is guessed from a name.
"""

import functools
import json
import re
from pathlib import Path
from urllib.parse import urlparse

REGISTRY_FILE = Path(__file__).with_name('data') / 'ca_registry.json'
# The letters tool names its California entries ca-<registry id>, which is the registry's own Broker ID.
CALIFORNIA_KEY = re.compile(r'^ca-(\d+)$')
SUFFIXES = {'inc', 'llc', 'lp', 'llp', 'ltd', 'corp', 'corporation', 'co', 'company', 'incorporated', 'limited', 'the'}


# One plain line on what each company does, written from what the company says about itself, for the companies this site is
# most likely to name. Any other company gets the line for its kind, chosen from the letters tool's
# source field (registry and reported brokers, platforms, phone companies); one added by hand gets none, because nothing is
# guessed from a name.
DOES = {
    'fastpeoplesearch': 'A free people-search website that lists names, ages, addresses and phone numbers.',
    'truepeoplesearch': 'A free people-search website that lists names, ages, addresses and phone numbers.',
    'searchpeoplefree': 'A free people-search website that lists names, addresses and phone numbers.',
    'fastbackgroundcheck': 'A people-search and background-check website built from public records.',
    'usphonebook': 'A free phone-number and people lookup website.',
    'spokeo': 'A people-search website that gathers public records and online data into profiles.',
    'whitepages': 'A people-search and phone lookup website.',
    'radaris': 'A people-search website with profiles built from public records.',
    'acxiom': 'One of the largest sellers of consumer data for marketing.',
    'epsilondatamanagement': 'A marketing data company that builds customer lists for brands.',
    'liveramp': "Links a person's records across companies for advertising.",
    'wiland': 'Builds marketing lists from shopping and donation records.',
    'corelogic': 'Property, mortgage and home-insurance data.',
    'recentlybooked': 'Publishes arrest records and booking photos.',
    'addressscoop': 'A website that looks people up by their street address.',
    'mississippitornadoalley': 'The company behind several free people-search websites.',
    'freedataservices': 'The company behind a free people-search website.',
    'experian': 'A credit reporting company that also sells marketing data.',
    'equifax': 'A credit reporting company that also sells marketing data.',
    'transunion': 'A credit reporting company that also sells marketing data.',
}
# The letters tool's own `source` for a company says what kind it is. Registries and evidence-backed reports list data brokers;
# platforms and phone companies are where a person holds an account, which the tool says are not data brokers.
GENERAL = 'A data broker: it collects personal information and sells or shares it.'
PLATFORM = 'A company whose service you may have an account with. It is not a data broker.'
PHONE = 'A phone company.'


def _kind_line(source, registered):
    source = (source or '').casefold()
    if source.endswith(' registry') or source == 'reported, with evidence' or (registered and not source):
        return GENERAL
    if source.startswith('platform'):
        return PLATFORM
    if source.startswith('phone company'):
        return PHONE
    return ''


@functools.cache
def _registry():
    data = json.loads(REGISTRY_FILE.read_text(encoding='utf-8'))
    by_name = {}
    for number, row in data['brokers'].items():
        for label in (row['name'], row['dba']):
            if _plain(label):
                by_name.setdefault(_plain(label), number)
    return data, by_name


def _plain(name):
    words = [word for word in re.sub(r'[^a-z0-9]+', ' ', (name or '').casefold()).split() if word not in SUFFIXES]
    return ''.join(words)


def web_address(text):
    """The first web address in a registry cell, as the letters tool reads one (a cell may list several, separated by semicolons).

    Anything that is not http or https, such as javascript: or data:, is no address."""
    from fuck_data_brokers import addresses
    parts = re.split(r'[;\s]+', (text or '').strip())
    return addresses.web_address(parts[0]) if parts and parts[0] else ''


def host_of(address):
    return (urlparse(address).netloc or '').removeprefix('www.')


def registry_row(name, key=''):
    data, by_name = _registry()
    match = CALIFORNIA_KEY.match(key or '')
    number = match.group(1) if match and match.group(1) in data['brokers'] else by_name.get(_plain(name))
    return data['brokers'].get(number) if number else None


def _based(row):
    place = ', '.join(part for part in (row['city'].title() if row['city'].isupper() else row['city'], row['state']) if part)
    if row['country'] and row['country'] != 'United States':
        place = (place + ', ' if place else '') + row['country']
    return place


def card(name, key='', website='', optout='', source=''):
    """The facts for one company's card. `website` and `optout` come from the letters tool's own record of the company."""
    row = registry_row(name, key)
    site = web_address(website) or (web_address(row['website']) if row else '')
    privacy = web_address(optout) or (web_address(row['privacy']) if row else '')
    others = []
    if row:
        others = [label for label in (row['name'], row['dba']) if label and _plain(label) != _plain(name) and label not in others]
    facts = None
    if row:
        asked = row['delete']
        facts = {
            'collects': row['collects'], 'shared': row['shared'], 'asked': asked['received'], 'whole': asked['whole'],
            'part': asked['part'], 'denied': asked['denied'], 'median_days': asked['median_days'],
        }
    does = DOES.get(_plain(name)) or _kind_line(source, bool(row))
    return {'name': name, 'does': does, 'website': site, 'host': host_of(site), 'privacy': privacy, 'based': _based(row) if row else '',
            'others': others, 'registry': facts}


def for_broker(state, key):
    """The card for one company in a person's letters-tool state."""
    broker = (state.get('brokers') or {}).get(key) or {}
    return card(broker.get('name') or key, key, broker.get('website', ''), broker.get('rights_url', ''), broker.get('source', ''))
