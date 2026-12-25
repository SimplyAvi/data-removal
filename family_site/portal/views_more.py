"""Setup, letters, history and fixing details: the steps that used to need Terminal."""

from django.contrib import messages
from django.contrib.auth import login
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import dateformat, timezone
from django.views.decorators.http import require_http_methods, require_POST

from family import household, schedule, upstream

from . import accounts, activity, approvals, company_forms, forms, hh, history, tracker, jobs, mail, names, new_letters, policy, search_board, sending, setup, weekly
from .models import Contact, Job, Profile
from .views import _person_or_404, _managed

BACKEND = 'allauth.account.auth_backends.AuthenticationBackend'


@policy.public
@require_http_methods(['GET', 'POST'])
def start_setup(request, token):
    """The operator's first visit, from the link `site start` prints. It works once, and only while no operator exists."""
    if not setup.valid(token):
        raise Http404()
    form = forms.SetupForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        password = data['app_password']
        try:
            person = setup.create_operator(
                name=data['name'], emails=forms._split(data['emails']), city=data['city'], state=data['state'],
                mailbox=data['mailbox'], smtp_server=data['smtp_server'], private=data['privacy_only'],
                zip_code=_clean(data['zip_code'], 'zip'), phone=_clean(data['phone'], 'phone'), aliases=forms._split(data['aliases']))
        except hh.HouseholdError as problem:
            form.add_error(None, str(problem))
        else:
            accounts.ensure_operator()
            user = accounts.find(person['mailbox'])
            user.set_password(data['password1'])
            user.save(update_fields=['password'])
            login(request, user, backend=BACKEND)
            setup.finish()
            job = jobs.start('first_letters', person['slug'], jobs.first_letters_steps(person, password), user)
            return redirect('job', job_id=job.pk)
    return render(request, 'portal/setup.html', {'form': form})


def _job_slug(kwargs):
    return Job.objects.filter(pk=kwargs['job_id']).values_list('person_slug', flat=True).first()


def _clean(value, kind):
    from family import ps_config
    if not value.strip():
        return ''
    return ps_config.clean_zip(value) if kind == 'zip' else ps_config.clean_phone(value)


@policy.guard('person_manage', via=_job_slug)
def job_page(request, job_id):
    job = get_object_or_404(Job, pk=job_id)
    person, _agent = _person_or_404(request, job.person_slug, at=policy.MANAGE)
    first = hh.first_name(person['name'])
    forms_waiting = company_forms.count(person) if job.kind == 'first_letters' and job.state != 'running' else 0
    answered = job.kind == 'new_letters' and job.state == 'failed' and new_letters.answered(person)
    context = {'job': job, 'person': person, 'forms_waiting': forms_waiting, 'first': first, 'answered': answered,
               'steps': sending.steps(job), 'lines': sending.lines(job)}
    if job.kind == 'broker_search':
        context['board'] = search_board.board(job)
    if job.kind in sending.LETTER_KINDS:
        context['letters'] = sending.letters(person, job, first)
        if job.state == 'done':
            context['deadline'] = sending.deadline(job, context['letters']['rows'])
    if job.state == 'failed':
        context['why'], context['password_fix'] = sending.stop_words(job)
        with hh.session() as data:
            sender = hh.sender_of(data, person)['slug']
        context['own_mailbox'] = request.user.profile.person_slug == sender
    return render(request, 'portal/job.html', context)


@policy.guard('person_manage')
@require_POST
def send_letters(request, slug):
    """Send the first letters from the mailbox of the member who added the person, using its saved password."""
    person = _managed(request, slug)
    if not household.may_act(person):
        messages.error(request, 'Nothing runs for this person until they sign.')
        return redirect('person', slug=slug)
    if Job.objects.filter(person_slug=slug, kind='first_letters', state__in=['running', 'done']).exists():
        messages.error(request, 'The first letters were already started for this person.')
        return redirect('person', slug=slug)
    try:
        with hh.session() as data:
            sender = hh.sender_of(data, person)['slug']
        password = mail.connection_for(sender)[2]
    except mail.MailError as problem:
        messages.error(request, str(problem))
        return redirect('person', slug=slug)
    try:
        steps = jobs.first_letters_steps(person, password)
    except hh.HouseholdError as problem:
        messages.error(request, str(problem))
        return redirect('person', slug=slug)
    job = jobs.start('first_letters', slug, steps, request.user)
    activity.record(request.user, 'sent', person=person, detail='Started the first letters for ' + hh.first_name(person['name']))
    return redirect('job', job_id=job.pk)


