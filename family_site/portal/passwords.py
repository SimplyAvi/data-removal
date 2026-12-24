"""What a password must be, and what the site does when one is typed wrongly too often.

The rules follow NIST SP 800-63B-4 for a password that is the only step: at least 15 characters, at most 64, no
character-type rules, no expiry, and a refusal list instead (common, personal, leaked).
"""

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils.module_loading import import_string

from fuck_data_brokers.errors import Oops

MINIMUM = 15
MAXIMUM = 64

# Words of the site itself: a password made of them is guessed first.
SITE_WORDS = ('family', 'removal', 'password', 'databroker', 'brokers')


class MaximumLength:
    def validate(self, password, user=None):
        if len(password) > MAXIMUM:
            raise ValidationError('Use at most %d characters. This one has %d.' % (MAXIMUM, len(password)), code='password_too_long')

    def get_help_text(self):
        return 'At most %d characters.' % MAXIMUM


class PersonalAndSiteWords:
    """Refuses a password that contains the person's own first name, the front of their email address, or a word of the site's."""

    def validate(self, password, user=None):
        lowered = password.lower()
        squeezed = ''.join(character for character in lowered if character.isalnum())
        own = []
        if user is not None:
            own += [getattr(user, 'first_name', '') or '']
            email = (getattr(user, 'email', '') or '').lower()
            own += [email, email.split('@')[0]]
        for word in own + list(SITE_WORDS):
            word = ''.join(character for character in word.lower() if character.isalnum())
            if len(word) >= 4 and (word in squeezed):
                raise ValidationError('That password contains your name, your email address or a word of this site. Choose another.', code='password_personal')

    def get_help_text(self):
        return 'Not your name, your email address or a word of this site.'


class NotLeaked:
    """Refuses a password the Have I Been Pwned list has seen. When the service cannot be asked (the letters tool raises Oops), the other checks alone decide; any other error is a bug and shows."""

    def validate(self, password, user=None):
        try:
            count = import_string(settings.PASSWORD_LEAK_CHECK)(password)
        except Oops:
            return
        if count:
            raise ValidationError('That password appears in a list of leaked passwords. Choose another.', code='password_leaked')

    def get_help_text(self):
        return 'Not one that has appeared in a leak.'


def times_leaked(password):
    """The letters tool's own padded range check: five characters of the password's SHA-1 leave this computer."""
    from fuck_data_brokers import commands
    return commands.times_leaked(password)


def problems(password, user=None):
    """The reasons this password is refused, for a page to show; empty when it is fine."""
    try:
        validate_password(password, user)
    except ValidationError as refused:
        return list(refused.messages)
    return []
