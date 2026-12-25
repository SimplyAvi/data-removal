"""People and access: helpers and their approval, removing an account, sharing with the administrator, handing over the
administrator role, the price, the activity record, a viewer's withdrawal and the password asked again."""

from django import forms as django_forms
from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from allauth.core import ratelimit

from family import household

from . import accounts, activity, approvals, forms, hh, mail, notify, policy, security
from .models import HelperRequest, Profile, Setting, ViewAccess
from .views import _person_or_404

PRICE_KEY = 'we_handle_price'
HELPERS_PER_MEMBER = 3


def price():
    row = Setting.objects.filter(key=PRICE_KEY).first()
    return row.value if row else ''


def _household_viewers(user):
    """Viewer accounts that can see someone in the household this account manages, with the people they see."""
    data = household.load()[0]
    slugs = policy.household_slugs(data, policy.own_household(user))
    rows = {}
    for access in ViewAccess.objects.filter(person_slug__in=slugs).select_related('user'):
        rows.setdefault(access.user_id, {'user': access.user, 'slugs': []})['slugs'].append(access.person_slug)
    return list(rows.values())


def _may_name_viewer(admin, viewer_user, data):
    """A viewer's address often carries a relative's name, so the administrator reads it only where a household they view shares."""
    slugs = ViewAccess.objects.filter(user=viewer_user).values_list('person_slug', flat=True)
    people = [hh.person_by_slug(data, slug) for slug in slugs]
    return any(person and policy.level(admin, data, person) >= policy.VIEW for person in people)


def _viewers_the_administrator_may_name(admin):
    data = household.load()[0]
    viewers = list(Profile.objects.filter(role=Profile.VIEWER).select_related('user'))
    for viewer in viewers:
        viewer.show_address = _may_name_viewer(admin, viewer.user, data)
    return viewers


@policy.guard('team')
def team_page(request):
    profile = request.user.profile
    admin = profile.role == Profile.ADMINISTRATOR
    context = {'role': profile.role, 'fresh': security.is_fresh(request)}
    if admin:
        context.update({
            'members': Profile.objects.filter(role=Profile.MEMBER).select_related('user'),
            'helpers': Profile.objects.filter(role=Profile.HELPER).select_related('user', 'helps'),
            'viewers': _viewers_the_administrator_may_name(request.user),
            'pending': HelperRequest.objects.filter(state=HelperRequest.PENDING).select_related('member'),
        })
    else:
        mine = Profile.objects.filter(role=Profile.HELPER, helps=profile.user if profile.role == Profile.MEMBER else profile.helps).select_related('user')
        context.update({
            'helpers': mine, 'viewers': [row['user'].profile for row in _household_viewers(request.user)],
            'pending': HelperRequest.objects.filter(member=request.user, state=HelperRequest.PENDING),
            'helper_form': forms.InviteViewerForm() if profile.role == Profile.MEMBER else None,
            'shared': profile.shares_with_admin or profile.plan == Profile.WE_HANDLE,
            'on_we_handle': profile.plan == Profile.WE_HANDLE,
            'sharing_profile': profile.helps.profile if profile.role == Profile.HELPER else profile,
        })
    return render(request, 'portal/team.html', context)


@policy.guard('invite_helper')
@require_POST
def invite_helper(request):
    """A member asks for a second manager. Nobody is mailed and no account exists until the administrator approves.

    Only this household's own people are checked here. Whether the address has an account or waits in another
    household's request is left to the administrator's approval, so the answer tells a member nothing about other
    households."""
    form = forms.InviteViewerForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Enter a valid email address.')
        return redirect('team')
    address = accounts.normal(form.cleaned_data['email'])
    # A helper who never opened their first link is asked for again, so a link that ran out can be replaced.
    again = accounts.awaiting_invite(address, Profile.HELPER, helps=request.user)
    asked = HelperRequest.objects.filter(member=request.user, state=HelperRequest.PENDING)
    helpers = Profile.objects.filter(helps=request.user)
    if address == accounts.normal(request.user.email):
        messages.error(request, 'That is your own address.')
    elif helpers.filter(user__email__iexact=address).exists() and not again:
        messages.error(request, 'That address already helps this household.')
    elif asked.filter(email__iexact=address).exists():
        messages.error(request, 'You already asked for that address. The administrator has not answered yet.')
    elif asked.count() + helpers.count() >= HELPERS_PER_MEMBER and not again:
        messages.error(request, 'A household can have up to ' + str(HELPERS_PER_MEMBER) + ' helpers.')
    else:
        HelperRequest.objects.create(member=request.user, email=address)
        activity.record(request.user, 'helper_asked', household=request.user.profile.person_slug, detail='Asked to add a helper')
        messages.success(request, 'Asked. The helper is invited once the administrator approves.')
    return redirect('team')