@policy.guard('person_manage')
@require_POST
def answer_new_letters(request, slug):
    """Yes to the letters tool's warning about companies that may not hold this person yet, then send what waited."""
    person = _managed(request, slug)
    if not household.may_act(person):
        messages.error(request, 'Nothing runs for this person.')
        return redirect('person', slug=slug)
    if not new_letters.held(person):
        messages.error(request, 'No new letters wait for an answer for ' + hh.first_name(person['name']) + '. Nothing was changed.')
        return redirect('person', slug=slug)
    job = jobs.start('new_letters', slug, jobs.new_letters_steps(person), request.user)
    activity.record(request.user, 'sent', person=person, detail='Answered yes to the new letters for ' + hh.first_name(person['name']))
    return redirect('job', job_id=job.pk)


@policy.guard('weekly_run')
@require_POST
def turn_on_weekly(request):
    """Write and load the Monday family.py run, as `family.py schedule install` does. The operator's choice alone:
    it mails for everyone in the household each week."""
    try:
        schedule.install()
    except hh.HouseholdError as problem:
        messages.error(request, 'The weekly run did not turn on: ' + str(problem))
    else:
        activity.record(request.user, 'weekly', household=request.user.profile.person_slug, detail='Turned the weekly run on')
        start = weekly.next_run(timezone.localtime())
        messages.success(request, 'The weekly run is on. It first runs on ' + dateformat.format(start, 'l, F j') + ' at '
                         + dateformat.format(start, 'g:i A') + '.')
    return redirect(reverse('index') + '#weekly-run')


@policy.guard('weekly_run')
@require_POST
def turn_off_weekly(request):
    """Unload and remove the Monday family.py run, as `family.py schedule uninstall` does. Only the operator turns it
    off, as only the operator turns it on. A job saved but not loaded goes too: launchd loads every saved job at the
    next login."""
    try:
        schedule.uninstall()
    except (hh.HouseholdError, OSError) as problem:
        messages.error(request, 'The weekly run did not turn off: ' + str(problem))
    else:
        activity.record(request.user, 'weekly', household=request.user.profile.person_slug, detail='Turned the weekly run off')
        messages.success(request, 'The weekly run is off. Nothing runs by itself each week until you turn it on again.')
    return redirect(reverse('index') + '#weekly-run')


@policy.guard('person_manage')
def forms_page(request, slug):
    person = _managed(request, slug)
    return render(request, 'portal/forms_page.html', {'person': person, 'forms': company_forms.waiting(person), 'first': hh.first_name(person['name']),
                                                 'unsigned': company_forms.waits_for_signature(person)})


@policy.guard('person_manage')
@require_POST
def form_submitted(request, slug):
    person = _managed(request, slug)
    try:
        company, due = company_forms.record(person, request.POST.get('ref', '').strip())
    except hh.HouseholdError as problem:
        messages.error(request, str(problem))
    else:
        messages.success(request, 'Recorded the ' + company + ' form as submitted for ' + hh.first_name(person['name'])
                         + '. ' + company + ' has until ' + due + ' to answer.')
    return redirect('forms', slug=slug)


@policy.guard('person_manage')
@require_POST
def form_problem(request, slug):
    person = _managed(request, slug)
    try:
        said = company_forms.mark(person, request.POST.get('ref', '').strip(), request.POST.get('problem', ''))
    except hh.HouseholdError as problem:
        messages.error(request, str(problem))
    else:
        messages.success(request, said)
    return redirect('forms', slug=slug)


@policy.guard('person_manage')
@require_http_methods(['GET', 'POST'])
def edit_details(request, slug):
    person = _managed(request, slug)
    initial = {
        'name': person['name'], 'city': person['city'], 'state': person['state'], 'zip_code': person.get('zip', ''), 'phone': person.get('phone', ''),
        'aliases': ', '.join(person.get('aliases') or []), 'emails': ', '.join(person.get('emails') or []),
        'approval_email': person.get('approval_email', '')}
    form = forms.EditForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        try:
            with hh.session() as record:
                updated = hh.edit_person(
                    record, slug, name=data['name'], city=data['city'], state=data['state'], emails=forms._split(data['emails']),
                    zip_code=data['zip_code'], phone=data['phone'], aliases=forms._split(data['aliases']),
                    approval_email=data['approval_email'] or None)
                updated = dict(updated)
        except hh.HouseholdError as problem:
            form.add_error(None, str(problem))
        else:
            messages.success(request, 'Saved.')
            if updated['name'] != person['name']:
                _after_rename(request, person, updated)
            if Job.objects.filter(person_slug=slug, kind='first_letters', state='done').exists():
                job = jobs.start('update_details', slug, jobs.update_details_steps(updated), request.user)
                return redirect('job', job_id=job.pk)
            return redirect('person', slug=slug)
    return render(request, 'portal/edit.html', {'form': form, 'person': person})


