"""The buttons on a person's listings: record a form as submitted, send through the pass, and search again what is due."""

from django.contrib import messages
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from . import activity, hh, policy, removals
from .models import Job
from .plain import day_words
from .views import _managed
from .views_search import _may_search, _running


def _row_id(request):
    try:
        return int(request.POST.get('removal', ''))
    except ValueError:
        return 0


@policy.guard('person_manage')
@require_POST
def submitted(request, slug):
    person = _managed(request, slug)
    if not _may_search(person):
        messages.error(request, 'Nothing runs for this person until they sign.')
        return redirect('person', slug=slug)
    try:
        row = removals.record_submitted(person, _row_id(request))
    except hh.HouseholdError as problem:
        messages.error(request, str(problem))
    else:
        messages.success(request, 'Recorded the ' + row.site_name + ' form as submitted for ' + hh.first_name(person['name'])
                         + '. ' + row.site_name + ' is searched again on ' + day_words(row.recheck_on) + '.')
    return redirect('person', slug=slug)


@policy.guard('person_manage')
@require_POST
def through_pass(request, slug):
    person = _managed(request, slug)
    if not _may_search(person):
        messages.error(request, 'Nothing runs for this person until they sign.')
        return redirect('person', slug=slug)
    if Job.objects.filter(kind__in=['broker_search', 'removal_pass'], state='running').exists():
        messages.error(request, 'A search or the people-search pass is running. One runs at a time. Try again when it finishes.')
        return redirect('person', slug=slug)
    try:
        job = removals.start_pass_send(request.user, person, _row_id(request))
    except hh.HouseholdError as problem:
        messages.error(request, str(problem))
        return redirect('person', slug=slug)
    activity.record(request.user, 'sent', person=person, detail='Sent a removal through the pass for ' + hh.first_name(person['name']))
    return redirect('job', job_id=job.pk)


@policy.guard('person_manage')
@require_POST
def recheck(request, slug):
    person = _managed(request, slug)
    if not _may_search(person):
        messages.error(request, 'Nothing runs for this person until they sign.')
        return redirect('person', slug=slug)
    running = _running(slug)
    if running:
        return redirect('job', job_id=running.pk)
    if Job.objects.filter(kind='broker_search', state='running').exists():
        messages.error(request, 'Another broker search is running. One runs at a time, in the one Chrome window. Search again when it finishes.')
        return redirect('person', slug=slug)
    job = removals.start_recheck(request.user, person)
    if job is None:
        messages.error(request, 'No listing is due to be searched again. Nothing was changed.')
        return redirect('person', slug=slug)
    activity.record(request.user, 'sent', person=person, detail='Searched the listed sites again for ' + hh.first_name(person['name']))
    return redirect('job', job_id=job.pk)
