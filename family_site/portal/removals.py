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
from urllib.parse import urlparse

from family import contacts, household, ps_config, ps_install, ps_run, ps_state, report
from family.errors import HouseholdError

from . import brokers, chips, companies, hh, jobs
from .plain import day_words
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
# The letters tool lists some of these sites under the company that runs them, so a letter to that company counts for the
# site: Whitepages is "Whitepages, Inc", TruePeopleSearch is "Free Data Services, LLC", and FastPeopleSearch,
# SearchPeopleFree, FastBackgroundCheck and USPhonebook are all "Mississippi Tornado Alley, LLC".
# FastBackgroundCheck and Radaris are in neither tool's form sites, so, unless a letter went out, a member fills in their own opt-out page.
OPERATOR_MTA = 'Mississippi Tornado Alley, LLC'
SITES = {site.key: site for site in [
    Site('fastpeoplesearch', 'https://www.fastpeoplesearch.com/optout', 'FastPeopleSearch', aliases=(OPERATOR_MTA,)),
    Site('truepeoplesearch', 'https://www.truepeoplesearch.com/removal', 'TruePeopleSearch', aliases=('Free Data Services, LLC',)),
    Site('spokeo', 'https://www.spokeo.com/optout', 'Spokeo'),
    Site('whitepages', 'https://www.whitepages.com/suppression-requests', 'WhitePages', aliases=('Whitepages',)),
    Site('searchpeoplefree', 'https://www.searchpeoplefree.com/opt-out', 'SearchPeopleFree', aliases=(OPERATOR_MTA,)),
    Site('fastbackgroundcheck', 'https://www.fastbackgroundcheck.com/optout', aliases=(OPERATOR_MTA,)),
    Site('usphonebook', 'https://www.usphonebook.com/removal', 'USPhonebook', aliases=(OPERATOR_MTA,)),
    Site('radaris', 'https://radaris.com/control-privacy'),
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
    """The day the people-search pass last filled in this site's form for this person, or None."""
    stamp = _pass_stamp(person, site)
    return stamp.date() if stamp else None


def _pass_stamp(person, site):
    """The moment the people-search pass last filled in this site's form for this person, or None.

    Read from the tool's state file in this person's own folder (family/ps_state.py)."""
    if not site.pass_name:
        return None
    state = ps_state.state_of(person)
    stamp = ps_state.by_site('optOuts', state.get('optOuts')).get(site.pass_name, {}).get('lastSuccess')
    try:
        return datetime.fromisoformat(stamp.replace('Z', '+00:00')) if stamp else None
    except ValueError:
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
    """Each site's strongest answer in one search, with the first likely listing's link: {key: (outcome, link, why)}.

    A page that could not be read ranks above one that showed only other people, so one unclear page keeps a site from
    being judged gone."""
    rank = {outcome: number for number, outcome in enumerate(('listed', 'unclear', 'others', 'not_listed'))}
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
        row.detail = 'Sent again on ' + day_words(today_) + ' because the listing was still shown.'


def after_search(person, record):
    """Take what one finished search showed: new listings become rows, and every row the search covered is judged.

    A row whose recheck is due is judged for the removal sent; a row still waiting for its removal (found, still
    listed and waiting for the form, or needing a person) is marked gone when the site shows nobody. Any finished
    search counts as a recheck for the sites it covers, so a person who searches by hand after the thirty days is not
    searched again. Removals sent again go out after the rows are saved, outside the lock, since mail and the pass are slow."""
    if record.get('state') != 'done':
        return
    now = today()
    again = []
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
                if _judge(row, outcome, link, why, record, now):
                    again.append(row)
            elif (waiting(row) or row.state == Removal.NEEDS_PERSON) and outcome in ('others', 'not_listed'):
                _gone(row, outcome, record, now)
            elif outcome == 'listed' and link:
                row.listing_url = link
            row.save()
    for row in again:
        _send_again(person, row.pk, now)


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


def _gone(row, outcome, record, now):
    row.state, row.gone_on, row.gone_search, row.recheck_on, row.tried_on = Removal.GONE, now, record['id'], None, None
    row.detail = ('The site shows only other people with the same name.' if outcome == 'others' else 'The site found nobody.')


def _judge(row, outcome, link, why, record, now):
    """Judge a row whose recheck is due. True when its removal is to go out again."""
    if outcome == 'unclear':
        row.tried_on = now
        row.detail = 'The recheck on ' + day_words(now) + ' could not tell: ' + (why or 'the site did not answer') + ' It tries again.'
    elif outcome == 'listed':
        row.listing_url = link or row.listing_url
        return _still_listed(row, now)
    else:
        _gone(row, outcome, record, now)
    return False


def _still_listed(row, now):
    """Mark a listing the recheck still saw. True when its removal is to go out again by its own route."""
    row.state = Removal.STILL
    if row.sends - 1 >= MAX_RESENDS:
        _flag(row, 'Still shown on ' + day_words(now) + ', after the removal went out ' + str(row.sends) + ' times. It needs a person.')
        return False
    if row.route == Removal.FORM:
        row.recheck_on = None  # waits for the member to fill the form in again; the next recheck starts when they record it
        row.detail = 'Still shown on ' + day_words(now) + '. Fill in the site\'s form again and record it.'
        return False
    row.tried_on = now
    row.detail = 'Still shown on ' + day_words(now) + '. Its removal is being sent again.'
    return True


def _send_again(person, row_id, now):
    row = Removal.objects.get(pk=row_id)
    site = SITES[row.site_key]
    problem, flagged = '', False
    try:
        _resend(person, site, row)
    except CannotResend as stop:
        problem, flagged = str(stop), True
    except Exception as stop:
        # Mail and the pass fail for reasons of their own (a wrong password, a stopped browser); the row stays due and tries again tomorrow.
        problem = 'Still shown on ' + day_words(now) + ', and the removal could not be sent again: ' + str(stop)[:200]
    with _ONE_AT_A_TIME:
        row = Removal.objects.get(pk=row_id)
        if flagged:
            _flag(row, problem)
        elif problem:
            row.detail = problem
        else:
            _sent(row, now, now)
        row.save()


def _flag(row, why):
    row.state, row.recheck_on, row.detail = Removal.NEEDS_PERSON, None, why


def _resend(person, site, row):
    if row.route == Removal.LETTER:
        _resend_letter(person, site, row)
    else:
        _resend_pass(person, site)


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


def _resend_pass(person, site):
    """Run the pass for this one site and this one person, in their own folder.

    A removal counts as sent only when the tool's own record of this person's form moved forward: a clean exit alone
    does not say it filled this person's form in."""
    before = _pass_stamp(person, site)
    info = ps_install.require()
    data = household.load()[0]
    ps_state.split(data)
    passphrase, _people = ps_config.prepare(data, only=person['slug'])
    env = ps_config.run_env(passphrase, ps_install.person_home(person['slug']))
    done = ps_run.aidr(info['node'], env, ['run', '--only', site.pass_name, '--no-capsolver'])
    if done != 0:
        raise HouseholdError('The people-search pass stopped before it finished ' + site.name + '.')
    after = _pass_stamp(person, site)
    if after is None or (before is not None and after <= before):
        raise HouseholdError('The people-search pass finished, but it did not record a removal sent to ' + site.name + ' for this person.')


def start_pass_send(user, person, row_id):
    """The pass sends a removal that has not gone out yet, now, as a job on the site like a search: a member's button on a pass listing."""
    with _ONE_AT_A_TIME:
        row = _row(person, row_id)
        if row.route != Removal.PASS or not waiting(row):
            raise HouseholdError('That listing is not waiting for the people-search pass.')
        if not ps_install.is_installed():
            raise HouseholdError('The people-search pass is not installed on this computer, so it cannot send this removal. Nothing was changed.')
    site = SITES[row.site_key]
    return jobs.start('removal_pass', person['slug'], [('Running the people-search pass for ' + site.name, lambda: _pass_send(person, row_id))], user, quiet=True)


def _pass_send(person, row_id):
    site = SITES[_row(person, row_id).site_key]
    _resend_pass(person, site)
    with _ONE_AT_A_TIME:
        row = _row(person, row_id)
        if waiting(row):
            _sent(row, today(), today())
            row.save()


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
    """Take what the tools recorded since the row was found: a letter sent later, or a form the pass filled in, starts the 30 days."""
    with _ONE_AT_A_TIME:
        for row in Removal.objects.filter(person_slug=person['slug'], state=Removal.FOUND):
            site = SITES[row.site_key]
            route, day = route_for(person, site)
            if day:
                row.route = route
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


def _origin(address):
    parts = urlparse(address)
    return parts.scheme + '://' + parts.netloc


def rows(person):
    """What the person's page shows for each listing: its chip, dated sentence, route and what happens next."""
    refresh(person)
    first = hh.first_name(person['name'])
    shown = []
    for row in Removal.objects.filter(person_slug=person['slug']):
        site = SITES[row.site_key]
        chip = chips.chip(chips.listing_chip(row.state))
        shown.append({'row': row, 'site': site, 'route': route_words(row), 'state': STATE_WORDS[row.state], 'snapshot': snapshot(row),
                      'chip': chip, 'when': chips.listing_due(row, chip['key']), 'sentence': chips.listing_sentence(row, first),
                      'company': companies.card(row.site_name, website=_origin(site.optout), optout=site.optout),
                      'tries': str(row.sends) + ' of ' + str(MAX_RESENDS + 1) if row.sends and row.state in (Removal.SENT, Removal.STILL) else '',
                      'waiting_form': row.route == Removal.FORM and waiting(row),
                      'waiting_pass': row.route == Removal.PASS and waiting(row),
                      'due': row in due(person['slug'])})
    return shown


def pass_note():
    """What is true about the pass sending a waiting removal: not installed, not yet run by hand, or ready."""
    if not ps_install.is_installed():
        return 'not_installed'
    if not ps_run.load_results().get('first_run_on'):
        return 'first_run'
    return 'ready'


def start_recheck(user, person, untried_only=False):
    """Search again the sites whose thirty days are up. Returns the job, or None when none is due.

    Each site is marked tried today as the search starts, so a search that stops, or a removal that fails to go out,
    is tried again tomorrow, not within the hour. The unattended check leaves out sites already tried today."""
    from . import searches
    now = today()
    with _ONE_AT_A_TIME:
        chosen = [row for row in due(person['slug']) if not (untried_only and row.tried_on == now)]
        for row in chosen:
            row.tried_on = now
            row.save(update_fields=['tried_on'])
    if not chosen:
        return None
    search = searches.Search(person, started_by='the thirty-day recheck', only=[row.site_key for row in chosen], purpose='recheck')
    return jobs.start('broker_search', person['slug'], search.steps(), user, quiet=True)


def run_due():
    """The unattended check: the first person with sites due gets one recheck, a site tried at most once a day. Returns the jobs."""
    from .models import Job
    started = []
    if Job.objects.filter(kind='broker_search', state='running').exists():
        return started
    data = household.load()[0]
    for person in data['people']:
        if not household.may_act(person):
            continue
        job = start_recheck(None, dict(person, alone=hh.runs_alone(person)), untried_only=True)
        if job:
            started.append(job)
            break  # one Chrome window at a time
    return started


def loop(every=CHECK_EVERY_SECONDS, stop=None):
    """The site's own clock: look for sites due for their recheck until `stop` is set, Runs in a thread of the served site."""
    stop = stop or threading.Event()
    while not stop.wait(every):
        try:
            run_due()
        except Exception as problem:  # a failed look must not end the clock; the next hour tries again
            print('The thirty-day recheck failed: ' + type(problem).__name__ + ' ' + str(problem)[:200], flush=True)


def start_loop():
    # 0 turns the clock off, as the simulation does so its walk-through presses the button itself.
    every = int(os.environ.get('FAMILY_RECHECK_EVERY') or CHECK_EVERY_SECONDS)
    if every > 0:
        threading.Thread(target=loop, args=(every,), daemon=True).start()

