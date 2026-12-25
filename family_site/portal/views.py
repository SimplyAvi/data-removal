import secrets

from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST
from django.utils.safestring import mark_safe

from family import checklist, form as family_form, household, paths, report, stop

from . import accounts, activity, approvals, brokers, company_forms, forms, hh, homes, jobs, mail, new_letters, notify, overview, policy, removals, tracker, weekly
from .models import Profile, ViewAccess

SCAN_TYPES = {
    '.pdf': (b'%PDF',),
    '.png': (b'\x89PNG',),
    '.jpg': (b'\xff\xd8\xff',),
    '.jpeg': (b'\xff\xd8\xff',),
}
SCAN_LIMIT = 10 * 1024 * 1024
INVITES_PER_DAY = 20


@policy.public
def health(request):
    return HttpResponse('ok', content_type='text/plain')


def _mail_problem(request, problem):
    messages.error(request, 'The mail did not go out: ' + str(problem))


def _results(person):
    state = report.load_state(person)
    done, total = checklist.progress(person)
    return {
        'counts': report.outcomes(state),
        'people_search': mark_safe(report.people_search_html(person)),
        'checklist': (done, total),
        'stop': stop.progress(person),
    }


def _row(person, user, data):
    reach = policy.level(user, data, person)
    manage = reach >= policy.MANAGE
    alone = hh.runs_alone(person)
    again = not alone and bool(person.get('signed_on')) and not stop.permission_current(person)
    return {'person': person, 'manage': manage, 'detail': reach >= policy.VIEW, 'token': policy.opaque(person['slug']), 'alone': alone, 'again': again, 'forms': company_forms.count(person) if manage else 0,
            'new_letters': len(new_letters.held(person)) if manage and household.may_act(person) else 0,
            'paused': bool(person.get('paused'))}


def _needs(rows):
    """What waits on the viewer, one entry per person and condition the site already computes: unsigned, earlier permission, new letters, forms."""
    items = []
    for row in rows:
        person = row['person']
        if not row['manage']:
            continue
        if row['again']:
            items.append({'person': person, 'kind': 'again', 'count': 0})
        elif not person.get('signed_on') and not row['alone'] and not person.get('withdrawn'):
            items.append({'person': person, 'kind': 'unsigned', 'count': 0})
        if row['new_letters']:
            items.append({'person': person, 'kind': 'new_letters', 'count': row['new_letters']})
        if row['forms']:
            items.append({'person': person, 'kind': 'forms', 'count': row['forms']})
    return items


def _explainer(rows, shown):
    """The four steps with this family's live numbers, and the people each step is waiting on."""
    def waiting_on(test, anchor):
        return [{'name': row['person']['name'], 'url': anchor(row['person'])} for row in rows if row['manage'] and test(row)]
    person_url = lambda step: (lambda person: reverse('person', args=[person['slug']]) + '#step-' + step)  # noqa: E731
    stop_url = lambda person: reverse('stop', args=[person['slug']])  # noqa: E731
    return {
        'people': len(rows), 'searched': sum(1 for row in rows if row['known']['searched']),
        'found': sum(row['known']['removals']['found'] for row in rows), 'sent': sum(row['known']['outcomes']['sent'] for row in rows),
        'said_deleted': sum(row['known']['outcomes']['said_deleted'] for row in rows),
        'gone': sum(row['known']['removals']['gone'] for row in rows),
        'waiting_check': sum(row['known']['removals']['sent'] - row['known']['removals']['gone'] for row in rows),
        'still': sum(row['known']['removals']['still'] for row in rows),
        'steps_done': sum(row['known']['steps'][0] for row in rows), 'sites': len(brokers.BROKERS),
        'find_next': waiting_on(lambda row: not row['known']['searched'], person_url('3')),
        'ask_next': waiting_on(lambda row: not row['known']['outcomes']['sent'], person_url('2')),
        'check_next': waiting_on(lambda row: row['known']['removals']['sent'] > row['known']['removals']['gone'], person_url('4')),
        'stop_next': waiting_on(lambda row: row['known']['steps'][0] < row['known']['steps'][1], stop_url),
    }


def _weekly_view(rows):
    """The weekly run's state. What it printed names people, so it shows only when the administrator may read every household."""
    status = weekly.status()
    if status and (status.get('printed') or status.get('problems')) and not all(row['detail'] for row in rows):
        status = dict(status, printed='', problems='', hidden=True)
    return status


