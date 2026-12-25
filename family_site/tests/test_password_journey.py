"""A new person's passwords, walked in a real browser against the live site.

Intent (the captain's words): "I think they should don't need the code. The code should only be for reset of the
password. They should be able to type in their own password." A stranger signs up with a password of their own,
confirms the address with one press, signs out and in again with the password, is told so by one message when they
mistype, forgets it, resets it with the 6-digit code read from the stand-in mail, finds the old password refused and
the new one working, and when their sign-in is older than 15 minutes is asked for the password again, not a code,
before Stop and delete. Made-up people only; the leak check and the mail are stand-ins.
Set FAMILY_JOURNEY_SHOTS to a folder to keep a picture of each page.
"""

import os
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from family_site.simulate import SITE_PASSWORD

from .journey import Journey

ROBIN_MAIL = 'robin.vale@example.com'
NEW_PASSWORD = '-'.join(['copper', 'meadow', 'slow', 'harbor', 'light'])
ROOT = Path(__file__).resolve().parents[2]


class PasswordJourney(Journey):
    def shot(self, page, name):
        folder = os.environ.get('FAMILY_JOURNEY_SHOTS')
        if folder:
            page.screenshot(path=str(Path(folder) / (name + '.png')), full_page=True)

    def go_stale(self):
        """The site's own session says the sign-in is 16 minutes old; waiting that long would add nothing to the check."""
        script = ('import django, os, time\n'
                  'django.setup()\n'
                  'from django.contrib.sessions.backends.db import SessionStore\n'
                  'from django.contrib.sessions.models import Session\n'
                  'for row in Session.objects.all():\n'
                  '    store = SessionStore(session_key=row.session_key)\n'
                  '    if "signed_in_at" in store and store["_auth_user_id"] == os.environ["WHO"]:\n'
                  '        store["signed_in_at"] = time.time() - 16 * 60\n'
                  '        store.save()\n')
        who = self.user_id()
        done = subprocess.run([sys.executable, '-c', script], cwd=str(ROOT), capture_output=True, text=True,
                              env=dict(os.environ, DJANGO_SETTINGS_MODULE='family_site.settings', WHO=str(who), PYTHONPATH=str(ROOT)))
        self.assertEqual(done.returncode, 0, done.stderr)

    def user_id(self):
        with closing(sqlite3.connect(str(self.sim.home / 'site' / 'db.sqlite3'))) as db:
            return db.execute('select id from auth_user where email = ?', (ROBIN_MAIL,)).fetchone()[0]

    def test_sign_up_sign_in_forgot_reset_and_the_password_again_for_a_big_change(self):
        video = os.environ.get('FAMILY_JOURNEY_VIDEO')
        size = {'width': 1280, 'height': 720}
        if video:
            # A recording is finished only when its context closes.
            context = self.chrome.new_context(record_video_dir=video, record_video_size=size, viewport=size)
            self.addCleanup(context.close)
            page = context.new_page()
        else:
            page = self.chrome.new_page(viewport=size)

        # Sign up with a password of their own: the account works at once, and one mailed link confirms the address.
        before = len(self.sim.mail.messages)
        page.goto(self.sim.base + '/sign-up/')
        page.fill('#id_first_name', 'Robin')
        page.fill('#id_email', ROBIN_MAIL)
        page.fill('input[name=password1]', SITE_PASSWORD)
        page.fill('input[name=password2]', SITE_PASSWORD)
        page.check('input[name=agree]')
        self.shot(page, 'p1-sign-up')
        page.click('button:has-text("Create my account")')
        page.wait_for_selector('text=Nothing is charged')
        page.click('button:has-text("Continue without paying")')
        page.wait_for_selector('text=Sign out')
        self.assertIn('Confirm your address', page.inner_text('body'))
        ratio = page.evaluate('''() => {
            const rgb = (value) => value.match(/[\\d.]+/g).slice(0, 3).map(Number);
            const light = (value) => { const [r, g, b] = rgb(value).map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * r + .7152 * g + .0722 * b; };
            const box = document.querySelector('.callout.plainbox');
            const [a, b] = [light(getComputedStyle(box.querySelector('a')).color), light(getComputedStyle(box).backgroundColor)].sort((x, y) => y - x);
            return (a + .05) / (b + .05); }''')
        self.assertGreaterEqual(ratio, 4.5, 'the Mail it again link is unreadable on the confirm-your-address banner: contrast %.1f to 1' % ratio)
        mails = self.sim.mail.mail_to(ROBIN_MAIL, before)
        self.assertEqual([m['subject'] for m in mails], ['Confirm your email address'])
        page.goto(self.sim.base + re.search(r'/confirm-email/[\w:-]+/', mails[0]['body']).group(0))
        page.click('button:has-text("Yes, confirm it")')
        page.goto(self.sim.base + '/me/')
        self.assertNotIn('Confirm your address', page.inner_text('body'))

        # Sign out, then sign in with the password: no mail is sent. A mistyped one gets one plain message.
        page.click('button:has-text("Sign out")')
        before = len(self.sim.mail.messages)
        page.goto(self.sim.base + '/sign-in/')
        page.fill('input[name=login]', ROBIN_MAIL)
        page.fill('input[name=password]', 'not-the-password-i-made')
        page.click('button[type=submit]')
        self.assertIn('That email and password do not match.', page.inner_text('body'))
        self.shot(page, 'p2-wrong-password')
        page.fill('input[name=login]', ROBIN_MAIL)
        page.fill('input[name=password]', SITE_PASSWORD)
        page.click('button[type=submit]')
        page.wait_for_selector('text=Sign out')
        self.assertEqual(self.sim.mail.mail_to(ROBIN_MAIL, before), [])

        # Forgot it: the 6-digit code from the stand-in mail resets the password, signs nobody in and ends the other sign-ins.
        page.click('button:has-text("Sign out")')
        page.goto(self.sim.base + '/forgot-password/')
        page.fill('input[name=email]', ROBIN_MAIL)
        page.click('button:has-text("Mail me a code")')
        page.wait_for_selector('input[name=code]')
        self.shot(page, 'p3-code')
        code = self.sim.code_from(ROBIN_MAIL, before)
        self.assertRegex(code, r'^\d{6}$')
        page.fill('input[name=code]', code)
        page.click('button:has-text("Check the code")')
        page.wait_for_selector('input[name=password1]')
        page.fill('input[name=password1]', NEW_PASSWORD)
        page.fill('input[name=password2]', NEW_PASSWORD)
        page.click('button:has-text("Save my new password")')
        page.wait_for_selector('text=Sign in with your new password')
        self.shot(page, 'p4-reset-done')
        self.assertIn('Your password was changed', [m['subject'] for m in self.sim.mail.mail_to(ROBIN_MAIL, before)])
        page.goto(self.sim.base + '/me/')
        self.assertIn('/sign-in/', page.url)

        # The old password is refused and the new one works.
        page.fill('input[name=login]', ROBIN_MAIL)
        page.fill('input[name=password]', SITE_PASSWORD)
        page.click('button[type=submit]')
        self.assertIn('That email and password do not match.', page.inner_text('body'))
        page.fill('input[name=login]', ROBIN_MAIL)
        page.fill('input[name=password]', NEW_PASSWORD)
        page.click('button[type=submit]')
        page.wait_for_selector('text=Sign out')

        # A sign-in older than 15 minutes is asked for the password again, not a code, before Stop and delete.
        self.go_stale()
        before = len(self.sim.mail.messages)
        page.goto(self.sim.base + '/leave/')
        page.check('input[name=confirm]')
        page.click('button:has-text("Stop and delete everything")')
        page.wait_for_selector('input[name=password]')
        self.assertIn('/confirm/', page.url)
        self.shot(page, 'p5-password-again')
        page.fill('input[name=password]', 'not-the-password-i-made')
        page.click('button:has-text("Confirm")')
        self.assertIn('That password is not right.', page.inner_text('body'))
        page.fill('input[name=password]', NEW_PASSWORD)
        page.click('button:has-text("Confirm")')
        self.assertNotIn('/confirm/', page.url)
        self.assertEqual(self.sim.mail.mail_to(ROBIN_MAIL, before), [], 'no code is mailed to confirm a change')
