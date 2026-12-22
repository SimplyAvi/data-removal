"""A quick search of the people-search sites for one person, and the saved record of what each site showed.

Each search keeps its own folder, <household folder>/broker-search/<person>/<search id>/, holding
record.json and, for every page visited, a picture of the page (.jpg) and its text and layout (.html,
with scripts removed). The record names the address searched, the address the site ended on, the time,
what the page said and the listings read from it, so a later reader can see where each listing was found.

A site's answer is one of four:
  listed      a listing with the person's name and their city, phone number or ZIP code
  others      listings with the same name, none showing their place, phone or ZIP
  not_listed  the site's own "no results" page
  unclear     anything else: a check nobody answered, a refused visit, an error, or a page that showed
              neither listings nor "no results". Never counted as not listed.
"""

import json
import re
import secrets
from datetime import datetime, timezone

from family import paths, ps_run
from family.errors import HouseholdError

from . import brokers, browse, jobs, listings, removals

ID = re.compile(r'^\d{8}-\d{6}-[a-f0-9]{4}$')
FILE = re.compile(r'^[a-z0-9-]+\.(?:jpg|html)$')
# Listing pages opened after the results pages, so one search stays a few minutes long.
DETAIL_BUDGET = 8
# Strongest first: a site counts as not listed only when every search of it said so.
OUTCOMES = ('listed', 'others', 'unclear', 'not_listed')


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _folder(slug):
    return paths.private_dir(paths.private_dir(paths.data_root() / 'broker-search') / slug)


def _search_folder(slug, search_id):
    if not ID.match(search_id or ''):
        return None
    return _folder(slug) / search_id


def load(slug, search_id):
    folder = _search_folder(slug, search_id)
    if folder is None or not (folder / 'record.json').is_file():
        return None
    return json.loads((folder / 'record.json').read_text())


def all_for(slug):
    """Every search kept for the person, newest first."""
    folder = paths.data_root() / 'broker-search' / slug
    if not folder.is_dir():
        return []
    found = [load(slug, child.name) for child in folder.iterdir() if ID.match(child.name)]
    return sorted((record for record in found if record), key=lambda record: record['id'], reverse=True)


def copy_path(slug, search_id, name):
    """A saved page copy of a search, or None. Only names the search wrote are accepted."""
    folder = _search_folder(slug, search_id)
    if folder is None or not FILE.match(name or ''):
        return None
    path = folder / name
    return path if path.is_file() and not path.is_symlink() else None


def summary(record):
    """Sites by answer, each site once, its strongest answer from the name and phone searches."""
    rank = {outcome: number for number, outcome in enumerate(OUTCOMES)}
    best = {}
    for result in record.get('results', []):
        name = result['broker_name']
        if name not in best or rank[result['outcome']] < rank[best[name]]:
            best[name] = result['outcome']
    return {outcome: sorted(name for name, found in best.items() if found == outcome) for outcome in OUTCOMES}


