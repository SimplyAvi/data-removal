from django.conf import settings
from django.db import models


class Profile(models.Model):
    """What an account may do. The household record (household.json) is the only record of people."""
    ADMINISTRATOR, MEMBER, HELPER, VIEWER = 'administrator', 'member', 'helper', 'viewer'
    ROLES = [(ADMINISTRATOR, 'administrator'), (MEMBER, 'member'), (HELPER, 'helper'), (VIEWER, 'viewer')]
    DIY, WE_HANDLE = 'diy', 'we_handle'

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=14, choices=ROLES)
    # The slug of this account's own person in household.json. Empty until a member has entered their details.
    person_slug = models.CharField(max_length=60, blank=True, default='')
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    # A helper manages the household of the member named here. Removing the member removes the helper.
    helps = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name='helpers')
    # A member's household lets the administrator open its personal details only while this is on or the plan is We handle it.
    shares_with_admin = models.BooleanField(default=False)
    plan = models.CharField(max_length=10, default=DIY)
    # When the person ticked the agreement on the Sign up page. Empty for an account someone invited.
    agreed_at = models.DateTimeField(null=True, blank=True)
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


class Removal(models.Model):
    """One listing found for a person on one people-search site, and what was done to remove it and what a later search showed.

    There is one row per person and site, so a listing that is found again after it went is the same row, started over.
    """
    FOUND, SENT, GONE, STILL, NEEDS_PERSON = 'found', 'sent', 'gone', 'still_listed', 'needs_person'
    # Letter: a letter the letters tool already sent. Pass: the people-search pass fills the site's form. Form: neither tool
    # reaches the site, so a member fills in its own opt-out form and records it.
    LETTER, PASS, FORM = 'letter', 'pass', 'form'

    person_slug = models.CharField(max_length=60, db_index=True)
    site_key = models.CharField(max_length=40)
    site_name = models.CharField(max_length=60)
    route = models.CharField(max_length=6)
    state = models.CharField(max_length=14, default=FOUND)
    found_on = models.DateField()
    found_search = models.CharField(max_length=30)
    listing_url = models.CharField(max_length=500, blank=True, default='')
    # How many times the removal went out, the first time included. The first send plus at most two more.
    sends = models.PositiveIntegerField(default=0)
    sent_on = models.DateField(null=True, blank=True)
    recheck_on = models.DateField(null=True, blank=True)
    # The day a recheck of the site last started (or a resend was tried), so the unattended clock tries a site at most once a day.
    tried_on = models.DateField(null=True, blank=True)
    gone_on = models.DateField(null=True, blank=True)
    # The search that no longer showed the listing: the person's broker search history keeps its page pictures and copies.
    gone_search = models.CharField(max_length=30, blank=True, default='')
    last_search = models.CharField(max_length=30, blank=True, default='')
    detail = models.CharField(max_length=300, blank=True, default='')
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('person_slug', 'site_key')]
        ordering = ['site_name']


class HelperRequest(models.Model):
    """A member's wish to add a second manager. Nothing is mailed and no account exists until the administrator approves."""
    PENDING, APPROVED, DECLINED = 'pending', 'approved', 'declined'
    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='helper_requests')
    email = models.EmailField()
    state = models.CharField(max_length=10, default=PENDING)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created = models.DateTimeField(auto_now_add=True)
    decided = models.DateTimeField(null=True, blank=True)


class Activity(models.Model):
    """One thing that happened, kept for the people allowed to read it. Wording names first names and never carries a code or a letter."""
    kind = models.CharField(max_length=24, db_index=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    actor_email = models.CharField(max_length=254, blank=True, default='')
    # The slug of the person at the head of the household it happened in, and of the person it concerns.
    household = models.CharField(max_length=60, blank=True, default='', db_index=True)
    person_slug = models.CharField(max_length=60, blank=True, default='', db_index=True)
    detail = models.CharField(max_length=300, blank=True, default='')
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created', '-id']


class Confirmation(models.Model):
    """A fresh mailed code that proves the person at the keyboard still owns the mailbox. Only a digest is stored."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='confirmations')
    code_digest = models.CharField(max_length=64)
    created = models.DateTimeField(auto_now_add=True)
    attempts = models.PositiveIntegerField(default=0)


class Setting(models.Model):
    """A value the administrator sets, such as the price of a plan."""
    key = models.CharField(max_length=40, unique=True)
    value = models.CharField(max_length=200, blank=True, default='')


class PendingSignup(models.Model):
    """A Sign up form waiting for its 6-digit code. It is no account: the account and the household exist only after the code is typed.

    Only a digest of the code is kept, and the row ends after the code is accepted, spent or expired.
    """
    first_name = models.CharField(max_length=40)
    email = models.EmailField(db_index=True)
    plan = models.CharField(max_length=10)
    agreed_at = models.DateTimeField()
    code_digest = models.CharField(max_length=64)
    attempts = models.PositiveIntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)


class Refusal(models.Model):
    """One name or address a member was refused because someone else holds it. It limits how many a member can try in a day."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    created = models.DateTimeField(auto_now_add=True)
