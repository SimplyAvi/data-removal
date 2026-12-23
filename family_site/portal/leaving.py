"""Stop and delete: a member ends every request for their household and its records are removed.

What goes: the household's people in household.json and their folders (signed forms, saved pages, mail settings),
their search pictures, printed forms and stored results, every row the site keeps about them (listings, removals,
contacts, runs, approvals, activity), the accounts that only belong to this household (helpers and viewers who see
nobody else), and the member's own account. A request already mailed to a company cannot be called back.
"""

import shutil
from pathlib import Path

from django.contrib.auth import get_user_model

from family import household, paths, ps_run
from family.errors import HouseholdError

from . import accounts, hh, mail, policy, security
from .models import Activity, Approval, Contact, HelperRequest, Job, PhoneLink, Profile, Removal, ViewAccess

User = get_user_model()


def household_people(data, user):
    head = policy.own_household(user)
    return [person for person in data['people'] if head and policy.head_of(data, person) == head]


def counts(user):
    """What the page lists before the person presses the button, as counts: no names."""
    data = household.load()[0]
    people = household_people(data, user)
    slugs = [person['slug'] for person in people]
    return {
        'people': len(people), 'removals': Removal.objects.filter(person_slug__in=slugs).count(),
        'contacts': Contact.objects.filter(person_slug__in=slugs).count(),
        'helpers': Profile.objects.filter(helps=user).count(), 'viewers': len(_only_here_viewers(slugs)),
        'running': Job.objects.filter(person_slug__in=slugs, state='running').exists()}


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
    import os

    from fuck_data_brokers import errors, mailsettings
    with mail._ENV_LOCK:
        previous = os.environ.get('FDB_HOME')
        os.environ['FDB_HOME'] = person['home']
        try:
            mailsettings.save(None)
        except errors.Oops as problem:
            return str(problem)
        finally:
            if previous is None:
                os.environ.pop('FDB_HOME', None)
            else:
                os.environ['FDB_HOME'] = previous
    return ''


def stop_and_delete(user):
    """Delete the member's household and account. Returns the sentences about anything that could not be removed."""
    root = paths.data_root().resolve()
    notes = []
    slugs, names, homes = [], [], []
    with hh.session() as data:
        people = household_people(data, user)
        for person in people:
            if person.get('home') and (Path(person['home']) / 'mail.json').is_file():
                notes.append(_forget_mailbox(person))
        slugs = [person['slug'] for person in people]
        names = [person['name'] for person in people]
        homes = [person['home'] for person in people if person.get('home')]
        data['people'] = [person for person in data['people'] if person['slug'] not in slugs]
    for home in homes:
        if _inside(home, root / 'people'):
            shutil.rmtree(home)
    for slug in slugs:
        for folder in (root / 'broker-search' / slug, root / 'forms' / (slug + '.html')):
            if folder.is_symlink():
                continue
            if folder.is_dir():
                shutil.rmtree(folder)
            elif folder.is_file():
                folder.unlink()
    for file in (root / 'forms' / 'all.html',):
        if file.is_file() and not file.is_symlink():
            file.unlink()
    for report in (root / 'reports').glob('*.html') if (root / 'reports').is_dir() else []:
        if any(name in report.read_text(encoding='utf-8', errors='ignore') for name in names):
            report.unlink()
    _forget_results(names)
    head = policy.own_household(user)
    Removal.objects.filter(person_slug__in=slugs).delete()
    Contact.objects.filter(person_slug__in=slugs).delete()
    Job.objects.filter(person_slug__in=slugs).delete()
    Approval.objects.filter(person_slug__in=slugs).delete()
    PhoneLink.objects.filter(person_slug__in=slugs).delete()
    HelperRequest.objects.filter(member=user).delete()
    Activity.objects.filter(household=head).delete()
    Activity.objects.filter(person_slug__in=slugs).delete()
    # The sign-up line sits outside any household and carries the address, so it goes with the account.
    Activity.objects.filter(actor_email=user.email).delete()
    for viewer in _only_here_viewers(slugs):
        security.end_sessions(viewer)
        viewer.delete()
    ViewAccess.objects.filter(person_slug__in=slugs).delete()
    # accounts.remove ends the member's and their helpers' sign-ins and deletes them, but pauses a household only when
    # its record is still there; the people are gone by now, so it finds nothing to pause.
    accounts.remove(user)
    Activity.objects.create(kind='stopped', detail='A household stopped and deleted its records')
    return [note for note in notes if note]


def _forget_results(names):
    """Drop the people-search results kept for the deleted people. Keys read Broker|First Last."""
    results = ps_run.load_results()
    labels = set()
    for name in names:
        try:
            labels.add(ps_run.label({'name': name}))
        except HouseholdError:
            continue
    kept = {key: value for key, value in results.items() if '|' not in key or key.split('|', 1)[1] not in labels}
    if len(kept) != len(results):
        ps_run.save_results(kept)
