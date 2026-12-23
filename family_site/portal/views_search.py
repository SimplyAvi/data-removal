"""The quick broker search: start it, read what each site showed, keep what it found, and look back at every search."""

from django.contrib import messages
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from family import household

from . import brokers, forms, hh, jobs, listings, policy, scope, searches
from .models import Job, Profile
from .views import _managed, _person_or_404

# Results pages show the saved page pictures, which the site's default policy (no images) would hide.
PAGE_POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
# A saved page copy is a stranger's page: no scripts (they were removed when it was saved), no loads, no forms.
COPY_POLICY = "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:"
LABELS = {'listed': 'Listed', 'others': 'Same name, not them', 'not_listed': 'Not listed', 'unclear': 'Could not tell'}


def _may_search(person):
    return person.get('alone') or person.get('signed_on')


def _running(slug):
    return Job.objects.filter(person_slug=slug, kind='broker_search', state='running').first()


def _state(record):
    """A search whose job is gone (the site was restarted while it ran) is shown as stopped."""
    if record['state'] == 'running' and not Job.objects.filter(pk=record.get('job'), state='running').exists():
        return 'stopped'
    return record['state']


def _starter(request):
    with hh.session() as data:
        mine = hh.person_by_slug(data, policy.own_household(request.user)) or (
            household.captain(data) if request.user.profile.role == Profile.ADMINISTRATOR else None)
        return mine['name'] if mine else request.user.email


@policy.guard('person_manage')
@require_POST
def start(request, slug):
    person = _managed(request, slug)
    if not _may_search(person):
        messages.error(request, 'Nothing runs for this person until they sign.')
        return redirect('person', slug=slug)
    running = _running(slug)
    if running:
        messages.error(request, 'A search for ' + hh.first_name(person['name']) + ' is already running.')
        return redirect('job', job_id=running.pk)
    if Job.objects.filter(kind='broker_search', state='running').exists():
        messages.error(request, 'Another broker search is running. One runs at a time, in the one Chrome window. Search again when it finishes.')
        return redirect('person', slug=slug)
    if not brokers.plan(person):
        messages.error(request, 'Add their city and state, or a 10-digit phone number, to search for them.')
        return redirect('edit_details', slug=slug)
    search = searches.Search(person, started_by=_starter(request))
    job = jobs.start('broker_search', slug, search.steps(), request.user, quiet=True)
    return redirect('job', job_id=job.pk)


def _rows(record):
    """One row per site, name search first, in the order the sites were searched."""
    rows = []
    for result in record.get('results', []):
        row = dict(result, label=LABELS[result['outcome']])
        row['listings'] = [dict(item, phones_shown=[listings.phone_shown(digits) for digits in item.get('phones', [])])
                           for item in result['listings']]
        rows.append(row)
    return rows


@policy.guard('person_read')
def history_page(request, slug):
    person, _agent = _person_or_404(request, slug)
    manage = scope.can_manage(request.user, person)
    found = []
    for record in searches.all_for(slug):
        found.append({'record': record, 'state': _state(record), 'summary': searches.summary(record)})
    context = {'person': person, 'manage': manage, 'searches': found, 'may_search': manage and _may_search(person),
               'running': _running(slug)}
    return render(request, 'portal/search_history.html', context)


@policy.guard('person_read')
def search_page(request, slug, search_id):
    person, _agent = _person_or_404(request, slug)
    record = searches.load(slug, search_id)
    if record is None:
        raise Http404()
    manage = scope.can_manage(request.user, person)
    state = _state(record)
    offered = listings.suggestions(person, record['results']) if manage and state == 'done' else {'names': [], 'addresses': []}
    context = {'person': person, 'record': record, 'state': state, 'rows': _rows(record), 'summary': searches.summary(record),
               'manage': manage, 'offered': offered, 'labels': LABELS}
    response = render(request, 'portal/search.html', context)
    response['Content-Security-Policy'] = PAGE_POLICY
    return response


@policy.guard('person_read')
def search_for_job(request, slug, job_id):
    person, _agent = _person_or_404(request, slug)
    record = next((item for item in searches.all_for(slug) if item.get('job') == job_id), None)
    if record is None:
        raise Http404()
    return redirect('search', slug=person['slug'], search_id=record['id'])


@policy.guard('person_read')
def copy(request, slug, search_id, name):
    person, _agent = _person_or_404(request, slug)
    path = searches.copy_path(person['slug'], search_id, name)
    if path is None:
        raise Http404()
    if name.endswith('.jpg'):
        return FileResponse(path.open('rb'), content_type='image/jpeg')
    response = HttpResponse(path.read_bytes(), content_type='text/html; charset=utf-8')
    response['Content-Security-Policy'] = COPY_POLICY
    return response


@policy.guard('person_manage')
@require_POST
def keep(request, slug, search_id):
    """Save the ticked names and addresses. Only what the search offered is accepted."""
    person = _managed(request, slug)
    record = searches.load(slug, search_id)
    if record is None:
        raise Http404()
    offered = listings.suggestions(person, record['results'])
    names = [row['text'] for row in offered['names'] if row['text'] in request.POST.getlist('name')]
    addresses = [row['text'] for row in offered['addresses'] if row['text'] in request.POST.getlist('address')]
    if not names and not addresses:
        messages.error(request, 'Tick the names or addresses that are theirs, then save.')
        return redirect('search', slug=slug, search_id=search_id)
    try:
        with hh.session() as data:
            if names:
                hh.add_aliases(data, slug, names)
            if addresses:
                saved = hh.person_by_slug(data, slug)
                hh.set_past_addresses(data, slug, list(saved.get('past_addresses') or []) + addresses)
    except hh.HouseholdError as problem:
        messages.error(request, str(problem))
        return redirect('search', slug=slug, search_id=search_id)
    saved = [str(len(names)) + (' other name' if len(names) == 1 else ' other names')] if names else []
    saved += [str(len(addresses)) + (' past address' if len(addresses) == 1 else ' past addresses')] if addresses else []
    messages.success(request, 'Saved ' + ' and '.join(saved) + ' for ' + hh.first_name(person['name']) + '.')
    return redirect('person', slug=slug)


@policy.guard('person_manage')
@require_http_methods(['GET', 'POST'])
def addresses(request, slug):
    person = _managed(request, slug)
    form = forms.PastAddressesForm(request.POST or None, initial={'addresses': '\n'.join(person.get('past_addresses') or [])})
    if request.method == 'POST' and form.is_valid():
        try:
            with hh.session() as data:
                hh.set_past_addresses(data, slug, form.cleaned_data['addresses'].splitlines())
        except hh.HouseholdError as problem:
            form.add_error(None, str(problem))
        else:
            messages.success(request, 'Saved the past addresses.')
            return redirect('person', slug=slug)
    return render(request, 'portal/addresses.html', {'person': person, 'form': form})