@policy.guard('home')
def index(request):
    with hh.session() as data:
        shown = policy.visible(request.user, data)
        operator = household.captain(data)
        rows = [_row(person, request.user, data) for person in shown]
    for row in rows:
        row['known'] = overview.facts(row['person'])
        row['track'] = overview.stage_track(row['person'], row['known'])
        row['initials'] = overview.initials(row['person']['name'])
    every = []
    for row in rows:
        row['company_items'] = tracker.items(row['person']) if row['detail'] else []
        row['tally'] = tracker.counts(row['company_items'])
        row['first'] = hh.first_name(row['person']['name'])
        row['percent'] = round(row['tally']['deleted'] * 100 / row['tally']['total']) if row['tally']['total'] else 0
        row['stage'] = next(((number, name) for number, (name, state) in enumerate(row['track'], 1) if state == 'now'), None)
        every.extend(row['company_items'])
    needs = _needs(rows)
    needing = {item['person']['slug'] for item in needs}
    for row in rows:
        row['needs'] = row['person']['slug'] in needing
    groups = []
    for index_, (head, people) in enumerate(overview.household_groups(shown)):
        wanted = {person['slug'] for person in people}
        groups.append({'head': head, 'hue': 'h%d' % (index_ % 4), 'rows': [row for row in rows if row['person']['slug'] in wanted]})
    for number, row in enumerate(row for group in groups for row in group['rows']):
        row['hue'] = 'h%d' % (number % 4)
    for item in needs:
        item['initials'] = overview.initials(item['person']['name'])
        item['hue'] = next((row['hue'] for row in rows if row['person']['slug'] == item['person']['slug']), 'h0')
        item['first'] = hh.first_name(item['person']['name'])
    role = request.user.profile.role
    context = {
        'next_date': tracker.next_due(every) if role != Profile.VIEWER else None,
        'rows': rows, 'groups': groups, 'needs': needs, 'explainer': _explainer(rows, shown), 'role': role,
        'again_count': sum(1 for row in rows if row['again'] and row['manage']), 'operator_missing': operator is None,
        'relative_form': forms.RelativeForm() if role != Profile.VIEWER else None,
        'member_form': forms.InviteMemberForm() if role == Profile.ADMINISTRATOR else None,
        'members': Profile.objects.filter(role=Profile.MEMBER).select_related('user') if role == Profile.ADMINISTRATOR else [],
        'weekly': _weekly_view(rows) if role == Profile.ADMINISTRATOR else None,
    }
    if context['weekly'] is not None:
        context['weekly'] = dict(context['weekly'], **weekly.covered(household.load()[0], context['weekly'].get('last')))
    weekly_state = context['weekly']
    pending = homes.pending_helpers() if role == Profile.ADMINISTRATOR else 0
    wins, wins_more = homes.wins(rows)
    context.update({
        'greeting': homes.greeting(), 'first': homes.first_of(request.user, household.load()[0]),
        'ring': homes.ring(rows), 'wins': wins, 'wins_more': wins_more,
        # The next box already shows the first need unless an administrator's helper request came first, so the list under it holds the rest.
        'later': needs[1:] if needs and not (role == Profile.ADMINISTRATOR and pending) else needs,
        'upnext': homes.next_box(role, needs, weekly_state, pending), 'houses': homes.households(groups) if role == Profile.ADMINISTRATOR else [],
        'pending': pending, 'member_count': len(context['members']), 'viewer_count': Profile.objects.filter(role=Profile.VIEWER).count() if role == Profile.ADMINISTRATOR else 0})
    if role == Profile.VIEWER and rows:
        own = rows[0]
        data = household.load()[0]
        agent = hh.agent_for(data, own['person'])
        context['own'] = {'row': own, 'person': own['person'], 'first': hh.first_name(own['person']['name']), 'agent': hh.first_name(agent['name']) if agent else 'Your family member',
                          'listings': homes.own_listings(own['person']), 'counts': own['known']['removals'], 'outcomes': own['known']['outcomes'],
                          'operator': hh.first_name(operator['name']) if operator else '', 'signed': own['person'].get('signed_on'), 'withdrawn': own['person'].get('withdrawn')}
    return render(request, 'portal/index.html', context)


