"""From found to gone: a removal for every listing the broker search finds, and proof of how it ended.

Each site the search finds a person listed on gets one Removal row, with the way its removal goes out:

  letter  a letter the letters tool already sent to that company. Its date starts the clock.
  pass    the people-search pass fills in the site's form. Its record of a success starts the clock.
  form    neither tool reaches the site, so a member fills in the site's own opt-out form and records it as submitted,
          the way the forms page records a company's form.

Thirty days after a removal the site is searched again (searches.Search with only that site). A listing no longer
shown is gone, with the day and the search that proved it, whose pictures and page copies stay in the person's search
history. A listing still shown is sent again, at most twice, and then flagged as needing a person.
"""

import os
import threading
from datetime import date, datetime, timedelta

from family import contacts, household, paths, ps_config, ps_install, ps_run, report
from family.errors import HouseholdError

from . import brokers, hh, jobs
from .models import Removal

RECHECK_DAYS = 30
MAX_RESENDS = 2
# The unattended recheck looks at the household once an hour and tries a site once a day.
CHECK_EVERY_SECONDS = 3600


class Site:
    def __init__(self, key, optout, pass_name='', aliases=()):
        self.key, self.optout, self.pass_name, self.aliases = key, optout, pass_name, tuple(aliases)

    @property
    def name(self):
        return brokers.by_key(self.key).name


# pass_name is the site's name in the people-search tool 2.2.0 (family/ps_install.py), whose form sites the pass fills in.
# Whitepages is "Whitepages, Inc" in the letters tool's broker list, so it also answers to that.
# FastBackgroundCheck and Radaris are in neither tool's form sites, so a member fills in their own opt-out page.
SITES = {site.key: site for site in [
    Site('fastpeoplesearch', 'https://www.fastpeoplesearch.com/optout', 'FastPeopleSearch'),
    Site('truepeoplesearch', 'https://www.truepeoplesearch.com/removal', 'TruePeopleSearch'),
    Site('spokeo', 'https://www.spokeo.com/optout', 'Spokeo'),
    Site('whitepages', 'https://www.whitepages.com/suppression-requests', 'WhitePages', aliases=('Whitepages',)),
    Site('searchpeoplefree', 'https://www.searchpeoplefree.com/opt-out', 'SearchPeopleFree'),
    Site('fastbackgroundcheck', 'https://www.fastbackgroundcheck.com/optout'),
    Site('usphonebook', 'https://www.usphonebook.com/removal', 'USPhonebook'),
    Site('radaris', 'https://radaris.com/control/privacy'),
]}
# A letter in one of these states did not reach the company or was turned into a form, so it is no removal that went out.
NOT_SENT = {'draft', 'bounced', 'id_wall', 'form', 'form_blocked', 'form_followup'}
# One at a time: a recheck's finish and a member's button can both change the same row.
_ONE_AT_A_TIME = threading.RLock()


class CannotResend(Exception):
    """The removal cannot go out again by this route, so a person has to ask."""


def today():
    return date.fromisoformat(household.today())


def _day(stamp):
    return datetime.fromtimestamp(stamp).date()


def letter_request(person, site):
    """The letter already sent to this site's company for this person: {'day', 'email', 'broker'}, or None."""
    state = report.load_state(person)
    known = state.get('brokers') or {}
    key = next((found for found in (contacts.broker_key(name, known) for name in (site.name,) + site.aliases) if found), None)
    if not key:
        return None
    sent = [request for request in (state.get('requests') or {}).values()
            if isinstance(request, dict) and request.get('broker') == key and request.get('sent_at')
            and request.get('via') != 'form' and request.get('state') not in NOT_SENT]
    if not sent:
        return None
    first = min(sent, key=lambda request: request['sent_at'])
    return {'day': _day(first['sent_at']), 'email': known[key].get('email', ''), 'broker': known[key].get('name', site.name)}


