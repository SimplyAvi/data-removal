from django.core.mail import EmailMessage

from allauth.account.adapter import DefaultAccountAdapter


class SiteAdapter(DefaultAccountAdapter):
    error_messages = dict(DefaultAccountAdapter.error_messages, email_password_mismatch='That email and password do not match.')

    def is_open_for_signup(self, request):
        """allauth's own sign-up is closed. People join through the site's own Sign up page (portal/signup.py) or are invited."""
        return False

    def send_mail(self, template_prefix, email, context):
        """Every account mail is written here, not in allauth's mail templates, so no page of wording can add a surname.

        The reset code mail carries only the code and how long it lasts; the others carry nothing a stranger could use.
        """
        if template_prefix == 'account/email/password_reset_code':
            subject = 'Your password reset code: ' + context['code']
            body = ('Your 6-digit code is ' + context['code'] + '. It works for 10 minutes.\n\n'
                    'Type it on the Forgot password page. If you did not ask for it, ignore this mail: your password stays as it is.\n')
        elif template_prefix == 'account/email/password_reset':
            subject = 'Your password was changed'
            body = ('The password for ' + email + ' was changed. Every other sign-in has ended.\n\n'
                    'If this was not you, press Forgot your password on the sign-in page now.\n')
        elif template_prefix in ('account/email/email_confirmation', 'account/email/email_confirmation_signup'):
            subject = 'Confirm your email address'
            body = ('Press this link once to confirm that ' + email + ' is yours:\n' + context['activate_url'] + '\n\n'
                    'It works for 3 days. Until you do, Forgot your password cannot reach this address. If you did not sign up, ignore this mail.\n')
        else:
            return super().send_mail(template_prefix, email, context)
        EmailMessage(subject, body, None, [email]).send()