@policy.guard('my_details')
@require_http_methods(['GET', 'POST'])
def my_details(request):
    profile = request.user.profile
    if profile.person_slug:
        return redirect('index')
    form = forms.SelfForm(request.POST or None, initial={'name': request.user.first_name})
    if request.method == 'POST' and form.is_valid():
        emails, aliases = forms._split(form.cleaned_data['emails']), forms._split(form.cleaned_data['aliases'])
        try:
            with hh.session() as data:
                inviter = None
                if profile.invited_by_id:
                    other = profile.invited_by.profile
                    inviter = hh.person_by_slug(data, other.person_slug)
                person = hh.add_self(
                    data, inviter, name=form.cleaned_data['name'], emails=emails, city=form.cleaned_data['city'],
                    state=form.cleaned_data['state'], mailbox=form.cleaned_data['mailbox'],
                    smtp_server=form.cleaned_data['smtp_server'], private=form.cleaned_data['privacy_only'],
                    zip_code=_zip(form), phone=_phone(form), aliases=aliases)
                person = dict(person)
        except hh.HouseholdError as problem:
            form.add_error(None, str(problem))
        else:
            profile.person_slug = person['slug']
            profile.save(update_fields=['person_slug'])
            _record_plan(request.user, profile, person)
            job = jobs.start('mailbox', person['slug'], jobs.mailbox_steps(person, form.cleaned_data['app_password']), request.user)
            return redirect('job', job_id=job.pk)
    return render(request, 'portal/my_details.html', {'form': form})


def _record_plan(user, profile, person):
    """A household that chose We handle it shares with the administrator, and its own activity says so from the first day."""
    if profile.plan == Profile.WE_HANDLE:
        activity.record(user, 'plan', household=person['slug'], detail='Chose We handle it: the administrator can open ' + hh.first_name(person['name']) + "'s household details")
    elif profile.agreed_at:
        activity.record(user, 'plan', household=person['slug'], detail='Chose Do it yourself: only this household reads its details')


def _zip(form):
    from family import ps_config
    value = form.cleaned_data.get('zip_code', '')
    return ps_config.clean_zip(value) if value.strip() else ''


def _phone(form):
    from family import ps_config
    value = form.cleaned_data.get('phone', '')
    return ps_config.clean_phone(value) if value.strip() else ''


@policy.guard('add_relative')
@require_http_methods(['GET', 'POST'])
def add_relative(request):
    form = forms.RelativeForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        emails, aliases = form.cleaned_lists()
        try:
            with hh.session() as data:
                adder = hh.person_by_slug(data, policy.own_household(request.user))
                if adder is None:
                    raise hh.HouseholdError('Your own details are missing from the household record.')
                person = hh.add_relative(
                    data, adder, name=form.cleaned_data['name'], emails=emails, city=form.cleaned_data['city'],
                    state=form.cleaned_data['state'], approval_email=form.cleaned_data['approval_email'],
                    zip_code=form.cleaned_data['zip_code'], phone=form.cleaned_data['phone'], aliases=aliases,
                    child=form.cleaned_data['child'], guardian=form.cleaned_data['guardian'])
                slug = person['slug']
        except hh.HouseholdError as problem:
            form.add_error(None, str(problem))
        else:
            messages.success(request, 'Added. Nothing runs for them until they approve.')
            return redirect('person', slug=slug)
    return render(request, 'portal/add_relative.html', {'form': form})


def _person_or_404(request, slug, at=policy.VIEW):
    """The person and the member who is their agent, only for an account that reaches them at least at this level."""
    with hh.session() as data:
        person = hh.person_by_slug(data, slug)
        allowed = person is not None and policy.level(request.user, data, person) >= at
        person = dict(person, alone=hh.runs_alone(person), permission_current=stop.permission_current(person),
                      needs_signature=not stop.permission_current(person)) if allowed else None
        agent = hh.agent_for(data, person) if person else None
        agent = dict(agent) if agent else None
    if not person:
        raise Http404()
    return person, agent


