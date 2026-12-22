"""Send site mail from the operator's mailbox, using the letters tool's own saved mail settings.

The settings and the app password are the ones `family.py setup` saved for the operator: mail.json in the
operator's folder and the Keychain entry beside it. The site never keeps a copy of either.
"""

import os
import smtplib
import threading

from django.core.mail.backends.base import BaseEmailBackend

from family import household, paths

from . import hh

_ENV_LOCK = threading.Lock()


class MailError(Exception):
    pass


def operator_connection():
    return connection_for(None)


def connection_for(slug):
    """The sending address, then server, port, login, password and TLS context, for one person's saved mailbox.

    No slug means the operator, whose mailbox sends the site's own mail.
    """
    from fuck_data_brokers import errors, mailsettings
    with hh.session() as data:
        owner = hh.person_by_slug(data, slug) if slug else household.captain(data)
        if not owner:
            raise MailError('That mailbox is not set up. Run: python3 family.py setup --you')
        profile, home = {'email': owner['mailbox']}, owner['home']
        fix = 'Run: python3 family.py setup --you' if owner.get('role') == 'captain' else 'Open Your mailbox on the site and save the app password again.'
    # The letters tool finds its settings by FDB_HOME, which is process-wide, so one thread reads at a time.
    with _ENV_LOCK:
        previous = os.environ.get('FDB_HOME')
        os.environ['FDB_HOME'] = home
        try:
            saved = mailsettings.load(profile)
            if saved.get('transport') != 'smtp':
                raise MailError('The site sends through a mailbox saved with an app password. ' + fix)
            options = mailsettings.endpoint(profile, 'SMTP', saved)
            password = mailsettings.password(profile, 'SMTP', options)
            context = mailsettings.context(options)
        except errors.Oops as problem:
            raise MailError(str(problem)) from None
        finally:
            if previous is None:
                os.environ.pop('FDB_HOME', None)
            else:
                os.environ['FDB_HOME'] = previous
    if not password:
        raise MailError('No saved mail password. ' + fix)
    return profile['email'], options, password, context


class OperatorMailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        if not email_messages:
            return 0
        sender, options, password, context = operator_connection()
        host, port, implicit = options['host'], options['port'], options['implicit']
        sent = 0
        try:
            client = (smtplib.SMTP_SSL(host, port, local_hostname='localhost', timeout=30, context=context) if implicit
                      else smtplib.SMTP(host, port, local_hostname='localhost', timeout=30))
            with client as server:
                if not implicit:
                    server.starttls(context=context)
                server.login(options['user'], password)
                for message in email_messages:
                    message.from_email = sender
                    message.extra_headers.setdefault('Reply-To', sender)
                    server.sendmail(sender, message.recipients(), message.message().as_bytes())
                    sent += 1
        except (smtplib.SMTPException, OSError) as problem:
            if not self.fail_silently:
                raise MailError('The mail server did not take the message: ' + str(problem)[:200]) from None
        return sent
