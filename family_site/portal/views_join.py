"""Joining and leaving: Sign up with its code, the stand-in checkout, the price settings and Stop and delete."""

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from allauth.core import ratelimit

from . import accounts, activity, leaving, mail, policy, signup
from .models import Profile, Setting
from .views_access import PRICE_KEY, price


class SignUpForm(forms.Form):
    first_name = forms.CharField(label='Your first name', max_length=40)
    email = forms.EmailField(label='Your email address', help_text='A 6-digit code is mailed here. There is no password.')
    plan = forms.ChoiceField(label='Your plan', choices=list(signup.PLANS.items()), widget=forms.RadioSelect)
    agree = forms.BooleanField(label='I have read this list and I agree to it', error_messages={'required': 'Tick the box to agree before you continue.'})

    def clean_first_name(self):
        name = ' '.join(self.cleaned_data['first_name'].split())
        if not any(character.isalpha() for character in name):
            raise ValidationError('Enter your first name.')
        return name


def _context(request, **extra):
    return dict({'public_shell': True, 'price': price(), 'agreement': signup.AGREEMENT}, **extra)


@policy.public
@require_http_methods(['GET', 'POST'])
def sign_up(request):
    if request.user.is_authenticated:
        return redirect('index')
    if not signup.is_open():
        return render(request, 'portal/sign_up.html', _context(request, closed=True))
    initial = {'plan': request.GET.get('plan') if request.GET.get('plan') in signup.PLANS else None}
    form = SignUpForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        email = accounts.normal(form.cleaned_data['email'])
        # The same limits as asking for a sign-in code: 3 a minute and 10 an hour for one address, 20 a minute for one source.
        if not ratelimit.consume(request, action='signup_code', key=email):
            form.add_error(None, 'Too many codes were asked for. Wait a few minutes and try again.')
        else:
            try:
                pending = signup.start(form.cleaned_data['first_name'], email, form.cleaned_data['plan'])
            except (mail.MailError, signup.SignupError) as problem:
                form.add_error(None, 'The code mail did not go out: ' + str(problem))
            else:
                request.session[signup.SESSION_KEY] = pending.pk if pending else 0
                return redirect('sign_up_code')
    return render(request, 'portal/sign_up.html', _context(request, form=form))


@policy.public
@require_http_methods(['GET', 'POST'])
def sign_up_code(request):
    if request.user.is_authenticated:
        return redirect('index')
    pending = signup.pending_of(request)
    held = request.session.get(signup.SESSION_KEY) is not None
    if pending is None and not held:
        return redirect('sign_up')
    if request.method == 'POST':
        if request.POST.get('step') == 'again' and pending is not None:
            if not ratelimit.consume(request, action='signup_code', key=pending.email):
                messages.error(request, 'Too many codes were asked for. Wait a few minutes and try again.')
            else:
                try:
                    fresh = signup.start(pending.first_name, pending.email, pending.plan)
                except (mail.MailError, signup.SignupError) as problem:
                    messages.error(request, 'The code mail did not go out: ' + str(problem))
                else:
                    request.session[signup.SESSION_KEY] = fresh.pk
                    messages.success(request, 'A new code was mailed.')
            return redirect('sign_up_code')
        try:
            if pending is None:
                raise signup.SignupError('That code is not right, or it has expired. Start again.')
            user = signup.accept(request, pending, request.POST.get('code', ''))
        except signup.SignupError as problem:
            messages.error(request, str(problem))
            if signup.pending_of(request) is None:
                request.session.pop(signup.SESSION_KEY, None)
                return redirect('sign_up')
        else:
            activity.record(user, 'joined', detail='Signed up and chose ' + signup.PLANS[user.profile.plan])
            return redirect('checkout' if user.profile.plan == Profile.WE_HANDLE else 'my_details')
    return render(request, 'portal/sign_up_code.html', _context(request, email=pending.email if pending else ''))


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
    """Stop and delete. Anyone can read what it does; only a member signed in with a fresh code can do it."""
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
        with transaction.atomic():
            notes = leaving.stop_and_delete(request.user)
        logout(request)
        for note in notes:
            messages.warning(request, 'One thing was left for you to remove by hand: ' + note)
        messages.success(request, 'Every request is stopped and your household\'s records are deleted.')
        return redirect('welcome')
    return render(request, 'portal/leave.html', {'counts': leaving.counts(request.user), 'plan': request.user.profile.plan})
