"""The phone-and-mail companies each weekly run writes to first, and the pace of new letters."""

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect
from django.shortcuts import render
from django.views.decorators.http import require_POST

from family import priority, report

from . import hh, history
from .models import Profile
from .views import _person_or_404, ready

APP_NAMES = {name for name, _email, _site in priority.CALLER_ID_APPS}


def _status(row):
    if row['name'] in APP_NAMES and not row['on_list']:
        return 'added at the next weekly run'
    if not row['on_list']:
        return 'not on the letters tool’s list'
    if not row['written']:
        return 'nothing written yet'
    words = []
    for state in row['states']:
        word = history.WORDS.get(state, state)
        if word not in words:
            words.append(word)
    return '; '.join(words)


def _groups(rows):
    return [(group, [dict(row, status=_status(row)) for row in rows if row['group'] == group]) for group in priority.GROUPS]


@ready
def first_page(request, slug):
    person, _agent = _person_or_404(request, slug)
    state = report.load_state(person)
    rows = priority.company_rows(state.get('brokers') or {}, state.get('requests') or {})
    with hh.session() as data:
        pace = priority.pace_of(data)
    return render(request, 'portal/first.html', {
        'person': person, 'groups': _groups(rows), 'total': len(rows), 'on_list': sum(1 for row in rows if row['on_list']),
        'written': sum(1 for row in rows if row['written']), 'pace': pace, 'limit': priority.PACES[pace],
        'apps': priority.CALLER_ID_APPS, 'can_set': request.user.profile.role == Profile.OPERATOR, 'slug': slug,
    })


@ready
@require_POST
def set_pace(request, slug):
    if request.user.profile.role != Profile.OPERATOR:
        raise Http404()
    chosen = request.POST.get('pace', '')
    if chosen not in priority.PACES:
        messages.error(request, 'Choose first-20 or first-50.')
    else:
        with hh.session() as data:
            data['pace'] = chosen
        messages.success(request, 'Each weekly run now writes up to ' + str(priority.PACES[chosen]) + ' new letters for each person.')
    return redirect('first_companies', slug=slug)
