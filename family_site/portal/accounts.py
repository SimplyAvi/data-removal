"""Accounts: the administrator, a member (who signed up, or was invited), or a helper the administrator approved."""

from django.contrib.auth import get_user_model
from django.db import transaction

from allauth.account.models import EmailAddress

from family import household

from . import choose, hh, policy, security
from .models import Profile, ViewAccess

User = get_user_model()


def normal(email):
    return email.strip().lower()


def create_account(email, role, invited_by=None, person_slug='', password=None, confirmed=False):
    """A user. With a password, it is already theirs; without one the account cannot sign in until its owner chooses one.

    An invited account has no password yet and its owner chooses it through a mailed one-time link (portal/choose.py), which also confirms
    the address. Pass confirmed=True when the address is already proved, as the administrator's own mailbox is.
    """
    email = normal(email)
    with transaction.atomic():
        user = User(username=email, email=email)
        if password is None:
            user.set_unusable_password()
        else:
            user.set_password(password)
        user.save()
        EmailAddress.objects.create(user=user, email=email, primary=True, verified=confirmed)
        Profile.objects.create(user=user, role=role, invited_by=invited_by, person_slug=person_slug)
    return user


def is_confirmed(user):
    return EmailAddress.objects.filter(user=user, email__iexact=user.email, verified=True).exists()


def send_confirmation(request, user):
    """Mail the one-press link that confirms the account's address. Returns False when there is nothing to confirm."""
    address = EmailAddress.objects.filter(user=user, email__iexact=user.email, verified=False).first()
    if address is None:
        return False
    address.send_confirmation(request, signup=False)
    return True


def change_address(request, user, address):
    """Correct the address of an account that never confirmed it, and mail the link to the new one."""
    with transaction.atomic():
        user.email = user.username = address
        user.save(update_fields=['email', 'username'])
        EmailAddress.objects.filter(user=user).delete()
        EmailAddress.objects.create(user=user, email=address, primary=True, verified=False)
        send_confirmation(request, user)


def awaiting_invite(address, role, helps=None):
    """The account an earlier invitation made (a self-signed-up account has no inviter and never matches) that never reached its first password, so a new invitation for the same address and role mails a new link; None otherwise."""
    user = find(address)
    if user is None or user.has_usable_password() or is_confirmed(user):
        return None
    profile = getattr(user, 'profile', None)
    if profile is None or profile.invited_by_id is None or profile.role != role or (helps is not None and profile.helps_id != helps.pk):
        return None
    return user


def password_link(user):
    """A mailed link to choose a first password, for an invited account that has none and has not confirmed its address; None for any other.

    An account from before passwords has none either, but its address counts as confirmed, so it uses Forgot your password.
    """
    if user.has_usable_password() or is_confirmed(user):
        return None
    return choose.issue(user)


def find(email):
    return User.objects.filter(email__iexact=normal(email)).first()


def ensure_operator():
    """The operator signs in with the mailbox that sends for the household. Returns the addresses made. The account has no password: the setup page or Forgot your password chooses it."""
    try:
        with hh.session() as data:
            captain = household.captain(data)
            if not captain:
                return []
            address, slug = captain['mailbox'], captain['slug']
    except hh.HouseholdError:
        return []
    made = []
    # After a handover the captain is a member whose sign-in address may differ from the mailbox, so look for any administrator.
    if administrator() is None and find(address) is None:
        create_account(address, Profile.ADMINISTRATOR, person_slug=slug, confirmed=True)
        made.append(normal(address))
    return made


def grant_view(user, person_slug, granted_by):
    return ViewAccess.objects.get_or_create(user=user, person_slug=person_slug, defaults={'granted_by': granted_by})[0]


def create_helper(email, member, invited_by):
    """A second manager of the member's household. Only an administrator's approval reaches this."""
    user = create_account(email, Profile.HELPER, invited_by=invited_by)
    Profile.objects.filter(user=user).update(helps=member)
    return user


def _pause_household(slug):
    """Mark a removed member's household paused and keep every record, so nothing runs for people nobody can manage."""
    with hh.session() as data:
        for person in data['people']:
            if policy.head_of(data, person) == slug:
                person['paused'] = household.today()


def remove(user):
    """Take an account away. Its sessions end at once, and a member's helpers go with them.

    A member's household keeps its records but is paused: with the member gone nobody can read, manage or withdraw it,
    and the weekly run and the recheck clock would otherwise go on acting for it.
    """
    if user.profile.role == Profile.MEMBER and user.profile.person_slug:
        _pause_household(user.profile.person_slug)
    for helper in User.objects.filter(profile__helps=user):
        security.end_sessions(helper)
        helper.delete()
    security.end_sessions(user)
    user.delete()


def administrator():
    return User.objects.filter(profile__role=Profile.ADMINISTRATOR).first()


def hand_over(current, successor):
    """Make a member the administrator and the current administrator a member, so the site never has none.

    The household record names its operator too: that record's captain role moves with it, because the site's own
    mail goes from the captain's mailbox.
    """
    if successor.profile.role != Profile.MEMBER or not successor.profile.person_slug:
        raise ValueError('Only a member who has entered their details can take over.')
    with transaction.atomic():
        with hh.session() as data:
            old = hh.person_by_slug(data, current.profile.person_slug)
            new = hh.person_by_slug(data, successor.profile.person_slug)
            if old is None or new is None:
                raise ValueError('The household record is missing one of them.')
            # A relative added from the command line has no added_by and belongs to whoever is captain. Pin them to the
            # old administrator first, so they keep their manager and their letters keep going from that mailbox.
            for other in data['people']:
                if other is not old and other is not new and not other.get('added_by') and not hh.runs_alone(other):
                    other['added_by'] = old['slug']
            old['role'] = 'member'
            old['self'] = True
            new['role'] = 'captain'
            new.pop('added_by', None)
            old['added_by'] = new['slug']
        Profile.objects.filter(user=successor).update(role=Profile.ADMINISTRATOR, invited_by=None)
        Profile.objects.filter(user=current).update(role=Profile.MEMBER, invited_by=successor)
    security.end_sessions(successor)
    security.end_sessions(current)