def pass_sent_on(person, site):
    """The day the people-search pass last filled in this site's form for this person, or None.

    Read from the tool's own state file, where each entry is keyed by the site's name and, for all but the first
    person, by the person's name too (ps_run.owner)."""
    if not site.pass_name:
        return None
    state = ps_run.read_json(paths.data_root() / 'people-search' / 'home' / 'state.json')
    try:
        keys = [site.pass_name + '|' + ps_run.label(person)]
    except HouseholdError:
        return None
    runners = household.eligible(household.load()[0])
    if runners and runners[0]['slug'] == person['slug']:
        keys.append(site.pass_name)
    for key in keys:
        stamp = ((state.get('optOuts') or {}).get(key) or {}).get('lastSuccess')
        if stamp:
            try:
                return datetime.fromisoformat(stamp.replace('Z', '+00:00')).date()
            except ValueError:
                continue
    return None


def route_for(person, site):
    """(route, the day its removal already went out or None). A letter already sent comes first, since it is a removal done."""
    letter = letter_request(person, site)
    if letter:
        return Removal.LETTER, letter['day']
    if site.pass_name:
        return Removal.PASS, pass_sent_on(person, site)
    return Removal.FORM, None


def _best(record):
    """Each site's strongest answer in one search, with the first likely listing's link: {key: (outcome, link, why)}."""
    rank = {outcome: number for number, outcome in enumerate(('listed', 'others', 'unclear', 'not_listed'))}
    found = {}
    for result in record.get('results', []):
        link = next((item['link'] for item in result.get('listings', []) if item.get('link')), '')
        current = found.get(result['broker'])
        if current is None or rank[result['outcome']] < rank[current[0]]:
            found[result['broker']] = (result['outcome'], link, result.get('why', ''))
        elif result['outcome'] == current[0] == 'listed' and not current[1]:
            found[result['broker']] = (current[0], link, current[2])
    return found


def _sent(row, day, today_):
    row.sends += 1
    row.sent_on = day
    row.recheck_on = day + timedelta(days=RECHECK_DAYS)
    # A listing the last search still showed stays "still listed" until a search no longer shows it.
    row.state = Removal.STILL if row.state == Removal.STILL else Removal.SENT
    row.tried_on = None
    if row.sends == 1:
        row.detail = ''
    else:
        row.detail = 'Sent again on ' + today_.isoformat() + ' because the listing was still shown.'


def after_search(person, record):
    """Take what one finished search showed: new listings become rows, and rows whose recheck is due are judged.

    Any finished search counts as a recheck for the sites it covers, so a person who searches by hand after the
    thirty days is not searched again."""
    if record.get('state') != 'done':
        return
    now = today()
    with _ONE_AT_A_TIME:
        for key, (outcome, link, why) in _best(record).items():
            site = SITES.get(key)
            if site is None:
                continue
            row = Removal.objects.filter(person_slug=person['slug'], site_key=key).first()
            if outcome == 'listed' and (row is None or row.state == Removal.GONE):
                row = _open(person, site, record, link, row, now)
            elif row is None:
                continue
            else:
                row.last_search = record['id']
            if row.state in (Removal.SENT, Removal.STILL) and row.recheck_on and row.recheck_on <= now:
                _judge(person, site, row, outcome, link, why, record, now)
            elif outcome == 'listed' and link:
                row.listing_url = link
            row.save()


def _open(person, site, record, link, row, now):
    route, day = route_for(person, site)
    reopened = row is not None
    row = row or Removal(person_slug=person['slug'], site_key=site.key, site_name=site.name)
    row.route, row.state, row.found_on, row.found_search, row.last_search = route, Removal.FOUND, now, record['id'], record['id']
    row.listing_url, row.sends, row.sent_on, row.recheck_on, row.tried_on, row.gone_on, row.gone_search = link, 0, None, None, None, None, ''
    row.detail = 'Listed again after it was gone.' if reopened else ''
    if day:
        _sent(row, day, now)
        row.detail = ''
    return row


def _judge(person, site, row, outcome, link, why, record, now):
    if outcome == 'unclear':
        row.tried_on = now
        row.detail = 'The recheck on ' + now.isoformat() + ' could not tell: ' + (why or 'the site did not answer') + ' It tries again.'
    elif outcome == 'listed':
        row.listing_url = link or row.listing_url
        _still_listed(person, site, row, now)
    else:
        row.state, row.gone_on, row.gone_search, row.recheck_on, row.tried_on = Removal.GONE, now, record['id'], None, None
        row.detail = ('The site shows only other people with the same name.' if outcome == 'others' else 'The site found nobody.')


