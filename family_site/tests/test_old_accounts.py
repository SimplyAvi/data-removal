"""An account made before passwords reaches its first password through Forgot your password.

Intent (the approved plan, and a review finding): the household's own administrator account and every member made
while sign-in was by mailed code have no password. Migration 0010 counts their address as confirmed, so a reset code
reaches them, they choose a password with it, and they sign in with it.
"""

import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, TransactionTestCase, override_settings

from .support import PASSWORD, _SETTINGS, code_in

User = get_user_model()

def account_leaf():
    """allauth's own latest migration: a real install has it applied, so the scenario never runs on an older schema."""
    return MigrationExecutor(connection).loader.graph.leaf_nodes('account')[0]


BEFORE = lambda: [('portal', '0009_drop_refusal_limit'), account_leaf()]  # noqa: E731
AFTER = lambda: [('portal', '0010_password_sign_in'), account_leaf()]  # noqa: E731


@override_settings(**_SETTINGS)
class AnAccountFromTheCodeEra(TransactionTestCase):
    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def test_it_gets_a_reset_code_chooses_a_first_password_and_signs_in(self):
        cache.clear()
        old = self.migrate(BEFORE())
        self.addCleanup(self.migrate, MigrationExecutor(connection).loader.graph.leaf_nodes())
        user = old.get_model('auth', 'User').objects.create(username='old.member@example.com', email='old.member@example.com', password='!')
        old.get_model('portal', 'Profile').objects.create(user=user, role='member')
        old.get_model('account', 'EmailAddress').objects.create(user=user, email='old.member@example.com', primary=True, verified=False)
        self.migrate(AFTER())

        client = Client()
        self.assertEqual(client.post('/sign-in/', {'login': 'old.member@example.com', 'password': PASSWORD}).status_code, 200)
        client.post('/forgot-password/', {'email': 'old.member@example.com'})
        self.assertEqual([m.to for m in mail.outbox], [['old.member@example.com']])
        client.post('/forgot-password/code/', {'code': code_in(mail.outbox[0])})
        client.post('/forgot-password/new/', {'password1': PASSWORD, 'password2': PASSWORD})
        reply = Client().post('/sign-in/', {'login': 'old.member@example.com', 'password': PASSWORD})
        self.assertEqual(reply.status_code, 302)
        self.assertTrue(User.objects.get(email='old.member@example.com').password.startswith('argon2$argon2id$'))
