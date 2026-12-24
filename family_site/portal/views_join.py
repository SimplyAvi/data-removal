"""Joining and leaving: Sign up with a password, the invite link, the stand-in checkout, the price settings and Stop and delete."""

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from allauth.core import ratelimit

from family import holds

from . import accounts, activity, choose, hh, leaving, mail, passwords, policy, signup
from .forms import PasswordForm
from .models import Profile, Setting
from .views_access import PRICE_KEY, price


class SignUpForm(PasswordForm):
    first_name = forms.CharField(label='Your first name', max_length=40)
    email = forms.EmailField(label='Your email address', help_text='You sign in with this address. If you forget your password, a reset code goes here.')
    plan = forms.ChoiceField(label='Your plan', choices=list(signup.PLANS.items()), widget=forms.RadioSelect)
    agree = forms.BooleanField(label='I have read this list and I agree to it', error_messages={'required': 'Tick the box to agree before you continue.'})
    field_order = ['first_name', 'email', 'password1', 'password2', 'plan', 'agree']

    def clean_first_name(self):
        name = ' '.join(self.cleaned_data['first_name'].split())
        if not any(character.isalpha() for character in name):
            raise ValidationError('Enter your first name.')
        return name

    def person(self):
        return get_user_model()(email=self.cleaned_data.get('email', ''), first_name=self.cleaned_data.get('first_name', ''))


def _context(request, **extra):
    return dict({'public_shell': True, 'price': price(), 'agreement': signup.AGREEMENT, 'minimum': passwords.MINIMUM}, **extra)


@policy.public
@require_http_methods(['GET', 'POST'])
def sign_up(request):
    if request.user.is_authenticated:
        return redirect('index')
    if not signup.is_open():
        return render(request, 'portal/sign_up.html', _context(request, closed=True))
    initial = {'plan': request.GET.get('plan') if request.GET.get('plan') in signup.PLANS else Profile.WE_HANDLE}
    form = SignUpForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        if not ratelimit.consume(request, action='signup'):
            form.add_error(None, 'Too many sign-ups from this computer. Wait a minute and try again.')
        else:
            try:
                user = signup.create(request, form.cleaned_data['first_name'], form.cleaned_data['email'], form.cleaned_data['password1'], form.cleaned_data['plan'])
            except signup.SignupError as problem:
                form.add_error('email', str(problem))
            else:
                try:
                    accounts.send_confirmation(request, user)
                except mail.MailError as problem:
                    messages.warning(request, 'Your account is ready, but the confirmation mail did not go out (' + str(problem) + '). Use "Mail it again" in the reminder to try once more.')
                activity.record(user, 'joined', detail='Signed up and chose ' + signup.PLANS[user.profile.plan])
                return redirect('checkout' if user.profile.plan == Profile.WE_HANDLE else 'my_details')
    return render(request, 'portal/sign_up.html', _context(request, form=form))


@policy.public
@require_http_methods(['GET', 'POST'])
def choose_password(request, token):
    """The page an invited person reaches from their mail: choose a first password, which also confirms the address."""
    link = choose.lookup(token)
    if link is None:
        return render(request, 'portal/choose_closed.html', {'public_shell': True}, status=404)

    class ChooseForm(PasswordForm):
        def person(self):
            return link.user

    form = ChooseForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = choose.finish(request, link, form.cleaned_data['password1'])
        if user is not None:
            activity.record(user, 'joined', detail='Chose a password from an invitation')
            return redirect('index')
        return render(request, 'portal/choose_closed.html', {'public_shell': True}, status=404)
    return render(request, 'portal/choose_password.html', {'public_shell': True, 'form': form, 'email': link.user.email, 'minimum': passwords.MINIMUM,
                                                           'inviter_first': _inviter_first(link.user), 'role': link.user.profile.role})


def _inviter_first(user):
    inviter = user.profile.invited_by
    if inviter is None:
        return ''
    with hh.session() as data:
        person = hh.person_by_slug(data, policy.own_household(inviter))
    return hh.first_name(person['name']) if person else ''


@policy.guard('checkout')
@require_http_methods(['GET', 'POST'])
def checkout(request):
    """A stand-in for a payment page. It charges nothing and no payment account exists."""
    profile = request.user.profile
    if profile.plan != Profile.WE_HANDLE:
        return redirect('index')
    if request.method == 'POST':
        return redirect('index' if profile.person_slug else 'my_details')
    return render(request, 'portal/checkout.html', {'price': price(), 'details_done': bool(profile.person_slug)})


@policy.guard('settings')
def settings_page(request):
    return render(request, 'portal/settings.html', {'price': price()})


@policy.public
@require_http_methods(['GET', 'POST'])
def leave(request):
    """Stop and delete. Anyone can read what it does; only a member who typed their password in the last 15 minutes can do it."""
    if not request.user.is_authenticated:
        return render(request, 'portal/leave.html', {'public_shell': True, 'visitor': True})
    return _leave_member(request)


@policy.guard('leave')
@require_http_methods(['GET', 'POST'])
def _leave_member(request):
    if request.method == 'POST':
        if request.POST.get('confirm') != 'on':
            messages.error(request, 'Tick the box to confirm that this cannot be undone.')
            return redirect('leave')
        from django.contrib.auth import logout
        if leaving.counts(request.user)['running']:
            messages.error(request, holds.BUSY)
            return redirect('leave')
        try:
            notes = leaving.stop_and_delete(request.user)
        except holds.Busy as busy:
            messages.error(request, str(busy))
            return redirect('leave')
        logout(request)
        for note in notes:
            messages.warning(request, 'One thing was left for you to remove by hand: ' + note)
        messages.success(request, 'Every request is stopped and your household\'s records are deleted.')
        return redirect('welcome')
    return render(request, 'portal/leave.html', {'counts': leaving.counts(request.user), 'plan': request.user.profile.plan})