def _still_listed(person, site, row, now):
    row.state = Removal.STILL
    if row.sends - 1 >= MAX_RESENDS:
        _flag(row, 'Still shown on ' + now.isoformat() + ', after the removal went out ' + str(row.sends) + ' times. It needs a person.')
        return
    if row.route == Removal.FORM:
        row.recheck_on = None  # waits for the member to fill the form in again; the next recheck starts when they record it
        row.detail = 'Still shown on ' + now.isoformat() + '. Fill in the site\'s form again and record it.'
        return
    try:
        _resend(person, site, row)
    except CannotResend as problem:
        _flag(row, str(problem))
    except Exception as problem:
        # Mail and the pass fail for reasons of their own (a wrong password, a stopped browser); the row stays due and tries again.
        row.detail = 'Still shown on ' + now.isoformat() + ', and the removal could not be sent again: ' + str(problem)[:200]
    else:
        _sent(row, now, now)


def _flag(row, why):
    row.state, row.recheck_on, row.detail = Removal.NEEDS_PERSON, None, why


def _resend(person, site, row):
    if row.route == Removal.LETTER:
        _resend_letter(person, site, row)
    else:
        _resend_pass(site)


def _resend_letter(person, site, row):
    from . import mail, stopsend
    letter = letter_request(person, site)
    if not letter or not letter['email']:
        raise CannotResend((site.name + ' has no email address to write to again. A person has to ask them, on their website or by post.'))
    sender = stopsend._sender_slug(person)
    first = person['name']
    body = '\n'.join([
        'Hello,', '',
        'On ' + (row.sent_on.isoformat() if row.sent_on else 'an earlier day') + ' I asked ' + letter['broker'] + ' to remove the personal information of ' + first +
        ' from its website and records. The listing is still shown on ' + today().isoformat() + ':', row.listing_url or site.name, '',
        'Please remove it now and tell me when it is done.', '',
        'Name: ' + first, 'Place: ' + person['city'] + ', ' + person['state'], '',
        stopsend._permission_sentence(person)]).rstrip() + '\n'
    mail.send_as(sender, letter['email'], 'Removal request again: listing for ' + first, body)


def _resend_pass(site):
    """Run the pass for this one site. The tool takes no person, so it runs the site for everyone in the household's config;
    each person's earlier removals there are asked again, which a site takes as the same request."""
    info = ps_install.require()
    passphrase, _people = ps_config.prepare(household.load()[0])
    done = ps_run.aidr(info['node'], ps_config.run_env(passphrase), ['run', '--only', site.pass_name, '--no-capsolver'])
    if done != 0:
        raise HouseholdError('The people-search pass stopped before it finished ' + site.name + '.')


def send_through_pass(person, row_id):
    """The pass sends a removal that has not gone out yet, now, from the site: a member's button on a pass listing."""
    with _ONE_AT_A_TIME:
        row = _row(person, row_id)
        if row.route != Removal.PASS or not waiting(row):
            raise HouseholdError('That listing is not waiting for the people-search pass.')
        _resend_pass(SITES[row.site_key])
        _sent(row, today(), today())
        row.save()
        return row


def record_submitted(person, row_id):
    """A member filled in the site's own form and says so: the removal went out today and the site is searched again in 30 days."""
    with _ONE_AT_A_TIME:
        row = _row(person, row_id)
        if row.route != Removal.FORM or not waiting(row):
            raise HouseholdError('That listing is not waiting for its form. Nothing was changed.')
        _sent(row, today(), today())
        row.save()
        return row


def waiting(row):
    """A removal that still has to go out: a listing just found, or one a recheck found still shown that no one has sent again."""
    return row.state == Removal.FOUND or row.state == Removal.STILL and row.recheck_on is None


def _row(person, row_id):
    row = Removal.objects.filter(pk=row_id, person_slug=person['slug']).first()
    if row is None:
        raise HouseholdError('That listing is not on this person\'s page. Nothing was changed.')
    return row


