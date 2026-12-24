from allauth.account.forms import LoginForm as AllauthLoginForm, ResetPasswordForm as AllauthResetPasswordForm
from allauth.account.models import EmailAddress

from . import security


class ResetPasswordForm(AllauthResetPasswordForm):
    """A reset code goes only to an address the person confirmed. The page reads the same for every other address."""

    def clean_email(self):
        email = super().clean_email()
        confirmed = set(EmailAddress.objects.filter(verified=True, email__iexact=self.cleaned_data['email']).values_list('user_id', flat=True))
        self.users = [user for user in self.users if user.pk in confirmed]
        return email


class LoginForm(AllauthLoginForm):
    def login(self, request, redirect_url=None):
        """allauth sets the session length itself after the sign-in, so the role's own length (12 hours for the administrator) is set again last."""
        response = super().login(request, redirect_url)
        if request.user.is_authenticated:
            request.session.set_expiry(security.session_seconds(request.user))
        return response
