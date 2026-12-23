"""Who may see and change whom, answered by policy.py. The household record is read fresh on every request."""

from . import policy


def own_slug(user):
    return user.profile.person_slug


def visible(user, data):
    """Everyone this account may at least see progress for."""
    return policy.visible(user, data)


def can_manage(user, person):
    return policy.can_manage(user, person)