def _after_rename(request, before, person):
    """A changed name on a signed permission asks the person to sign again, by a fresh mailed link."""
    activity.record(request.user, 'edited', person=person, detail='Changed the name of ' + hh.first_name(before['name']) + ' to ' + hh.first_name(person['name']))
    if not person.get('renamed'):
        return
    try:
        approvals.issue(person, request.user)
    except (approvals.ApprovalError, mail.MailError) as problem:
        messages.error(request, 'The new approval link was not mailed: ' + str(problem) + ' Their letters wait until they sign again; use Mail the approval link on their page.')
    else:
        messages.success(request, 'The name changed. ' + hh.first_name(person['name']) + ' was mailed a new approval link, and their letters wait until they sign again.')


@policy.guard('person_manage')
def suggestions(request, slug):
    person = _managed(request, slug)
    have = [person['name']] + list(person.get('aliases') or [])
    return render(request, 'portal/variants.html', {'person': person, 'options': names.suggestions(person['name'], have)})


@policy.guard('person_manage')
@require_POST
def add_variants(request, slug):
    person = _managed(request, slug)
    chosen = [item.strip() for item in request.POST.getlist('variant') if item.strip()][:8]
    extra = [item.strip() for item in request.POST.get('other', '').split(',') if item.strip()][:8]
    try:
        with hh.session() as record:
            hh.add_aliases(record, slug, chosen + extra)
    except hh.HouseholdError as problem:
        messages.error(request, str(problem))
    else:
        messages.success(request, 'Saved the other names.')
    return redirect('person', slug=slug)


@policy.guard('person_read')
def history_page(request, slug):
    person, _agent = _person_or_404(request, slug)
    stops = Contact.objects.filter(person_slug=slug, outcome__in=['email', 'letter']).order_by('-sent_on', '-id')
    rows = history.rows(person)
    return render(request, 'portal/history.html', {'person': person, 'rows': rows, 'stops': stops, 'summary': history.summary(rows),
                                                   'first': hh.first_name(person['name'])})


@policy.guard('person_read')
def tracker_page(request, slug):
    person, _agent = _person_or_404(request, slug)
    found = tracker.items(person)
    return render(request, 'portal/tracker.html', {'person': person, 'first': hh.first_name(person['name']), 'groups': tracker.groups(found), 'counts': tracker.counts(found)})


@policy.guard('person_read')
def company_page(request, slug, kind, key):
    person, _agent = _person_or_404(request, slug)
    page = tracker.company_page(person, kind, key) if kind in ('letter', 'listing') else None
    if page is None:
        raise Http404()
    return render(request, 'portal/company.html', {'person': person, 'first': page['first'], 'page': page, 'item': page['item'], 'company': page['item']['company']})


@policy.guard('mailbox')
@require_http_methods(['GET', 'POST'])
def my_mailbox(request):
    """The operator or a member saves their mailbox password again, after a wrong or revoked one. The address stays as it was."""
    with hh.session() as data:
        person = hh.person_by_slug(data, request.user.profile.person_slug) or (
            household.captain(data) if request.user.profile.role == Profile.ADMINISTRATOR else None)
        person = dict(person) if person else None
    if person is None:
        raise Http404()
    form = forms.MailboxForm(request.POST or None, initial={'smtp_server': person.get('smtp_server', '')})
    if request.method == 'POST' and form.is_valid():
        server = form.cleaned_data['smtp_server'].strip() or person.get('smtp_server', '')
        if upstream.provider(person['mailbox']) == 'other' and not server:
            form.add_error('smtp_server', 'Enter the sending server for ' + person['mailbox'] + '.')
        else:
            with hh.session() as data:
                saved = hh.person_by_slug(data, person['slug'])
                saved['smtp_server'] = server
                person = dict(saved)
                everyone = household.relatives_sent_by(data, saved)
                for other in everyone:
                    other['smtp_server'] = server
                relatives = [dict(other) for other in everyone if upstream.keeps_mailbox(other)]
            password = form.cleaned_data['app_password']
            steps = jobs.mailbox_steps(person, password) + jobs.relatives_mailbox_steps(relatives, password)
            job = jobs.start('mailbox', person['slug'], steps, request.user)
            activity.record(request.user, 'mailbox', person=person, detail='Saved the mailbox password again for ' + hh.first_name(person['name']))
            return redirect('job', job_id=job.pk)
    return render(request, 'portal/mailbox.html', {'form': form, 'person': person})
