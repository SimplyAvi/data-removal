"""Stop and delete: a member ends every request for their household and its records are removed.

What goes: the household's people in household.json and their folders (signed forms, saved pages, mail settings),
their search pictures and printed forms, their stored results, every row the site keeps about them (listings,
removals, contacts, runs, approvals, activity), the accounts that only belong to this household (helpers and viewers
who see nobody else), and the member's own account. The combined printed forms and the quarterly reports cover every
household, so they are written again without the deleted people. A request already mailed to a company cannot be called back.

The order is the safe one for a retry: database rows first, in one transaction, then the household record, then files
(each failure is reported, never fatal), and the accounts last, so a person who hit a problem can still sign in and press
the button again.
"""

import json
import shutil
from datetime import date, timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from family import form as family_form, household, paths, ps_run, report, upstream
from family.errors import HouseholdError

from . import accounts, hh, policy, security
from .models import Activity, Approval, Contact, HelperRequest, Job, PhoneLink, Profile, Removal, ViewAccess

User = get_user_model()
# A run that still reads "running" after this long was cut short by a restart and no longer holds anything.
STALE_RUN = timedelta(hours=1)


def household_people(data, user):
    head = policy.own_household(user)
    return [person for person in data['people'] if head and policy.head_of(data, person) == head]


def running(slugs):
    return Job.objects.filter(person_slug__in=slugs, state='running', created__gte=timezone.now() - STALE_RUN).exists()


def counts(user):
    """What the page lists before the person presses the button, as counts: no names."""
    data = household.load()[0]
    people = household_people(data, user)
    slugs = [person['slug'] for person in people]
    return {
        'people': len(people), 'removals': Removal.objects.filter(person_slug__in=slugs).count(),
        'contacts': Contact.objects.filter(person_slug__in=slugs).count(),
        'helpers': Profile.objects.filter(helps=user).count(), 'viewers': len(_only_here_viewers(slugs)),
        'running': running(slugs)}


def _only_here_viewers(slugs):
    """Viewer accounts whose every view is a person in this household. A viewer who sees someone else keeps that access."""
    mine = set(slugs)
    found = []
    for user in User.objects.filter(views__person_slug__in=slugs, profile__role=Profile.VIEWER).distinct():
        held = set(ViewAccess.objects.filter(user=user).values_list('person_slug', flat=True))
        if held <= mine:
            found.append(user)
    return found


def _inside(folder, root):
    folder = Path(folder)
    return folder.is_dir() and not folder.is_symlink() and root in folder.resolve().parents


def _forget_mailbox(person):
    """Take the saved mail settings, and the Keychain password they point at, away. Returns a sentence when the password stays."""
    from fuck_data_brokers import errors, mailsettings
    try:
        with upstream.in_folder(person['home']):
            mailsettings.save(None)
    except errors.Oops as problem:
        return str(problem)
    return ''


def _delete_records(user, slugs, head):
    """Every database row about the household, in one transaction. The accounts stay until the files are gone."""
    with transaction.atomic():
        Removal.objects.filter(person_slug__in=slugs).delete()
        Contact.objects.filter(person_slug__in=slugs).delete()
        Job.objects.filter(person_slug__in=slugs).delete()
        Approval.objects.filter(person_slug__in=slugs).delete()
        PhoneLink.objects.filter(person_slug__in=slugs).delete()
        HelperRequest.objects.filter(member=user).delete()
        ViewAccess.objects.filter(person_slug__in=slugs).delete()
        Activity.objects.filter(person_slug__in=slugs).delete()
        # A member with no details yet has no household, and an empty slug would match every site-wide line.
        if head:
            Activity.objects.filter(household=head).delete()
        # The sign-up line sits outside any household and carries the address, so it goes with the account.
        Activity.objects.filter(kind='joined', actor_email=user.email).delete()