def refresh(person):
    """Take the pass's own record of a form it filled in: a pass listing the pass has since sent starts its 30 days."""
    with _ONE_AT_A_TIME:
        for row in Removal.objects.filter(person_slug=person['slug'], route=Removal.PASS, state=Removal.FOUND):
            day = pass_sent_on(person, SITES[row.site_key])
            if day:
                _sent(row, day, today())
                row.detail = ''
                row.save()


def counts(slug):
    rows = Removal.objects.filter(person_slug=slug)
    states = [row.state for row in rows]
    return {'found': len(states), 'sent': sum(1 for row in rows if row.sends), 'gone': states.count(Removal.GONE),
            'still': sum(1 for state in states if state in (Removal.STILL, Removal.NEEDS_PERSON)),
            'needs_person': states.count(Removal.NEEDS_PERSON)}


def due(slug):
    now = today()
    return [row for row in Removal.objects.filter(person_slug=slug, state__in=[Removal.SENT, Removal.STILL], recheck_on__lte=now)]


STATE_WORDS = {
    Removal.FOUND: 'Found, removal not sent yet', Removal.SENT: 'Removal sent', Removal.GONE: 'Gone',
    Removal.STILL: 'Still listed', Removal.NEEDS_PERSON: 'Needs a person',
}


def route_words(row):
    return {Removal.LETTER: 'A letter already sent', Removal.PASS: 'The people-search pass\'s form',
            Removal.FORM: 'A form sheet, filled in by hand'}[row.route]


def snapshot(row):
    """The saved page of the search that no longer showed the listing: (search id, picture name, copy name), or None."""
    if not row.gone_search:
        return None
    from . import searches
    record = searches.load(row.person_slug, row.gone_search)
    result = next((item for item in (record or {}).get('results', []) if item['broker'] == row.site_key), None)
    return (row.gone_search, (result or {}).get('shot', ''), (result or {}).get('page', ''))


def rows(person):
    """What the person's page shows for each listing: its route, state, and what happens next."""
    refresh(person)
    shown = []
    for row in Removal.objects.filter(person_slug=person['slug']):
        site = SITES[row.site_key]
        shown.append({'row': row, 'site': site, 'route': route_words(row), 'state': STATE_WORDS[row.state], 'snapshot': snapshot(row),
                      'waiting_form': row.route == Removal.FORM and waiting(row),
                      'waiting_pass': row.route == Removal.PASS and waiting(row),
                      'due': row in due(person['slug'])})
    return shown


def start_recheck(user, person):
    """Search again the sites whose thirty days are up. Returns the job, or None when none is due."""
    from . import searches
    keys = [row.site_key for row in due(person['slug'])]
    if not keys:
        return None
    search = searches.Search(person, started_by='the thirty-day recheck', only=keys, purpose='recheck')
    return jobs.start('broker_search', person['slug'], search.steps(), user, quiet=True)


def run_due():
    """The unattended check: the first person with sites due gets one recheck, a site tried at most once a day. Returns the jobs."""
    from .models import Job
    started = []
    now = today()
    if Job.objects.filter(kind='broker_search', state='running').exists():
        return started
    data = household.load()[0]
    for person in data['people']:
        if not (person.get('role') == 'captain' or person.get('self') or person.get('signed_on')):
            continue
        if any(row.tried_on == now for row in due(person['slug'])):
            continue
        job = start_recheck(None, dict(person, alone=hh.runs_alone(person)))
        if job:
            started.append(job)
            break  # one Chrome window at a time
    return started


def loop(every=CHECK_EVERY_SECONDS):
    """The site's own clock: look for sites due for their recheck, forever. Runs in a thread of the served site."""
    import time
    while True:
        time.sleep(every)
        try:
            run_due()
        except Exception as problem:  # a failed look must not end the clock; the next hour tries again
            print('The thirty-day recheck failed: ' + type(problem).__name__ + ' ' + str(problem)[:200], flush=True)


def start_loop():
    # 0 turns the clock off, as the simulation does so its walk-through presses the button itself.
    every = int(os.environ.get('FAMILY_RECHECK_EVERY') or CHECK_EVERY_SECONDS)
    if every > 0:
        threading.Thread(target=loop, args=(every,), daemon=True).start()

