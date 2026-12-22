from django.conf import settings
from django.db import models


class Profile(models.Model):
    """What an account may do. The household record (household.json) is the only record of people."""
    OPERATOR, MEMBER, VIEWER = 'operator', 'member', 'viewer'
    ROLES = [(OPERATOR, 'operator'), (MEMBER, 'member'), (VIEWER, 'viewer')]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=10, choices=ROLES)
    # The slug of this account's own person in household.json. Empty until a member has entered their details.
    person_slug = models.CharField(max_length=60, blank=True, default='')
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created = models.DateTimeField(auto_now_add=True)


class ViewAccess(models.Model):
    """Lets an account see one person's results. A viewer is an account that holds only these."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='views')
    person_slug = models.CharField(max_length=60)
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('user', 'person_slug')]


class Approval(models.Model):
    """One mailed link and the code sent to the same address. Only digests are stored."""
    person_slug = models.CharField(max_length=60)
    email = models.EmailField()
    token_digest = models.CharField(max_length=64, unique=True)
    code_digest = models.CharField(max_length=64, blank=True, default='')
    code_sent_at = models.DateTimeField(null=True, blank=True)
    code_sends = models.PositiveIntegerField(default=0)
    code_attempts = models.PositiveIntegerField(default=0)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    created = models.DateTimeField(auto_now_add=True)
    expires = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)


class Job(models.Model):
    """One run of the letters tool for a person, with the lines it printed. A password is never kept here."""
    kind = models.CharField(max_length=20)
    person_slug = models.CharField(max_length=60)
    state = models.CharField(max_length=10, default='running')
    log = models.TextField(blank=True, default='')
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    created = models.DateTimeField(auto_now_add=True)
    finished = models.DateTimeField(null=True, blank=True)


class PhoneLink(models.Model):
    """A mailed link to one person's phone-only steps. Only a digest is stored; the link marks steps done and nothing else."""
    person_slug = models.CharField(max_length=60)
    token_digest = models.CharField(max_length=64, unique=True)
    sent_to = models.EmailField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    created = models.DateTimeField(auto_now_add=True)
    expires = models.DateTimeField()


class Contact(models.Model):
    """One unwanted call, text or letter a member logged for a person, and what the site did about it."""
    CALL, TEXT, LETTER = 'call', 'text', 'letter'
    person_slug = models.CharField(max_length=60, db_index=True)
    kind = models.CharField(max_length=6)
    happened_on = models.DateField()
    company = models.CharField(max_length=120)
    number = models.CharField(max_length=40, blank=True, default='')
    email = models.CharField(max_length=254, blank=True, default='')
    postal = models.CharField(max_length=300, blank=True, default='')
    note = models.CharField(max_length=300, blank=True, default='')
    # Comma-separated reasons it looked like a scam (family.contacts.SCAM_FLAGS); empty when it did not.
    scam_reasons = models.CharField(max_length=60, blank=True, default='')
    outcome = models.CharField(max_length=20, default='nothing')
    detail = models.CharField(max_length=300, blank=True, default='')
    ref = models.CharField(max_length=40, blank=True, default='')
    sent_to = models.CharField(max_length=254, blank=True, default='')
    sent_on = models.DateField(null=True, blank=True)
    follow_up_on = models.DateField(null=True, blank=True)
    # What the member saw once the follow-up came due: '' not yet answered, 'stopped' or 'still_coming'.
    answer = models.CharField(max_length=12, blank=True, default='')
    subject = models.CharField(max_length=200, blank=True, default='')
    body = models.TextField(blank=True, default='')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-happened_on', '-id']

    WORDS = {
        'scam': 'Looks like a scam, nothing written', 'broker_letter': 'The broker\'s letter was sent', 'broker_form': 'The broker\'s form sheet is ready',
        'broker_already': 'The broker already has the request', 'email': 'Stop request emailed', 'letter': 'Printable stop letter ready',
        'repeat': 'Already asked, not sent again', 'waiting': 'Waiting for a signature', 'nothing': 'Nothing written',
    }

    @property
    def outcome_words(self):
        return self.WORDS.get(self.outcome, self.outcome)

    @property
    def acted(self):
        return self.outcome in ('broker_letter', 'broker_form', 'broker_already', 'email', 'letter')
