from datetime import date, timedelta

from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from family import contacts, household, stop

from . import passwords


def _split(text):
    return [part.strip() for part in text.replace('\n', ',').split(',') if part.strip()]


class PasswordForm(forms.Form):
    """Two typed copies of a new password, checked by the rules in passwords.py. The page runs no script, so there is no show-password button."""
    password1 = forms.CharField(label='Choose a password', strip=False, widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
                                help_text='At least ' + str(passwords.MINIMUM) + ' characters. A short sentence, or three or four unrelated words, is easy to remember. Your browser can also make one and keep it.')
    password2 = forms.CharField(label='Type it again', strip=False, widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))

    def person(self):
        """The account the password is for, so it can refuse the person's own name and address."""
        return None

    def clean(self):
        data = super().clean()
        first, second = data.get('password1'), data.get('password2')
        if first is None:
            return data
        if second is not None and first != second:
            self.add_error('password2', 'The two passwords are not the same.')
        try:
            validate_password(first, self.person())
        except ValidationError as refused:
            self.add_error('password1', refused)
        return data


class RelativeForm(forms.Form):
    name = forms.CharField(label='Full legal name', max_length=120)
    city = forms.CharField(max_length=80)
    state = forms.CharField(label='State', max_length=40, help_text='A US state or DC, such as California or CA')
    zip_code = forms.CharField(label='ZIP code', max_length=10, required=False)
    phone = forms.CharField(label='Phone (10 digits)', max_length=20, required=False)
    aliases = forms.CharField(label='Other names used, separated by commas', required=False, max_length=300)
    emails = forms.CharField(label='Emails brokers may already know, separated by commas', max_length=300)
    approval_email = forms.EmailField(label='Email that gets the approval link', help_text='For a child, the parent or guardian\'s address')
    child = forms.BooleanField(label='Under 18: a parent or guardian approves', required=False)
    guardian = forms.CharField(label='Parent or guardian\'s full name (child only)', required=False, max_length=120)

    def cleaned_lists(self):
        return _split(self.cleaned_data['emails']), _split(self.cleaned_data['aliases'])


class SelfForm(forms.Form):
    name = forms.CharField(label='Your full legal name', max_length=120)
    city = forms.CharField(max_length=80)
    state = forms.CharField(label='State', max_length=40)
    zip_code = forms.CharField(label='ZIP code', max_length=10, required=False)
    phone = forms.CharField(label='Phone (10 digits)', max_length=20, required=False)
    aliases = forms.CharField(label='Other names used, separated by commas', required=False, max_length=300)
    emails = forms.CharField(label='Emails brokers may already know, separated by commas', max_length=300)
    mailbox = forms.EmailField(label='The mailbox your removal letters, and your relatives\' letters, are sent from', help_text='Any provider: Gmail, Yahoo, iCloud, AOL or another')
    smtp_server = forms.CharField(label='Sending server (only for a provider the tool does not know)', required=False, max_length=120)
    privacy_only = forms.BooleanField(label='This mailbox is new and used only for these requests', required=False)
    app_password = forms.CharField(label='App password for the mailbox', widget=forms.PasswordInput(render_value=False), max_length=200,
                                   help_text='Saved in the Keychain by the letters tool. Not kept by this site.')


class MailboxForm(forms.Form):
    smtp_server = forms.CharField(label='Sending server (only for a provider the tool does not know)', required=False, max_length=120)
    app_password = forms.CharField(label='App password for the mailbox', widget=forms.PasswordInput(render_value=False), max_length=200,
                                   help_text='Saved in the Keychain by the letters tool. Not kept by this site.')


class InviteMemberForm(forms.Form):
    first_name = forms.CharField(label='Their first name', max_length=40)
    email = forms.EmailField(label='Their email address')


class InviteViewerForm(forms.Form):
    email = forms.EmailField(label='Their email address')


class ScanForm(forms.Form):
    scan = forms.FileField(label='Signed paper form (PDF or picture)')
    wider = forms.BooleanField(label='The scan shows “Permission wording number: ” followed by the current number (2)', required=False)


class SignForm(forms.Form):
    typed_name = forms.CharField(label='Type your full legal name', max_length=120)
    agree = forms.BooleanField(label='I have read this permission and I intend to sign it electronically', required=False)