@policy.guard('decide_helper')
@require_POST
def decide_helper(request, request_id, decision):
    asked = get_object_or_404(HelperRequest, pk=request_id, state=HelperRequest.PENDING)
    if decision not in ('approve', 'decline'):
        raise Http404()
    member = asked.member
    if decision == 'decline':
        asked.state = HelperRequest.DECLINED
        activity.record(request.user, 'helper_declined', household=member.profile.person_slug, detail='Declined a helper for a household')
        messages.success(request, 'Declined. Nobody was mailed.')
    elif accounts.find(asked.email) and not accounts.awaiting_invite(asked.email, Profile.HELPER, helps=member):
        messages.error(request, 'That address has an account already, so it cannot be a helper.')
        return redirect('team')
    else:
        name = _member_name(member)
        try:
            with transaction.atomic():
                helper = accounts.awaiting_invite(asked.email, Profile.HELPER, helps=member) or accounts.create_helper(asked.email, member, request.user)
                notify.invite_helper(asked.email, name, accounts.password_link(helper))
                asked.state = HelperRequest.APPROVED
        except mail.MailError as problem:
            messages.error(request, 'The mail did not go out: ' + str(problem))
            return redirect('team')
        activity.record(request.user, 'helper_approved', household=member.profile.person_slug, detail='Approved a helper for ' + hh.first_name(name) + "'s household")
        messages.success(request, 'Approved. The helper was invited.')
    asked.decided_by, asked.decided = request.user, timezone.now()
    asked.save()
    return redirect('team')


def _member_name(member):
    person = hh.person_by_slug(household.load()[0], member.profile.person_slug)
    return person['name'] if person else 'A member'


def _how_to_remove(actor, target):
    """'account' to delete the account, 'access' to take only this household's viewing away, or None when it is not theirs to remove."""
    if target.pk == actor.pk or not hasattr(target, 'profile'):
        return None
    role, kind = actor.profile.role, target.profile.role
    if role == Profile.ADMINISTRATOR:
        return None if kind == Profile.ADMINISTRATOR else 'account'
    mine = policy.own_household(actor)
    if kind == Profile.HELPER and role == Profile.MEMBER and target.profile.helps_id == actor.pk:
        return 'account'
    if mine:
        slugs = policy.household_slugs(household.load()[0], mine)
        held = set(ViewAccess.objects.filter(user=target).values_list('person_slug', flat=True))
        if held & slugs:
            # Any account may hold view access, but only a viewer's account is this household's to end.
            return 'account' if kind == Profile.VIEWER and held <= slugs else 'access'
    return None


def _household_of(actor, target):
    """The household a removal belongs in: the removed account's own, so its members read it, not the administrator's."""
    data = household.load()[0]
    mine = policy.own_household(target)
    if mine:
        return mine
    for slug in ViewAccess.objects.filter(user=target).values_list('person_slug', flat=True):
        person = hh.person_by_slug(data, slug)
        if person:
            return policy.head_of(data, person)
    return policy.own_household(actor)


