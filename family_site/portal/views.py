import secrets
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods, require_POST
from django.utils.safestring import mark_safe

from family import checklist, form as family_form, household, paths, report, stop

from . import accounts, approvals, company_forms, forms, hh, jobs, mail, new_letters, notify, scope, weekly
from .models import Profile, ViewAccess

SCAN_TYPES = {
    '.pdf': (b'%PDF',),
    '.png': (b'\x89PNG',),
    '.jpg': (b'\xff\xd8\xff',),
    '.jpeg': (b'\xff\xd8\xff',),
}
SCAN_LIMIT = 10 * 1024 * 1024
INVITES_PER_DAY = 20


def health(request):
    return HttpResponse('ok', content_type='text/plain')


def _needs_details(user):
    return user.profile.role == Profile.MEMBER and not user.profile.person_slug


def ready(view):
    """Signed in, and a new member gives their own details before anything else."""
    @wraps(view)
    @login_required
    def wrapped(request, *args, **kwargs):
        if _needs_details(request.user):
            return redirect('my_details')
        return view(request, *args, **kwargs)
    return wrapped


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


def _row(person, user):
    manage = scope.can_manage(user, person)
    alone = hh.runs_alone(person)
    again = not alone and bool(person.get('signed_on')) and not stop.permission_current(person)
    return {'person': person, 'manage': manage, 'alone': alone, 'again': again, 'forms': company_forms.count(person) if manage else 0,
            'new_letters': len(new_letters.held(person)) if manage else 0}


@ready
def index(request):
    with hh.session() as data:
        shown = scope.visible(request.user, data)
        operator = household.captain(data)
    rows = [_row(person, request.user) for person in shown]
    role = request.user.profile.role
    context = {
        'rows': rows, 'role': role, 'again_count': sum(1 for row in rows if row['again'] and row['manage']), 'operator_missing': operator is None,
        'relative_form': forms.RelativeForm() if role != Profile.VIEWER else None,
        'member_form': forms.InviteMemberForm() if role == Profile.OPERATOR else None,
        'members': Profile.objects.filter(role=Profile.MEMBER).select_related('user') if role == Profile.OPERATOR else [],
        'weekly': weekly.status() if role == Profile.OPERATOR else None,
    }
    return render(request, 'portal/index.html', context)


@login_required
@require_http_methods(['GET', 'POST'])
def my_details(request):
    profile = request.user.profile
    if profile.role != Profile.MEMBER or profile.person_slug:
        return redirect('index')
    form = forms.SelfForm(request.POST or None)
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
            job = jobs.start('mailbox', person['slug'], jobs.mailbox_steps(person, form.cleaned_data['app_password']), request.user)
            return redirect('job', job_id=job.pk)
    return render(request, 'portal/my_details.html', {'form': form})


def _zip(form):
    from family import ps_config
    value = form.cleaned_data.get('zip_code', '')
    return ps_config.clean_zip(value) if value.strip() else ''


def _phone(form):
    from family import ps_config
    value = form.cleaned_data.get('phone', '')
    return ps_config.clean_phone(value) if value.strip() else ''


@ready
@require_http_methods(['GET', 'POST'])
def add_relative(request):
    profile = request.user.profile
    if profile.role == Profile.VIEWER:
        raise Http404()
    form = forms.RelativeForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        emails, aliases = form.cleaned_lists()
        try:
            with hh.session() as data:
                adder = household.captain(data) if profile.role == Profile.OPERATOR else hh.person_by_slug(data, profile.person_slug)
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


def _person_or_404(request, slug):
    with hh.session() as data:
        person = hh.person_by_slug(data, slug)
        allowed = person is not None and any(item['slug'] == slug for item in scope.visible(request.user, data))
        person = dict(person, alone=hh.runs_alone(person), permission_current=stop.permission_current(person),
                      needs_signature=not stop.permission_current(person)) if allowed else None
        agent = hh.agent_for(data, person) if person else None
        agent = dict(agent) if agent else None
    if not person:
        raise Http404()
    return person, agent


