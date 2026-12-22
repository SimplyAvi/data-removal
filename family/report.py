"""One local HTML page per quarter. Reading it does not draft or send anything.

Complaint rows use the same test as the letters tool’s chase command, and then
stop. Calling chase itself would write reminders.
"""

import html
import json
from datetime import date
from pathlib import Path

from . import checklist, paths, ps_run

WAITING = {'sent', 'acknowledged', 'answered'}
SETTLED = {'done', 'no_record', 'suppressed'}


def quarter(day=None):
    day = day or date.today()
    return day.year, (day.month - 1) // 3 + 1


def outcomes(state):
    requests = list((state.get('requests') or {}).values())
    forms = 0
    for request in requests:
        if request.get('state') == 'form' or (request.get('state') == 'draft' and request.get('via') == 'form'):
            forms += 1
    return {
        'sent': sum(1 for request in requests if request.get('sent_at')),
        'said_deleted': sum(1 for request in requests if request.get('state') == 'done'),
        'no_record': sum(1 for request in requests if request.get('state') == 'no_record'),
        'refused': sum(1 for request in requests if request.get('state') == 'refused'),
        'id_demanded': sum(1 for request in requests if request.get('state') == 'id_wall'),
        'waiting': sum(1 for request in requests if request.get('state') in WAITING),
        'forms_waiting': forms,
    }


def complaint_routes(state):
    if not state.get('requests'):
        return []
    from fuck_data_brokers import clock, laws, regions, tracker
    now = clock.now()
    skipped = set(state.get('skip') or [])
    queued = {item['ref'] for item in state.get('mail') or [] if isinstance(item, dict) and item.get('ref')}
    routes = []
    brokers = state.get('brokers') or {}
    for request in state['requests'].values():
        key = request.get('broker')
        if not key or key in skipped or key not in brokers:
            continue
        try:
            if not regions.allowed(state, request):
                continue
        except (KeyError, TypeError):
            continue
        broker = brokers.get(key) or {}
        if broker.get('left_out'):
            continue
        waiting = request.get('state') in WAITING or (
            request.get('state') == 'suppressed' and not tracker.opt_out_settles(request))
        if waiting and request.get('due_at') and request['due_at'] < now and not request.get('reminded'):
            continue
        if request.get('ref') in queued:
            continue
        pair = laws.REGULATOR.get(request.get('law'))
        if not pair or not pair[0]:
            continue
        answers = request.get('answers') or []
        why = ''
        if 'final_notice' in answers and request.get('notice_due', 0) < now and request.get('state') not in SETTLED:
            why = 'refused twice and ignored the final notice'
        elif waiting and request.get('reminded') and request['reminded'] + tracker.SILENCE_DAYS * clock.DAY < now:
            why = ('never answered' if request.get('state') == 'sent' else 'did not carry it out') + ', even after a reminder'
        elif request.get('state') == 'id_wall':
            why = tracker.WALL_WHY
        if why:
            routes.append({'broker': broker.get('name') or key, 'why': why, 'regulator': pair[0], 'how': pair[1]})
    return routes


def load_state(person):
    file = Path(person['home']) / 'state.json'
    if not file.is_file():
        return {}
    try:
        state = json.loads(file.read_text(encoding='utf-8'))
    except ValueError:
        return {}
    return state if isinstance(state, dict) else {}


def people_search_html(person):
    """The people-search results from the last pass, or nothing when that tool has not run."""
    saved = ps_run.load_results()
    counts = (saved.get('people') or {}).get(person.get('slug'))
    if not counts:
        return ''
    e = html.escape
    sites = counts.get('needs_sites') or []
    needs = ('\n<p>Needs you: ' + ', '.join(e(site) for site in sites)
             + '. Click any confirmation email, then run: python3 family.py people-search run</p>') if sites else ''
    return ('<h3>People-search sites</h3>\n<p>Last pass ' + e(str(saved.get('last_run_on', ''))) + '.</p>\n<table>\n'
            '<tr><th>Found</th><th>Submitted</th><th>Confirmed</th><th>Needs you</th></tr>\n<tr><td>'
            + str(counts.get('found', 0)) + '</td><td>' + str(counts.get('submitted', 0)) + '</td><td>'
            + str(counts.get('confirmed', 0)) + '</td><td>' + str(counts.get('needs_you', 0)) + '</td></tr>\n</table>'
            + needs)


def render(data, day=None):
    year, which = quarter(day)
    e = html.escape
    rows = []
    for person in data['people']:
        state = load_state(person)
        counts = outcomes(state)
        routes = complaint_routes(state) if state.get('profile') or state.get('requests') else []
        done, total = checklist.progress(person)
        route_html = ''.join(
            '<li>' + e(route['broker']) + ': ' + e(route['why']) + '. ' + e(route['regulator']) + '. ' + e(route['how']) + '</li>'
            for route in routes) or '<li>None ready.</li>'
        rows.append('''<section>
<h2>''' + e(person['name']) + '''</h2>
<p>''' + e(person.get('city', '')) + ''', ''' + e(person.get('state', '')) + '''. '''
+ ('Signed ' + e(person['signed_on']) if person.get('signed_on') else 'Form waiting') + '''.
Checklist: ''' + str(done) + ' of ' + str(total) + ''' free steps done.</p>
<table>
<tr><th>Sent</th><th>Said deleted</th><th>No record</th><th>Refused</th><th>ID demanded</th><th>Waiting</th><th>Forms waiting</th></tr>
<tr><td>''' + str(counts['sent']) + '''</td><td>''' + str(counts['said_deleted']) + '''</td><td>''' + str(counts['no_record'])
+ '''</td><td>''' + str(counts['refused']) + '''</td><td>''' + str(counts['id_demanded']) + '''</td><td>'''
+ str(counts['waiting']) + '''</td><td>''' + str(counts['forms_waiting']) + '''</td></tr>
</table>
''' + people_search_html(person) + '''
<h3>Complaint routes</h3>
<ul>''' + route_html + '''</ul>
</section>''')
    body = '\n'.join(rows) or '<p>No one is set up yet.</p>'
    return '''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Family removal report ''' + str(year) + ' Q' + str(which) + '''</title>
<style>
  body { font-family: Georgia, serif; color: #111; margin: 2rem; }
  table { border-collapse: collapse; width: 100%; margin: 0.6rem 0 1rem; }
  th, td { border: 1px solid #bbb; padding: 0.35rem 0.5rem; text-align: left; }
  h2 { margin-top: 1.6rem; }
</style>
</head>
<body>
<h1>Family removal report, ''' + str(year) + ' Q' + str(which) + '''</h1>
<p>Local page only. “Said deleted” means the broker said so. It is not proof the listing is gone.</p>
''' + body + '''
</body>
</html>
'''


def write(data, day=None):
    year, which = quarter(day)
    folder = paths.private_dir(paths.data_root() / 'reports')
    path = folder / (str(year) + '-Q' + str(which) + '.html')
    paths.private_file(path, render(data, day))
    return path