class SetupForm(PasswordForm):
    name = forms.CharField(label='Your full legal name', max_length=120)
    emails = forms.CharField(label='Your email addresses brokers may already know, separated by commas', max_length=300)
    city = forms.CharField(max_length=80)
    state = forms.CharField(label='State', max_length=40, help_text='A US state or DC, such as California or CA')
    zip_code = forms.CharField(label='ZIP code', max_length=10, required=False)
    phone = forms.CharField(label='Phone (10 digits)', max_length=20, required=False)
    aliases = forms.CharField(label='Other names used, separated by commas', required=False, max_length=300)
    mailbox = forms.EmailField(label='The mailbox the removal letters are sent from', help_text='Any provider: Gmail, Yahoo, iCloud, AOL or another')
    smtp_server = forms.CharField(label='Sending server (only for a provider the tool does not know)', required=False, max_length=120)
    privacy_only = forms.BooleanField(label='This mailbox is new and used only for these requests', required=False)
    app_password = forms.CharField(label='App password for the mailbox', widget=forms.PasswordInput(render_value=False), max_length=200,
                                   help_text='Saved in the Keychain by the letters tool. Not kept by this site.')

    field_order = ['name', 'emails', 'city', 'state', 'zip_code', 'phone', 'aliases', 'mailbox', 'smtp_server', 'privacy_only', 'app_password', 'password1', 'password2']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Two different secrets on one page: the mailbox's app password stays with the letters tool, this one opens the site.
        self.fields['password1'].label = 'A password for this site'
        self.fields['password1'].help_text = ('This one signs you in here, apart from the mailbox app password above. At least ' + str(passwords.MINIMUM)
                                              + ' characters. It is kept only as a scrambled form (Argon2id).')

    def person(self):
        from django.contrib.auth import get_user_model
        return get_user_model()(email=self.cleaned_data.get('mailbox', ''), first_name=(self.cleaned_data.get('name') or '').split(' ')[0])


class EditForm(forms.Form):
    name = forms.CharField(label='Full legal name', max_length=120)
    city = forms.CharField(max_length=80)
    state = forms.CharField(label='State', max_length=40)
    zip_code = forms.CharField(label='ZIP code', max_length=10, required=False)
    phone = forms.CharField(label='Phone (10 digits)', max_length=20, required=False)
    aliases = forms.CharField(label='Other names used, separated by commas', required=False, max_length=300)
    emails = forms.CharField(label='Emails brokers may already know, separated by commas', max_length=300)
    approval_email = forms.EmailField(label='Email that gets the approval link', required=False)


class StopProfileForm(forms.Form):
    carrier = forms.ChoiceField(label='Phone carrier', required=False, choices=[('', 'Not sure')] + list(stop.CARRIERS.items()))
    phone_os = forms.ChoiceField(label='Their phone', required=False, choices=[('', 'Not sure, or both')] + list(stop.OSES.items()))
    landline = forms.BooleanField(label='They also have a landline', required=False)
    mail_for = forms.ChoiceField(label='The mail is for', required=False, choices=list(stop.MAIL_FOR.items()))


class ContactForm(forms.Form):
    kind = forms.ChoiceField(label='What came', choices=[('', 'Choose')] + list(contacts.KINDS.items()))
    happened_on = forms.DateField(label='The date', widget=forms.DateInput(attrs={'type': 'date'}))
    company = forms.CharField(label='The company\'s name', max_length=120, help_text='As the caller said it, or as printed on the envelope')
    number = forms.CharField(label='Its phone number (optional)', max_length=40, required=False)
    email = forms.CharField(label='Its email address (optional)', max_length=254, required=False)
    postal = forms.CharField(label='Its postal address (optional)', max_length=300, required=False, help_text='From the envelope or the letter')
    scam = forms.MultipleChoiceField(label='Did they do any of these?', required=False, choices=list(contacts.SCAM_FLAGS.items()),
                                     widget=forms.CheckboxSelectMultiple)
    note = forms.CharField(label='What they said (optional)', max_length=300, required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def clean_happened_on(self):
        day = self.cleaned_data['happened_on']
        today = date.fromisoformat(household.today())
        if day > today:
            raise forms.ValidationError('That date is in the future.')
        if day < today - timedelta(days=730):
            raise forms.ValidationError('That is more than two years ago. Log something more recent.')
        return day

    def clean_company(self):
        name = contacts.clean_line(self.cleaned_data['company'])
        if not name:
            raise forms.ValidationError('Enter the company\'s name.')
        return name

    def clean(self):
        data = super().clean()
        for name in ('number', 'email', 'postal', 'note'):
            if name in data:
                data[name] = contacts.clean_line(data[name], 300) if name == 'postal' else contacts.clean_line(data[name], 300 if name == 'note' else 254)
        return data


class PastAddressesForm(forms.Form):
    addresses = forms.CharField(label='Past addresses, one per line', required=False, max_length=6000,
                                widget=forms.Textarea(attrs={'rows': 8}),
                                help_text='Street, city, state and ZIP, such as 1208 S Walnut St, Springfield, IL 62704')
