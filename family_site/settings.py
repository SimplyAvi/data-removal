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
ACCOUNT_ADAPTER = 'family_site.portal.adapter.CodeOnlyAdapter'

# Sign-in is a code mailed to the address, never a password.
ACCOUNT_LOGIN_METHODS = {'email'}
ACCOUNT_SIGNUP_FIELDS = ['email*']
ACCOUNT_LOGIN_BY_CODE_ENABLED = True
ACCOUNT_LOGIN_BY_CODE_REQUIRED = True
ACCOUNT_LOGIN_BY_CODE_TIMEOUT = 10 * 60
ACCOUNT_LOGIN_BY_CODE_MAX_ATTEMPTS = 3
ACCOUNT_LOGIN_BY_CODE_FORMAT = {'length': 6, 'numeric': True, 'dashed': False}
ACCOUNT_EMAIL_VERIFICATION = 'none'
# A stranger who asks for a sign-in code gets no mail: only an address with an account gets one. Sign-up has its own page and code.
ACCOUNT_EMAIL_UNKNOWN_ACCOUNTS = False
ACCOUNT_PREVENT_ENUMERATION = True
ACCOUNT_RATE_LIMITS = {
    'request_login_code': '20/m/ip,3/m/key,10/h/key',
    'login': '30/m/ip',
    'login_failed': '10/m/ip,5/5m/key',
    'signup': '5/m/ip',
    # Sign-up codes are limited like sign-in codes: the mail must not be a way to flood an address.
    'signup_code': '20/m/ip,3/m/key,10/h/key',
}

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
PASSWORD_HASHERS = ['django.contrib.auth.hashers.PBKDF2PasswordHasher']