@policy.guard('person_progress')
def person_page(request, slug):
    person, agent = _person_or_404(request, slug, at=policy.PROGRESS)
    if not policy.can_read_details(request.user, person):
        raise Http404()  # the progress view has its own address, so a name never appears in a link
    manage = policy.can_manage(request.user, person)
    known = overview.facts(person)
    waiting_forms = company_forms.count(person) if manage else 0
    held = new_letters.held(person) if manage and household.may_act(person) else []
    first = hh.first_name(person['name'])
    next_one, states = overview.next_step(
        person, known, manage=manage, first=first, again=not person['alone'] and bool(person.get('signed_on')) and not person['permission_current'],
        forms_waiting=waiting_forms, new_letters_waiting=len(held), due=len(removals.due(slug)) if manage else 0)
    segments, answered = overview.bar(known['outcomes'])
    context = {
        'person': person, 'agent': agent, 'manage': manage, 'results': _results(person),
        'role': request.user.profile.role, 'forms_waiting': waiting_forms, 'mine': policy.owns_permission(request.user, person),
        'new_letters': held, 'own': person['slug'] == request.user.profile.person_slug,
        'first': first, 'initials': overview.initials(person['name']),
        'scan_form': forms.ScanForm(), 'invite_form': forms.InviteViewerForm(),
        'viewers': ViewAccess.objects.filter(person_slug=slug).select_related('user') if manage else [],
        'next': next_one, 'steps': [{'n': n, 'name': name, 'state': state} for n, (name, state) in enumerate(zip(overview.STEP_NAMES, states), 1)],
        'track': overview.stage_track(person, known), 'segments': segments, 'answered': answered, 'sent': known['outcomes']['sent'],
        'ring': homes.ring([{'tally': tracker.counts(tracker.items(person)), 'detail': True}]),
    }
    return render(request, 'portal/person.html', context)


def _managed(request, slug):
    person, _agent = _person_or_404(request, slug, at=policy.MANAGE)
    return person


@policy.guard('person_progress', via=lambda kwargs: policy.slug_from_opaque(kwargs['token']))
def progress_page(request, token):
    person = hh.person_by_slug(household.load()[0], policy.slug_from_opaque(token))
    if policy.can_read_details(request.user, person):
        return redirect('person', slug=person['slug'])
    return _progress_page(request, person)


def _progress_page(request, person):
    """What the administrator sees of a household that does not share: first name and where each stage stands, nothing personal."""
    known = overview.facts(person)
    return render(request, 'portal/person_progress.html', {
        'initials': overview.initials(person['name']), 'track': overview.stage_track(person, known),
        'sent': known['outcomes']['sent'], 'found': known['removals']['found'], 'gone': known['removals']['gone'],
        'steps': known['steps'], 'searched': known['searched'], 'paused': bool(person.get('paused'))})


@policy.guard('person_manage')
@require_POST
def send_approval(request, slug):
    person = _managed(request, slug)
    try:
        approvals.issue(person, request.user)
    except (approvals.ApprovalError, mail.MailError) as problem:
        messages.error(request, str(problem))
    else:
        activity.record(request.user, 'sent', person=person, detail='Mailed the approval link to ' + hh.first_name(person['name']))
        messages.success(request, 'The approval link was mailed to ' + person['approval_email'] + '.')
    return redirect('person', slug=slug)


@policy.guard('person_manage')
@require_POST
def upload_scan(request, slug):
    person = _managed(request, slug)
    form = forms.ScanForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, 'Choose the scanned file.')
        return redirect('person', slug=slug)
    upload = form.cleaned_data['scan']
    suffix = '.' + upload.name.rsplit('.', 1)[-1].lower() if '.' in upload.name else ''
    head = upload.read(8)
    if suffix not in SCAN_TYPES or not head.startswith(SCAN_TYPES[suffix]) or upload.size > SCAN_LIMIT:
        messages.error(request, 'Upload a PDF, PNG or JPEG under 10 MB.')
        return redirect('person', slug=slug)
    upload.seek(0)
    draft = paths.private_dir(paths.data_root() / 'site') / ('scan-' + secrets.token_hex(6) + suffix)
    paths.private_file(draft, upload.read())
    try:
        with hh.session() as data:
            current = hh.person_by_slug(data, slug)
            household.record_signature(current, draft, wording=family_form.SCOPE if form.cleaned_data['wider'] else 1)
            current['signed_name'] = ''
            current['signed_at'] = household.today()
            current['signed_email'] = 'paper scan uploaded by ' + request.user.email
    except hh.HouseholdError as problem:
        messages.error(request, str(problem))
    else:
        activity.record(request.user, 'permission', person=person, detail='Saved a signed paper form for ' + hh.first_name(person['name']))
        messages.success(request, 'Saved the signed paper form. Their removal can run now.')
    finally:
        draft.unlink()
    return redirect('person', slug=slug)