@policy.guard('remove_account')
@require_POST
def remove_account(request, user_id):
    target = accounts.User.objects.filter(pk=user_id).first()
    how = _how_to_remove(request.user, target) if target else None
    if how is None:
        raise Http404()
    address = target.email
    # An account that ends is filed where its holder belongs; access taken back is filed in the household that took it.
    where = _household_of(request.user, target) if how != 'access' else policy.own_household(request.user)
    # Only an ended member account that had entered details has a household to pause.
    paused = how == 'account' and target.profile.role == Profile.MEMBER and bool(target.profile.person_slug)
    nameable = request.user.profile.role != Profile.ADMINISTRATOR or target.profile.role != Profile.VIEWER \
        or _may_name_viewer(request.user, target, household.load()[0])
    if how == 'access':
        slugs = policy.household_slugs(household.load()[0], policy.own_household(request.user))
        ViewAccess.objects.filter(user=target, person_slug__in=slugs).delete()
    else:
        accounts.remove(target)
    activity.record(request.user, 'removed', household=where,
                    detail='Removed access for ' + address + (' (their account ended)' if how == 'account' else ''))
    who = 'Removed ' + address if nameable else 'Removed a viewer'
    ended = 'Their sign-ins ended at once.' if how == 'account' else 'Their access to this household ended.'
    messages.success(request, who + '. ' + ended + (' Their household is kept and paused: nothing runs for it.' if paused else ''))
    return redirect('team')


@policy.guard('share_household')
@require_POST
def share_household(request):
    profile = request.user.profile
    profile.shares_with_admin = request.POST.get('share') == 'on'
    profile.save(update_fields=['shares_with_admin'])
    activity.record(request.user, 'shared', household=profile.person_slug,
                    detail='Now shares details with the administrator' if profile.shares_with_admin else 'No longer shares details with the administrator')
    messages.success(request, 'Saved.')
    return redirect('team')


@policy.guard('handover')
@require_POST
def hand_over(request):
    successor = accounts.User.objects.filter(pk=request.POST.get('member') or 0, profile__role=Profile.MEMBER).first()
    if successor is None or not successor.profile.person_slug:
        messages.error(request, 'Choose a member who has entered their details.')
        return redirect('team')
    previous = request.user.profile.person_slug
    try:
        accounts.hand_over(request.user, successor)
    except ValueError as problem:
        messages.error(request, str(problem))
        return redirect('team')
    activity.record(request.user, 'handover', household=previous, detail='Handed the administrator role to a member')
    messages.success(request, successor.email + ' is the administrator now. You are a member.')
    return redirect('index')


@policy.guard('prices')
@require_POST
def set_price(request):
    value = request.POST.get('price', '').strip()
    if not value.replace('.', '', 1).isdigit() or float(value) > 1000:
        messages.error(request, 'Enter the monthly price as a number, such as 2.')
        return redirect('settings')
    Setting.objects.update_or_create(key=PRICE_KEY, defaults={'value': value})
    activity.record(request.user, 'price', detail='Set the We handle it price to ' + value + ' a month')
    messages.success(request, 'Saved.')
    return redirect('settings')


@policy.guard('activity')
def activity_page(request):
    """The record as days, newest first. `visible_to` has already hidden whom and who in a household that does not share."""
    from django.utils import timezone
    days, today = [], timezone.localdate()
    for row in activity.visible_to(request.user):
        row.kind_words, row.icon = activity.KINDS.get(row.kind, row.kind), activity.ICONS.get(row.kind, 'activity')
        day = timezone.localtime(row.created).date()
        if not days or days[-1]['day'] != day:
            days.append({'day': day, 'label': 'Today' if day == today else 'Yesterday' if (today - day).days == 1 else '', 'rows': []})
        days[-1]['rows'].append(row)
    return render(request, 'portal/activity.html', {'days': days, 'role': request.user.profile.role})


@policy.guard('sign_again')
@require_POST
def sign_again(request, slug):
    """A relative who withdrew asks for a fresh approval link to their own address; nobody mails them unasked."""
    person, _agent = _person_or_404(request, slug)
    if not policy.owns_permission(request.user, person) or hh.runs_alone(person) or not person.get('withdrawn'):
        raise Http404()
    try:
        approvals.issue(person, request.user)
    except (approvals.ApprovalError, mail.MailError) as problem:
        messages.error(request, str(problem))
    else:
        activity.record(request.user, 'sent', person=person, detail='Mailed the approval link to ' + hh.first_name(person['name']))
        messages.success(request, 'The approval link was mailed to ' + person['approval_email'] + '.')
    return redirect('person', slug=slug)