class Search:
    def __init__(self, person, started_by='', only=None, purpose='search'):
        """`only` names the sites to visit (a recheck of the listings due); `purpose` is 'recheck' for the thirty-day search again."""
        self.person = dict(person)
        self.only = list(only) if only else None
        now = _now()
        self.id = now.strftime('%Y%m%d-%H%M%S') + '-' + secrets.token_hex(2)
        self.folder = None
        self.session = None
        self.details_left = DETAIL_BUDGET
        first, last, city, code = brokers.where(person)
        self.record = {
            'id': self.id, 'slug': person['slug'], 'started': now.isoformat(), 'finished': None, 'state': 'running',
            'why': '', 'by': started_by, 'job': None, 'purpose': purpose, 'only': self.only,
            'searched_for': {'name': person['name'], 'city': city, 'state': code, 'zip': person.get('zip', ''),
                             'phone': listings.phone_shown(person['phone']) if len(person.get('phone') or '') == 10 else '',
                             'aliases': list(person.get('aliases') or [])},
            'results': [],
            'by_hand': [] if self.only else [{'name': name, 'url': url} for name, url in brokers.by_hand_links(person)],
        }

    def steps(self):
        steps = [('Opening Chrome on this Mac', lambda: self._guard(self.open))]
        for broker, kind, url in brokers.plan(self.person):
            if self.only and broker.key not in self.only:
                continue
            label = broker.name + (' by name' if kind == 'name' else ' by phone number')
            steps.append((label, lambda broker=broker, kind=kind, url=url: self._guard(lambda: self.search(broker, kind, url))))
        steps.append(('Saving what was found', lambda: self._guard(self.finish)))
        return steps

    def _guard(self, action):
        """A step that fails ends the job, so the window is closed and the record and the job page say why it stopped."""
        try:
            action()
        except Exception as problem:
            if self.session:
                self.session.close()
                self.session = None
            why = str(problem) if isinstance(problem, HouseholdError) else 'The search stopped unexpectedly (' + type(problem).__name__ + ').'
            self._stop(why)
            raise HouseholdError(why) from problem

    def save(self):
        self.folder = self.folder or paths.private_dir(_folder(self.person['slug']) / self.id)
        paths.private_file(self.folder / 'record.json', json.dumps(self.record, indent=2))

    def open(self):
        self.record['job'] = jobs.current()
        self.save()
        self.session = browse.Session(note=jobs.note, alert=ps_run.notify).start()
        jobs.note('Chrome is open. Leave its window alone unless a site asks you to confirm you are a person.')

    def _stop(self, why):
        self.record.update(state='stopped', why=why, finished=_now().isoformat())
        self.save()

    def _write(self, stem, visit):
        names = {}
        if visit.shot:
            paths.private_file(self.folder / (stem + '.jpg'), visit.shot)
            names['shot'] = stem + '.jpg'
        if visit.html:
            paths.private_file(self.folder / (stem + '.html'), visit.html)
            names['page'] = stem + '.html'
        return names

    def search(self, broker, kind, url):
        # Listing links are kept only when they carry the person's name, for a phone search too: otherwise
        # the links to their relatives' listings split their own listing into pieces.
        named = broker.named_links
        visit = self.session.visit(url, site=broker.name, pattern=broker.listing, card=broker.card,
                                   firsts=listings.first_names(self.person) if named else (),
                                   lasts=listings.last_names(self.person) if named else ())
        result = {
            'broker': broker.key, 'broker_name': broker.name, 'kind': kind, 'url': url, 'final_url': visit.final_url,
            'at': _now().isoformat(), 'status': visit.status, 'state': visit.state, 'outcome': 'unclear', 'why': visit.why,
            'listings': [], 'others': 0, 'checked': broker.checked,
        }
        result.update(self._write(broker.key + '-' + kind, visit))
        try:
            self._judge(broker, kind, visit, result)
            if result['listings']:
                result['outcome'] = 'listed'
                self._open_listing(broker, kind, result['listings'][0])
        except Exception as problem:  # a page the reader cannot follow is "could not tell", never a stopped search
            result.update(outcome='unclear', why='The page could not be read (' + type(problem).__name__ + ').')
        self.record['results'].append(result)
        self.save()
        jobs.note(broker.name + ': ' + self.line(result))

    def _judge(self, broker, kind, visit, result):
        if visit.state == 'check':
            result['why'] = 'The site asked to confirm a person was visiting, and nobody answered in time.'
            return
        if visit.state == 'blocked':
            result['why'] = 'The site refused the visit.'
            return
        if visit.state != 'read':
            result['why'] = result['why'] or 'The page did not open.'
            return
        found = [listings.read(card['text'], card['link']) for card in visit.cards]
        likely = []
        for listing in found:
            if kind == 'phone':
                listing['why_likely'] = 'comes up for their phone number' if listings.name_fits(self.person, listing['name']) else ''
            else:
                listing['why_likely'] = listings.match(self.person, listing)
            listing['likely'] = bool(listing['why_likely'])
            if listing['likely']:
                likely.append(listing)
        result['listings'] = likely
        result['others'] = len(found) - len(likely)
        if found and not likely:
            result['outcome'] = 'others'
            result['why'] = ('Lists the number under a name that is not theirs.' if kind == 'phone' else
                             'Lists people with the same name, none showing their city, phone number or ZIP code.')
        elif not found and broker.says_not_found(visit.status, visit.title, visit.text):
            result['outcome'] = 'not_listed'
            result['why'] = 'The site said it found nobody.'
        elif not found:
            result['why'] = 'The page showed no listings and did not say it found nobody.'

    def _open_listing(self, broker, kind, listing):
        """The first likely listing on each page is opened too, for the street addresses a results page leaves out."""
        opened = [item for result in self.record['results'] for item in result['listings'] if item.get('detail', {}).get('url') == listing['link']]
        if opened:
            listing['detail'], more = opened[0]['detail'], opened[0]
        elif self.details_left <= 0 or not listing['link'].startswith('https://'):
            return
        else:
            self.details_left -= 1
            visit = self.session.visit(listing['link'], site=broker.name, pattern='')
            detail = {'url': listing['link'], 'final_url': visit.final_url, 'at': _now().isoformat(), 'status': visit.status, 'state': visit.state}
            detail.update(self._write(broker.key + '-' + kind + '-listing', visit))
            listing['detail'] = detail
            if visit.state != 'read':
                return
            more = listings.read_detail(visit.text)
        for field in ('addresses', 'phones', 'other_names'):
            for item in more[field]:
                if item.casefold() not in (have.casefold() for have in listing[field]) and item.casefold() != listing['name'].casefold():
                    listing[field].append(item)
        listing['why_likely'] = listings.match(self.person, listing) or listing['why_likely']

    def line(self, result):
        if result['outcome'] == 'listed':
            count = len(result['listings'])
            return 'listed (' + ('1 listing that looks' if count == 1 else str(count) + ' listings that look') + ' like ' + self.person['name'].split()[0] + ').'
        if result['outcome'] == 'not_listed':
            return 'not listed.'
        if result['outcome'] == 'others':
            return 'only other people. ' + result['why']
        return 'could not tell. ' + result['why']

    def finish(self):
        if self.session:
            self.session.close()
            self.session = None
        self.record.update(state='done', finished=_now().isoformat())
        self.save()
        removals.after_search(self.person, self.record)
        found = summary(self.record)
        jobs.note('Listed on ' + str(len(found['listed'])) + ' sites, not listed on ' + str(len(found['not_listed'])) +
                  ', could not tell on ' + str(len(found['unclear'])) + '.')