def _invite_budget(request):
    from datetime import timedelta
    from django.utils import timezone
    since = timezone.now() - timedelta(days=1)
    count = Profile.objects.filter(invited_by=request.user, created__gte=since).count() + ViewAccess.objects.filter(granted_by=request.user, created__gte=since).count()
    return count < INVITES_PER_DAY


@policy.guard('invite_viewer')
@require_POST
def invite_viewer(request, slug):
    person = _managed(request, slug)
    form = forms.InviteViewerForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Enter a valid email address.')
        return redirect('person', slug=slug)
    if not _invite_budget(request):
        messages.error(request, 'That is a lot of invitations for one day. Try again tomorrow.')
        return redirect('person', slug=slug)
    address = form.cleaned_data['email']
    inviter = _name_of(request.user)
    try:
        # The account and the access are kept only if the invitation went out, so a refused message can be sent again.
        with transaction.atomic():
            user = accounts.find(address) or accounts.create_account(address, Profile.VIEWER, invited_by=request.user)
            accounts.grant_view(user, slug, request.user)
            notify.invite_viewer(address, inviter, person['name'], accounts.password_link(user))
            activity.record(request.user, 'invited', person=person, data=household.load()[0], detail='Invited a viewer for ' + hh.first_name(person['name']))
    except mail.MailError as problem:
        _mail_problem(request, problem)
    else:
        messages.success(request, 'Invited ' + address + ' to see ' + hh.first_name(person['name']) + '\'s results.')
    return redirect('person', slug=slug)


def _name_of(user):
    with hh.session() as data:
        person = hh.person_by_slug(data, policy.own_household(user))
        return person['name'] if person else 'Someone'


@policy.guard('invite_member')
@require_POST
def invite_member(request):
    form = forms.InviteMemberForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Enter their first name and a valid email address.')
        return redirect('index')
    address = form.cleaned_data['email']
    again = accounts.awaiting_invite(address, Profile.MEMBER)
    if accounts.find(address) and not again:
        messages.error(request, 'That address already has an account.')
        return redirect('index')
    if not _invite_budget(request):
        messages.error(request, 'That is a lot of invitations for one day. Try again tomorrow.')
        return redirect('index')
    with hh.session() as data:
        operator = household.captain(data)
    try:
        with transaction.atomic():
            invited = again or accounts.create_account(address, Profile.MEMBER, invited_by=request.user)
            notify.invite_member(address, operator['name'], form.cleaned_data['first_name'], accounts.password_link(invited))
            activity.record(request.user, 'invited', household=operator['slug'], detail='Invited ' + form.cleaned_data['first_name'] + ' as a member')
    except mail.MailError as problem:
        _mail_problem(request, problem)
    else:
        messages.success(request, 'Invited ' + form.cleaned_data['first_name'] + '.')
    return redirect('index')


@policy.public
@require_http_methods(['GET', 'POST'])
def approve(request, token):
    approval = approvals.lookup(token)
    if approval is None:
        return render(request, 'portal/approve_closed.html', status=404)
    with hh.session() as data:
        person = hh.person_by_slug(data, approval.person_slug)
        person = dict(person) if person else None
        body = hh.form_body(data, person) if person else ''
    if person is None or (person.get('signed_on') and stop.permission_current(person)):
        return render(request, 'portal/approve_closed.html', status=404)
    wanted = approvals.expected_name(person)
    first = hh.first_name(wanted)
    form = forms.SignForm()
    if request.method == 'POST':
        form = forms.SignForm(request.POST)
        if form.is_valid():
            try:
                stamp = approvals.sign(approval, form.cleaned_data['typed_name'],
                                       form.cleaned_data['agree'], request.META.get('REMOTE_ADDR', ''))
            except (approvals.ApprovalError, mail.MailError) as problem:
                form.add_error(None, str(problem))
            else:
                activity.record(None, 'signed', person=person, detail=first + ' signed the permission')
                return render(request, 'portal/approved.html', {'first': first, 'stamp': stamp})
    return render(request, 'portal/approve.html', {
        'person': person, 'body': mark_safe(body), 'form': form, 'email': approval.email,
        'child': person.get('child'), 'wanted': wanted})
