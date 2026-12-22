"""Who may see and change whom. The household record is read fresh on every request."""

from family import household

from .models import Profile, ViewAccess


def own_slug(user):
    return user.profile.person_slug


def visible(user, data):
    """The operator sees everyone, a member their household, a viewer only what was shared with them."""
    people = data['people']
    role = user.profile.role
    if role == Profile.OPERATOR:
        return list(people)
    shared = set(ViewAccess.objects.filter(user=user).values_list('person_slug', flat=True))
    if role == Profile.MEMBER and own_slug(user):
        mine = own_slug(user)
        shared |= {person['slug'] for person in people if person['slug'] == mine or person.get('added_by') == mine}
    return [person for person in people if person['slug'] in shared]


def can_manage(user, person):
    """Adding, approving and inviting for a person: the operator, the member's own record, and relatives they added."""
    role = user.profile.role
    if role == Profile.OPERATOR:
        return True
    if role != Profile.MEMBER:
        return False
    mine = own_slug(user)
    return bool(mine) and (person['slug'] == mine or person.get('added_by') == mine)
