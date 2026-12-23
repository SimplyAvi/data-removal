from django.core.mail import EmailMessage

from allauth.account.adapter import DefaultAccountAdapter


class CodeOnlyAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request):
        """allauth's own sign-up is closed. People join through the site's own Sign up page, which confirms a mailed code first (portal/signup.py), or are invited."""
        return False

    def send_mail(self, template_prefix, email, context):
        """The sign-in code mail names no one and carries nothing but the code and how long it lasts.

        Written here instead of in allauth's mail templates so no page of wording can add a name or a link.
        """
        if template_prefix != 'account/email/login_code':
            return super().send_mail(template_prefix, email, context)
        body = ('Your 6-digit sign-in code is ' + context['code'] + '.\n\n'
                'It works for 10 minutes. If you did not ask for it, ignore this mail.\n')
        EmailMessage('Your sign-in code', body, None, [email]).send()
