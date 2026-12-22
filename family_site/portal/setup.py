"""First-run setup on the site, in place of `family.py setup`: the same record, the same letters-tool calls."""

import hmac
import secrets

from family import household, paths, upstream

from . import hh

TOKEN_FILE = 'setup-token'


def _file():
    return paths.private_dir(paths.data_root() / 'site') / TOKEN_FILE


def needed():
    try:
        with hh.session() as data:
            return household.captain(data) is None
    except hh.HouseholdError:
        return True


def token():
    """The one-time secret in the setup link. It exists only while no operator is set up."""
    if not needed():
        return None
    file = _file()
    if not file.is_file():
        paths.private_file(file, secrets.token_urlsafe(24))
    return file.read_text(encoding='utf-8').strip()


def valid(given):
    wanted = token()
    return bool(wanted) and hmac.compare_digest(wanted, given or '')


def finish():
    file = _file()
    if file.is_file():
        file.unlink()


def create_operator(*, name, emails, city, state, mailbox, smtp_server, private, zip_code='', phone='', aliases=None):
    """Write the operator into household.json exactly as family.py setup --you does. The password is never stored here."""
    if upstream.provider(mailbox) == 'graph':
        raise hh.HouseholdError('Outlook.com, Hotmail and Live sign in through Microsoft. Finish this one in Terminal: python3 family.py setup --you')
    if upstream.provider(mailbox) == 'other' and not smtp_server:
        raise hh.HouseholdError('Enter the sending server for ' + mailbox + ', such as smtp.example.com.')
    with hh.session() as data:
        return household.add_or_edit(
            data, name=name, emails=emails, city=city, state=state, mailbox=mailbox, you=True, child=False, guardian='',
            smtp_server=smtp_server, private=private, zip_code=zip_code, phone=phone, aliases=aliases)