@ready
def person_page(request, slug):
    person, agent = _person_or_404(request, slug)
    manage = scope.can_manage(request.user, person)
    context = {
        'person': person, 'agent': agent, 'manage': manage, 'results': _results(person),
        'role': request.user.profile.role, 'forms_waiting': company_forms.count(person) if manage else 0,
        'new_letters': new_letters.held(person) if manage else [], 'own': person['slug'] == request.user.profile.person_slug,
        'first': hh.first_name(person['name']),
        'scan_form': forms.ScanForm(), 'invite_form': forms.InviteViewerForm(),
        'viewers': ViewAccess.objects.filter(person_slug=slug).select_related('user') if manage else [],
    }
    return render(request, 'portal/person.html', context)


def _managed(request, slug):
    person, _agent = _person_or_404(request, slug)
    if not scope.can_manage(request.user, person):
        raise Http404()
    return person


@ready
@require_POST
def send_approval(request, slug):
    person = _managed(request, slug)
    try:
        approvals.issue(person, request.user)
    except (approvals.ApprovalError, mail.MailError) as problem:
        messages.error(request, str(problem))
    else:
        messages.success(request, 'The approval link was mailed to ' + person['approval_email'] + '.')
    return redirect('person', slug=slug)


@ready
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


@ready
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
    inviter = request.user.profile.person_slug and _name_of(request.user) or 'Someone'
    try:
        # The account and the access are kept only if the invitation went out, so a refused message can be sent again.
        with transaction.atomic():
            user = accounts.find(address) or accounts.create_account(address, Profile.VIEWER, invited_by=request.user)
            accounts.grant_view(user, slug, request.user)
            notify.invite_viewer(address, inviter, person['name'])
    except mail.MailError as problem:
        _mail_problem(request, problem)
    else:
        messages.success(request, 'Invited ' + address + ' to see ' + hh.first_name(person['name']) + '\'s results.')
    return redirect('person', slug=slug)


def _name_of(user):
    with hh.session() as data:
        person = hh.person_by_slug(data, user.profile.person_slug)
        return person['name'] if person else 'Someone'


@ready
@require_POST
def invite_member(request):
    if request.user.profile.role != Profile.OPERATOR:
        raise Http404()
    form = forms.InviteMemberForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Enter their first name and a valid email address.')
        return redirect('index')
    address = form.cleaned_data['email']
    if accounts.find(address):
        messages.error(request, 'That address already has an account.')
        return redirect('index')
    if not _invite_budget(request):
        messages.error(request, 'That is a lot of invitations for one day. Try again tomorrow.')
        return redirect('index')
    with hh.session() as data:
        operator = household.captain(data)
    try:
        with transaction.atomic():
            accounts.create_account(address, Profile.MEMBER, invited_by=request.user)
            notify.invite_member(address, operator['name'], form.cleaned_data['first_name'])
    except mail.MailError as problem:
        _mail_problem(request, problem)
    else:
        messages.success(request, 'Invited ' + form.cleaned_data['first_name'] + '.')
    return redirect('index')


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
        if request.POST.get('step') == 'code':
            try:
                approvals.send_code(approval, first)
            except (approvals.ApprovalError, mail.MailError) as problem:
                messages.error(request, str(problem))
            else:
                messages.success(request, 'A 6-digit code was mailed to ' + approval.email + '.')
            return redirect('approve', token=token)
        form = forms.SignForm(request.POST)
        if form.is_valid():
            try:
                stamp = approvals.sign(approval, form.cleaned_data['code'], form.cleaned_data['typed_name'],
                                       form.cleaned_data['agree'], request.META.get('REMOTE_ADDR', ''))
            except (approvals.ApprovalError, mail.MailError) as problem:
                form.add_error(None, str(problem))
            else:
                return render(request, 'portal/approved.html', {'first': first, 'stamp': stamp})
    return render(request, 'portal/approve.html', {
        'person': person, 'body': mark_safe(body), 'form': form, 'email': approval.email,
        'code_live': approvals.code_is_live(approval), 'child': person.get('child'), 'wanted': wanted})