@policy.guard('withdraw')
@require_POST
def withdraw(request, slug):
    """A person takes back their own permission: nothing runs for them, and nothing sends, until they sign again."""
    person, _agent = _person_or_404(request, slug)
    if not policy.owns_permission(request.user, person):
        raise Http404()
    resume = request.POST.get('resume') == '1'
    with hh.session() as data:
        saved = hh.person_by_slug(data, slug)
        if resume:
            if not hh.runs_alone(saved):
                raise Http404()
            saved.pop('withdrawn', None)
        else:
            saved['withdrawn'] = household.today()
            if not hh.runs_alone(saved):
                saved['signed_on'] = None
    activity.record(request.user, 'permission', person=person, data=household.load()[0],
                    detail=hh.first_name(person['name']) + (' started again.' if resume else ' withdrew their permission. Nothing runs for them.'))
    messages.success(request, 'Resumed.' if resume else 'Your permission is withdrawn. Nothing runs for you now.')
    return redirect('person', slug=slug)


@policy.guard('confirm')
@require_http_methods(['GET', 'POST'])
def confirm(request):
    """Ask for the password again, then go back to the page that asked."""
    back = request.session.get('after_confirm') or '/'
    wrong = False
    if request.method == 'POST':
        if not ratelimit.consume(request, action='reauthenticate', user=request.user):
            messages.error(request, 'Too many tries. Wait a minute and try again.')
        elif security.confirm_password(request, request.POST.get('password', '')):
            request.session.pop('after_confirm', None)
            messages.success(request, 'Confirmed. Press the button again.')
            return redirect(back)
        else:
            wrong = True
    return render(request, 'portal/confirm.html', {'wrong': wrong, 'email': request.user.email})


class FixAddressForm(django_forms.Form):
    email = django_forms.EmailField(label='The right address')
    password = django_forms.CharField(label='Your password', strip=False, widget=django_forms.PasswordInput(attrs={'autocomplete': 'current-password'}))


@policy.guard('fix_address')
@require_http_methods(['GET', 'POST'])
def fix_address(request):
    """Mail the confirmation link again, or correct a mistyped address. Both end once the address is confirmed."""
    user = request.user
    if accounts.is_confirmed(user):
        return redirect('index')
    form = FixAddressForm()
    if request.method == 'POST':
        if request.POST.get('step') == 'again':
            if not ratelimit.consume(request, action='confirm_email', key=user.email.lower()):
                messages.error(request, 'A link was just mailed. Wait a few minutes before asking again.')
            else:
                try:
                    accounts.send_confirmation(request, user)
                except mail.MailError as problem:
                    messages.error(request, 'The mail did not go out: ' + str(problem))
                else:
                    messages.success(request, 'A new link was mailed to ' + user.email + '.')
            return redirect('fix_address')
        form = FixAddressForm(request.POST)
        if not ratelimit.consume(request, action='reauthenticate', user=user):
            messages.error(request, 'Too many tries. Wait a minute and try again.')
        elif form.is_valid():
            address = accounts.normal(form.cleaned_data['email'])
            if not security.password_is_right(user, form.cleaned_data['password']):
                form.add_error('password', 'That password is not right.')
            elif accounts.find(address) and accounts.find(address).pk != user.pk:
                form.add_error('email', 'That address already has an account.')
            else:
                try:
                    accounts.change_address(request, user, address)
                except mail.MailError as problem:
                    messages.error(request, 'The mail did not go out: ' + str(problem))
                else:
                    messages.success(request, 'A link was mailed to ' + address + '. Press it once to confirm.')
                    return redirect('fix_address')
    return render(request, 'portal/fix_address.html', {'form': form, 'email': user.email})
