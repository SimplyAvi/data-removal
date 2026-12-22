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
