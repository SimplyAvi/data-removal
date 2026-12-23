"""The Stop calls, texts and mail page, its printable phone page, and the emailed phone page."""

import secrets
from datetime import date, timedelta

from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from family import contacts, household, stop

from . import activity, approvals, forms, hh, mail, notify, policy, stopsend
from .approvals import _digest
from .models import Contact, PhoneLink
from .views import _managed, _person_or_404

PHONE_LINK_DAYS = 30
PHONE_LINKS_PER_DAY = 3
GROUPS = ('Calls', 'Texts', 'Mail', 'Phone', 'Email', 'Identity', 'Family')


def _grouped(rows):
    return [(name, [row for row in rows if row['group'] == name]) for name in GROUPS if any(row['group'] == name for row in rows)]


def _profile_form(person):
    return forms.StopProfileForm(initial={'carrier': person.get('carrier', ''), 'phone_os': person.get('phone_os', ''),
                                          'landline': person.get('landline', False), 'mail_for': person.get('mail_for', '')})


def _page(request, slug, contact_form=None):
    person, _agent = _person_or_404(request, slug)
    manage = policy.can_manage(request.user, person)
    rows = stop.steps_for(person)
    done, total = stop.progress(person)
    logged = list(Contact.objects.filter(person_slug=slug))
    today = date.fromisoformat(household.today())
    latest = next((item for item in logged if str(item.pk) == request.GET.get('logged', '')), None)
    return render(request, 'portal/stop.html', {
        'contact_form': contact_form or forms.ContactForm(initial={'happened_on': today.isoformat()}),
        'months': contacts.months([(item.happened_on, item.kind) for item in logged]), 'kinds': contacts.KIND_PLURAL,
        'recent': logged[:8], 'latest': latest, 'latest_reasons': [contacts.SCAM_FLAGS[flag] for flag in (latest.scam_reasons.split(',') if latest and latest.scam_reasons else [])],
        'latest_blocking': contacts.block_steps(latest.number if latest else ''),
        'due': [item for item in logged if item.follow_up_on and item.follow_up_on <= today and item.outcome in stopsend.TAKEN and not item.answer],
        'still_coming': [item for item in logged if item.answer == 'still_coming'
                         and not any(other.company.lower() == item.company.lower() and other.pk > item.pk for other in logged)],
        'answered': (lambda asked: {'stopped': sum(1 for item in asked if item.answer == 'stopped'), 'asked': len(asked)})(
            [item for item in logged if item.outcome in stopsend.TAKEN and item.answer]),
        'report_sites': contacts.REPORT_SITES, 'stamp': contacts.STAMP, 'cannot_write': not stop.permission_current(person),
        'person': person, 'manage': manage, 'groups': _grouped(rows), 'done': done, 'total': total,
        'waiting': sum(1 for row in rows if row['waiting']), 'profile_form': _profile_form(person),
        'phone_count': len(stop.phone_steps(person)), 'phone_to': person.get('approval_email') or '',
    })


@policy.guard('person_read')
def stop_page(request, slug):
    return _page(request, slug)


@policy.guard('person_manage')
@require_POST
def contact_add(request, slug):
    person = _managed(request, slug)
    form = forms.ContactForm(request.POST)
    if not form.is_valid():
        return _page(request, slug, form)
    saved = stopsend.handle(request.user, person, form.cleaned_data)
    if saved.acted:
        activity.record(request.user, 'sent', person=person, detail='Sent a stop request for ' + hh.first_name(person['name']))
    return redirect(reverse('stop', kwargs={'slug': slug}) + '?logged=' + str(saved.pk) + '#logged')


@policy.guard('person_manage')
@require_POST
def contact_answer(request, slug, contact_id):
    _managed(request, slug)
    item = get_object_or_404(Contact, pk=contact_id, person_slug=slug, outcome__in=stopsend.TAKEN)
    answer = request.POST.get('answer', '')
    if answer not in ('stopped', 'still_coming'):
        raise Http404
    item.answer = answer
    item.save(update_fields=['answer'])
    return redirect(reverse('stop', kwargs={'slug': slug}) + '#follow-ups')


@policy.guard('person_manage')
def contact_letter(request, slug, contact_id):
    person = _managed(request, slug)
    item = get_object_or_404(Contact, pk=contact_id, person_slug=slug, outcome='letter')
    return render(request, 'portal/contact_letter.html', {'person': person, 'item': item, 'stamp': contacts.STAMP})


