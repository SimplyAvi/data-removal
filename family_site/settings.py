"""Django settings. Everything private lives under the household folder, never in the project."""

import os
import secrets

from . import bootstrap

bootstrap.ensure()

from family import paths  # noqa: E402
from .zone import local_zone  # noqa: E402

SITE_DIR = paths.private_dir(paths.data_root() / 'site')
BASE_DIR = bootstrap.ROOT / 'family_site'


def _secret_key():
    file = SITE_DIR / 'secret.key'
    if not file.is_file():
        paths.private_file(file, secrets.token_urlsafe(64))
    return file.read_text(encoding='utf-8').strip()


SECRET_KEY = _secret_key()
DEBUG = False
HOST = '127.0.0.1'
PORT = int(os.environ.get('FAMILY_SITE_PORT', '8765'))
# Links in mail point here. Only the person who later publishes the site changes it.
SITE_URL = os.environ.get('FAMILY_SITE_URL', 'http://' + HOST + ':' + str(PORT))
ALLOWED_HOSTS = ['127.0.0.1', 'localhost']
CSRF_TRUSTED_ORIGINS = [SITE_URL]

INSTALLED_APPS = [
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'allauth',
    'allauth.account',
    'family_site.portal',
]
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'allauth.account.middleware.AccountMiddleware',
    'family_site.portal.middleware.Headers',
    'family_site.portal.policy.RefuseUnguarded',
]
ROOT_URLCONF = 'family_site.urls'
WSGI_APPLICATION = 'family_site.wsgi.application'
TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [BASE_DIR / 'templates'],
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
        'family_site.portal.shell.nav',
        'family_site.portal.shell.confirmation',
    ]},
}]
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': str(SITE_DIR / 'db.sqlite3')}}
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
USE_TZ = True
TIME_ZONE = local_zone()
LANGUAGE_CODE = 'en-us'
STATIC_URL = '/static/'

AUTHENTICATION_BACKENDS = ['allauth.account.auth_backends.AuthenticationBackend']
EMAIL_BACKEND = 'family_site.portal.mail.OperatorMailBackend'
LOGIN_URL = '/sign-in/'
LOGIN_REDIRECT_URL = '/'
ACCOUNT_ADAPTER = 'family_site.portal.adapter.SiteAdapter'
ACCOUNT_FORMS = {'login': 'family_site.portal.account_forms.LoginForm', 'reset_password': 'family_site.portal.account_forms.ResetPasswordForm'}
# No Remember me box: how long a sign-in lasts depends on the role, not on a tick.
ACCOUNT_SESSION_REMEMBER = True

# People type their own password at /sign-in/. A mailed 6-digit code exists only to reset a forgotten one.
ACCOUNT_LOGIN_METHODS = {'email'}
ACCOUNT_SIGNUP_FIELDS = ['email*', 'password1*', 'password2*']
ACCOUNT_LOGIN_BY_CODE_ENABLED = False
ACCOUNT_PASSWORD_RESET_BY_CODE_ENABLED = True
ACCOUNT_PASSWORD_RESET_BY_CODE_TIMEOUT = 10 * 60
ACCOUNT_PASSWORD_RESET_BY_CODE_MAX_ATTEMPTS = 3
ACCOUNT_PASSWORD_RESET_BY_CODE_FORMAT = {'length': 6, 'numeric': True, 'dashed': False}
# After a reset the person signs in again with the new password, and every session of the account ends (portal/security.py).
ACCOUNT_LOGIN_ON_PASSWORD_RESET = False
ACCOUNT_LOGOUT_ON_PASSWORD_CHANGE = True
ACCOUNT_EMAIL_NOTIFICATIONS = True
# A sign-up works at once; its address is confirmed by one press of a mailed link (3 days), and a reset code reaches only a confirmed address.
ACCOUNT_EMAIL_VERIFICATION = 'optional'
ACCOUNT_EMAIL_CONFIRMATION_EXPIRE_DAYS = 3
# A stranger who asks for a reset code gets no mail: only a confirmed address with an account gets one.
ACCOUNT_EMAIL_UNKNOWN_ACCOUNTS = False
ACCOUNT_PREVENT_ENUMERATION = True
ACCOUNT_RATE_LIMITS = {
    'login': '30/m/ip',
    'login_failed': '10/m/ip,5/5m/key',
    'reset_password': '20/m/ip,3/m/key,10/h/key',
    'change_password': '5/m/user',
    'reauthenticate': '10/m/user',
    'signup': '5/m/ip',
}

# NIST SP 800-63B-4 for a password that is the only step: 15 to 64 characters, no composition rules, a refusal list instead.
# Argon2id is first so every new hash uses it; PBKDF2 stays second so a hash made before the change still verifies.
PASSWORD_HASHERS = ['django.contrib.auth.hashers.Argon2PasswordHasher', 'django.contrib.auth.hashers.PBKDF2PasswordHasher']
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 15}},
    {'NAME': 'family_site.portal.passwords.MaximumLength'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'family_site.portal.passwords.PersonalAndSiteWords'},
    {'NAME': 'family_site.portal.passwords.NotLeaked'},
]
# The letters tool's Have I Been Pwned range check. The demo and the tests name a stand-in, so they send nothing.
PASSWORD_LEAK_CHECK = os.environ.get('FAMILY_LEAK_CHECK', 'family_site.portal.passwords.times_leaked')

# The longest a session lasts; a sign-in sets its own length (12 hours for the administrator) in portal/security.py.
SESSION_COOKIE_AGE = 14 * 24 * 3600
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
X_FRAME_OPTIONS = 'DENY'
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
DATA_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
