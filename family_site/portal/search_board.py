"""The broker search's job page as a board: each people-search site once, in the order it is searched, with
what its name and phone searches showed so far.

The job's step labels say which sites the search visits and which one it is on; the search's saved record
(searches.py) says what each visit showed. A site that asks the person to confirm they are a person shows
as Needs you until the job's log says the check was answered or ran out.
"""

import json

from . import searches

KINDS = ((' by name', 'name'), (' by phone number', 'phone'))
ENDING = {kind: ending for ending, kind in KINDS}
# Chip class and words for each state of a site's tile. The four answers match the search page's own words.
CHIPS = {
    'listed': ('brand', 'Listed'),
    'others': ('idle', 'Same name, not them'),
    'not_listed': ('ok', 'Not listed'),
    'unclear': ('idle', 'Could not tell'),
    'now': ('acc', 'Checking now'),
    'needs': ('warn', 'Needs you'),
    'later': ('idle', 'Not yet'),
    'skipped': ('idle', 'Not searched'),
}
CHECK = ' asks you to confirm you are a person'


def _site_and_kind(label):
    for ending, kind in KINDS:
        if label.endswith(ending):
            return label[:-len(ending)], kind
    return None, None


def _record(job):
    return next((record for record in searches.all_for(job.person_slug) if record.get('job') == job.pk), None)


def _check_waiting(job, site):
    """True while the current step's site has asked for a person check that is neither answered nor run out."""
    after = ('\n' + job.log).rsplit('\nStep ', 1)[-1].splitlines()[1:]
    asked = [number for number, line in enumerate(after) if line.startswith(site + CHECK)]
    return bool(asked) and not any(line.startswith((site + ':', site + ' still')) for line in after[asked[-1] + 1:])


def _check_line(job, site):
    return next((line for line in reversed(job.log.splitlines()) if line.startswith(site + CHECK)), '')


# How browse.py ends a person check, after the site's name. Its other lines about a site say what the search found.
CHECK_ENDS = (': thank you, the check was answered.', ' still refused the visit.', ': nobody answered the check in time')


def _check_end(job, site):
    """How the site's person check ended, in browse.py's own words without the site's name, or '' when it asked none."""
    for line in reversed(job.log.splitlines()):
        if any(line.startswith(site + end) for end in CHECK_ENDS):
            rest = line[len(site):].lstrip(': ')
            return rest[:1].upper() + rest[1:]
    return ''


def _said(result):
    """What one search of a site showed, in a few words."""
    outcome = result['outcome']
    if outcome == 'listed':
        count = len(result['listings'])
        return '1 listing' if count == 1 else str(count) + ' listings'
    if outcome == 'not_listed':
        return 'not listed'
    if outcome == 'others':
        return 'the number under another name' if result['kind'] == 'phone' else 'only other people with the name'
    why = (result.get('why') or 'could not tell').rstrip('.')
    return why[:1].lower() + why[1:]


def board(job):
    """The sites, the counts and any site waiting for a person check, for a broker search job."""
    try:
        labels = json.loads(job.step_labels or '[]')
    except ValueError:
        labels = []
    record = _record(job)
    results = record.get('results', []) if record else []
    running = job.state == 'running'
    current = labels[job.step - 1] if running and 0 < job.step <= len(labels) else ''
    current_site = _site_and_kind(current)[0]
    rank = {outcome: number for number, outcome in enumerate(searches.OUTCOMES)}

    sites, order = {}, []
    for label in labels:
        site, kind = _site_and_kind(label)
        if site is None:
            continue
        if site not in sites:
            sites[site] = {'name': site, 'initial': site[:1], 'searches': {}, 'done': {}, 'at': ''}
            order.append(site)
        sites[site]['searches'][kind] = None
    for result in results:
        site = sites.get(result['broker_name'])
        if site is not None and result['kind'] in site['searches']:
            site['searches'][result['kind']] = result
            site['at'] = max(site['at'], result.get('at') or '')

    needs = None
    shown = []
    for name in order:
        site = sites[name]
        found = [result for result in site['searches'].values() if result]
        if running and name == current_site:
            state = 'needs' if _check_waiting(job, name) else 'now'
        elif found:
            state = min((result['outcome'] for result in found), key=rank.get)
        else:
            state = 'later' if running else 'skipped'
        if state == 'needs':
            needs = {'site': name, 'line': _check_line(job, name)}
        lines = []
        for kind, label in (('name', 'By name'), ('phone', 'By phone')):
            if kind not in site['searches']:
                continue
            result = site['searches'][kind]
            if result:
                lines.append({'label': label, 'said': _said(result)})
            elif running and name == current_site and current.endswith(ENDING[kind]):
                lines.append({'label': label, 'said': 'waiting for your check in Chrome' if state == 'needs' else 'checking now'})
            elif running:
                lines.append({'label': label, 'said': 'later in this search'})
            else:
                lines.append({'label': label, 'said': 'not searched'})
        chip, words = CHIPS[state]
        checked = all(site['searches'].values())
        shown.append({'name': name, 'initial': site['initial'], 'state': state, 'chip': chip, 'chip_words': words,
                      'lines': lines, 'checked': checked, 'at': site['at'], 'check': '' if state == 'needs' else _check_end(job, name)})

    found = searches.summary(record) if record else {outcome: [] for outcome in searches.OUTCOMES}
    total = len(shown)
    checked = sum(1 for site in shown if site['checked'])
    counts = {outcome: len(found[outcome]) for outcome in searches.OUTCOMES}
    return {
        'record': record, 'sites': shown, 'needs': needs, 'total': total, 'checked': checked, 'counts': counts,
        'answered': sum(counts.values()),
        # Opening Chrome and saving what was found are steps too, and saving can take a while after the last site,
        # so the page names them instead of saying it is still searching.
        'doing': current if running and current and current_site is None else '',
        'listed_percent': round(100 * counts['listed'] / total) if total else 0,
        'checked_percent': round(100 * checked / total) if total else 0,
        'unclear_names': found['unclear'],
    }