def _delete_files(people, root):
    """Remove each person's folders and rewrite the files that cover every household. Returns what could not be removed."""
    notes = []
    for person in people:
        if person.get('home') and (Path(person['home']) / 'mail.json').is_file():
            notes.append(_forget_mailbox(person))
    for person in people:
        slug = person['slug']
        targets = [Path(person['home'])] if person.get('home') and _inside(person['home'], root / 'people') else []
        targets += [root / 'broker-search' / slug, root / 'forms' / (slug + '.html')]
        for target in targets:
            try:
                if target.is_symlink():
                    continue
                if target.is_dir():
                    shutil.rmtree(target)
                elif target.is_file():
                    target.unlink()
            except OSError as problem:
                notes.append('Could not remove ' + target.name + ' (' + str(problem)[:80] + ').')
    # Results go before the shared files so that a failure while rewriting those cannot leave them naming deleted people.
    try:
        _forget_results(people, root)
    except Exception as problem:
        notes.append('The saved people-search results could not be cleaned (' + str(problem)[:80] + ').')
    notes += _rewrite_shared_files(root) if people else []
    return notes


def _rewrite_shared_files(root):
    """Write the files that cover every household again without the deleted people. Each failure becomes a note.

    The caller skips this for a household with nobody in it: no file names it, and rewriting would replace every
    household's past quarters with today's numbers.
    """
    notes = []
    data = household.load()[0]
    combined = root / 'forms' / 'all.html'
    try:
        if combined.is_file() and not combined.is_symlink():
            if data['people']:
                family_form.write_all(data)
            else:
                combined.unlink()
    except Exception as problem:
        notes.append('The combined forms could not be rewritten (' + str(problem)[:80] + ').')
    folder = root / 'reports'
    for file in sorted(folder.glob('*.html')) if folder.is_dir() else []:
        # A report written before a rename names the old name, and escaping changes some names, so none is matched by text.
        try:
            if file.is_symlink():
                continue
            if not data['people']:
                file.unlink()
                continue
            year, number = file.stem.split('-Q')
            report.write(data, date(int(year), 3 * (int(number) - 1) + 1, 1))
        except Exception as problem:
            notes.append('The report ' + file.name + ' could not be rewritten (' + str(problem)[:80] + ').')
    return notes


def stop_and_delete(user):
    """Delete the member's household and account. Returns the sentences about anything that could not be removed."""
    root = paths.data_root().resolve()
    with hh.session() as data:
        people = [dict(person) for person in household_people(data, user)]
    slugs = [person['slug'] for person in people]
    viewers = _only_here_viewers(slugs)
    _delete_records(user, slugs, policy.own_household(user))
    with hh.session() as data:
        # A relative added between the two sessions is still this member's household and goes too.
        late = [dict(person) for person in household_people(data, user) if person['slug'] not in slugs]
        gone = set(slugs) | {person['slug'] for person in late}
        data['people'] = [person for person in data['people'] if person['slug'] not in gone]
    people += late
    notes = _delete_files(people, root)
    for viewer in viewers:
        security.end_sessions(viewer)
        viewer.delete()
    # The people are gone from the record, so accounts.remove has no household left to pause.
    accounts.remove(user)
    Activity.objects.create(kind='stopped', detail='A household stopped and deleted its records')
    return [note for note in notes if note]


def _forget_results(people, root):
    """Remove the deleted people from two files: results.json and the tool's state.json.

    In results.json, the entry for each deleted slug under 'people' and any 'Broker|First Last' or 'Broker|slug' key.
    In state.json, the same name or slug keys in 'scans' and 'optOuts'; its other sections are kept. A bare broker key
    belongs to the first person of a run, so it goes only when nobody is left in the household record. The tool's journals
    and encrypted config are not touched here.
    """
    slugs = {person['slug'] for person in people}
    labels = set()
    for person in people:
        try:
            labels.add(ps_run.label(person))
        except HouseholdError:
            continue
    nobody_left = not household.load()[0]['people']

    def theirs(key):
        if '|' not in key:
            return nobody_left
        who = key.split('|', 1)[1]
        return who in labels or who in slugs

    results = ps_run.load_results()
    kept = {key: value for key, value in results.items() if not theirs(key) and key != 'people'}
    if isinstance(results.get('people'), dict):
        kept['people'] = {slug: value for slug, value in results['people'].items() if slug not in slugs}
    if kept != results:
        ps_run.save_results(kept)
    state_file = root / 'people-search' / 'home' / 'state.json'
    state = ps_run.read_json(state_file)
    changed = False
    for section in ('scans', 'optOuts'):
        if isinstance(state.get(section), dict):
            left = {key: value for key, value in state[section].items() if not theirs(key)}
            changed = changed or len(left) != len(state[section])
            state[section] = left
    if changed:
        paths.private_file(state_file, json.dumps(state, indent=2) + '\n')