@policy.guard('person_manage')
@require_POST
def stop_mark(request, slug):
    _managed(request, slug)
    step_id = request.POST.get('step', '')
    done = request.POST.get('action') == 'done'
    try:
        with hh.session() as data:
            hh.mark_step(data, slug, step_id, done)
    except hh.HouseholdError as problem:
        messages.error(request, str(problem))
    return redirect('stop', slug=slug)


@policy.guard('person_manage')
@require_POST
def stop_profile(request, slug):
    _managed(request, slug)
    form = forms.StopProfileForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Choose from the lists.')
        return redirect('stop', slug=slug)
    try:
        with hh.session() as data:
            hh.set_phone_profile(data, slug, carrier=form.cleaned_data['carrier'], phone_os=form.cleaned_data['phone_os'],
                                 landline=form.cleaned_data['landline'], mail_for=form.cleaned_data['mail_for'])
    except hh.HouseholdError as problem:
        messages.error(request, str(problem))
    else:
        messages.success(request, 'Saved. The steps below now fit their phone and mail.')
    return redirect('stop', slug=slug)


@policy.guard('person_read')
def phone_print(request, slug):
    person, _agent = _person_or_404(request, slug)
    return render(request, 'portal/phone_print.html', {'person': person, 'rows': stop.phone_steps(person)})


@policy.guard('person_manage')
@require_POST
def phone_send(request, slug):
    person = _managed(request, slug)
    address = person.get('approval_email') or ''
    rows = stop.phone_steps(person)
    if not address or not rows:
        messages.error(request, 'There is no address to send the phone page to.')
        return redirect('stop', slug=slug)
    recent = PhoneLink.objects.filter(person_slug=slug, created__gte=timezone.now() - timedelta(days=1)).count()
    if recent >= PHONE_LINKS_PER_DAY:
        messages.error(request, 'The phone page was already mailed three times today. Use the latest mail, or try again tomorrow.')
        return redirect('stop', slug=slug)
    token = secrets.token_urlsafe(32)
    with hh.session() as data:
        agent = dict(hh.agent_for(data, person))
    # A link that was never mailed must not count toward the daily limit, so the row is kept only once the mail went out.
    try:
        with transaction.atomic():
            PhoneLink.objects.create(person_slug=slug, token_digest=_digest(token), sent_to=address, created_by=request.user,
                                     expires=timezone.now() + timedelta(days=PHONE_LINK_DAYS))
            notify.phone_page(address, agent['name'], person['name'], token, [row['title'] for row in rows])
    except mail.MailError as problem:
        messages.error(request, 'The mail did not go out: ' + str(problem))
        return redirect('stop', slug=slug)
    activity.record(request.user, 'sent', person=person, detail='Mailed the phone steps page to ' + hh.first_name(person['name']))
    messages.success(request, 'The phone page was mailed to ' + address + '.')
    return redirect('stop', slug=slug)


@policy.guard('resign_all')
@require_POST
def resign_all(request):
    """Mail each signed relative a new approval link for the wider permission."""
    with hh.session() as data:
        mine = [dict(person) for person in policy.visible(request.user, data) if policy.can_manage(request.user, person)]
    mailed, problems = approvals.ask_again(mine, request.user)
    for person in mine:
        if person['name'] in mailed:
            activity.record(request.user, 'sent', person=person, detail='Mailed a new approval link to ' + hh.first_name(person['name']))
    if mailed:
        messages.success(request, 'A new approval link was mailed to ' + ', '.join(mailed) + '.')
    if problems:
        messages.error(request, 'Not mailed: ' + '; '.join(problems))
    if not mailed and not problems:
        messages.success(request, 'Nobody needs to sign again.')
    return redirect('index')


def _link(token):
    link = PhoneLink.objects.filter(token_digest=_digest(token or '')).first()
    if not link or link.expires < timezone.now():
        return None
    return link


@policy.public
@require_http_methods(['GET', 'POST'])
def phone_shared(request, token):
    link = _link(token)
    if link is None:
        raise Http404()
    if request.method == 'POST':
        try:
            with hh.session() as data:
                person = hh.person_by_slug(data, link.person_slug)
                item = stop.by_id(request.POST.get('step', ''))
                if person is None or item is None or item['who'] != 'person':
                    raise hh.HouseholdError('That step is not on this page.')
                hh.mark_step(data, link.person_slug, item['id'], request.POST.get('action') == 'done')
        except hh.HouseholdError as problem:
            messages.error(request, str(problem))
        return redirect('phone_shared', token=token)
    with hh.session() as data:
        person = hh.person_by_slug(data, link.person_slug)
        person = dict(person) if person else None
    if person is None:
        raise Http404()
    return render(request, 'portal/phone_shared.html', {'person': person, 'rows': stop.phone_steps(person), 'token': token})
