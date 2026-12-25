"""The narrated walkthrough of the family site: recorded from the live site in headless Chrome, with a human-sounding voice.

    python -m family_site.tests.walkthrough --out <folder> --video <file.mp4>

Intent (DAR-61, the walkthrough-video part of the family site plan, from the captain's brief): one 3 to 4 minute walkthrough
of the redesigned site with made-up people, narrated with Kokoro-82M (mlx-community/Kokoro-82M-bf16, voice af_heart, already
in the Hugging Face cache on this Mac), H.264 video with one AAC narration track. Run it again whenever the pages change.

How it works: the narration is generated first, so each scene's length is known. The browser then walks the scenes in one
recorded context, and each scene holds until its line has been read. The line for a scene starts when the scene does, so
the picture and the voice stay together even when a page takes longer than planned. Without --video the same walk runs
silently with no narration, which is how the journey test runs it.

Needs the site's packages (python3 family.py site install) and Google Chrome. Narration needs mlx-audio, misaki, phonemizer,
soundfile and ffmpeg. Made-up people only; the stand-in people-search sites and mail server stay on this computer.
"""

import argparse
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from family_site.simulate import MAILBOX, SITE_PASSWORD

from .journey import Journey

VIEW = {'width': 1280, 'height': 720}
VOICE, VOICE_MODEL, SAMPLE_RATE = 'af_heart', 'mlx-community/Kokoro-82M-bf16', 24000
GAP = 0.8  # quiet after each line, so one line does not run into the next
QUIET_SCENE = 1.5  # seconds a scene holds when the walk runs without narration
CHRIS, CHRIS_MAIL = 'Chris Rivera', 'chris.rivera@example.com'
JORDAN, JORDAN_MAIL = 'Jordan Blake', 'jordan.blake@example.com'
MARIA_VIEWER = 'maria.rivera.view@example.com'
FBC = '#removal-fastbackgroundcheck'

# One line per scene, in the order the walk plays them. The keys are the scene names in WalkthroughJourney.
NARRATION = {
    'title': 'This is a walk-through of the family removal site, redesigned. Every person in it is made up. '
             'The site runs on one Mac, and nothing in it is sent to a real company.',
    'front': 'This is the front page. It says plainly what the site does: it asks data brokers to delete a family\'s '
             'personal details, and it shows each step as it happens.',
    'plans': 'The plans page sets out two choices before anyone pays. Do it yourself is free. We handle it is a monthly '
             'price the administrator sets, and choosing it shares the family\'s record with the administrator.',
    'sign_up': 'Signing up asks for a first name, an email address, a password of the person\'s own and a plan. The '
               'agreement is listed, with its box unticked. Until the box is ticked, no account is made.',
    'account': 'The account works at once, and one mailed link confirms the address. The '
               'checkout after it is a stand-in: it charges nothing, and it says so. Then the new member enters their own details.',
    'member_home': 'Sam signs in with his email and his own password. A mailed code is only for a forgotten password. His home opens with one ring: '
                   'how many of the companies asked have deleted what they held. Under it is the one next step, then one card for each person, '
                   'with their own ring and which of the five steps they are on.',
    'add_relative': 'Sam adds a relative, Chris, with the names brokers may already hold. Then he invites Chris, '
                    'which mails the approval link to Chris\'s own address.',
    'sign': 'Chris opens the link, types his full legal name and ticks the box. The site keeps a signed '
            'copy with the date, the time and his address. Nothing runs for Chris until he signs.',
    'search': 'Now Sam opens Maria\'s page and runs the broker search. It checks eight people-search sites. When one asks '
              'whether a person is visiting, a box at the top says so, and the search waits for that answer.',
    'board': 'When the search finishes, each site has its own tile: listed, not listed, or could not tell. The step-by-step '
             'lines are folded away below, for anyone who wants them.',
    'proof': 'Each site that lists Maria gets a removal, and its route is shown on the page. Found, removal sent, gone and '
             'still listed are counted, so the family sees proof, not a promise.',
    'recheck': 'Sam records the form as submitted. Thirty days later the site searches the site again. For this walk-through '
               'the thirty days pass in the site\'s database, because a walk-through cannot wait.',
    'rename': 'Sam edits Maria\'s name to add her middle name. Because she has signed, the site mails her a fresh approval '
              'link, and her letters wait until she signs again.',
    'mailbox': 'The mailbox page keeps each member\'s own sending settings. G-mail, Yahoo, iCloud and AOL work here. '
               'Outlook, Hot-mail and Live are refused for now: they still need Terminal steps, because their Micro-soft '
               'sign-in page is not built yet.',
    'admin': 'The administrator signs in to an overview. Every household appears as progress only: counts and stages, with '
             'no names, unless a family has chosen to share them.',
    'viewer': 'Maria signs in as a relative. She sees only her own page, read only, and nothing of Sam\'s household.',
    'end': 'That is the whole walk-through. Every name was made up, and everything ran on this computer.',
}


def narrate(folder):
    """Kokoro reads each line to its own WAV file. Returns the length of each in seconds."""
    import numpy as np
    import soundfile as sf
    from mlx_audio.tts.utils import load_model

    os.environ.setdefault('HF_HUB_OFFLINE', '1')  # the model is already cached; nothing is downloaded here
    model = load_model(VOICE_MODEL)
    seconds = {}
    for key, text in NARRATION.items():
        audio = np.concatenate([np.array(part.audio, dtype=np.float32)
                                for part in model.generate(text, voice=VOICE, speed=1.0, lang_code='a')])
        sf.write(str(folder / (key + '.wav')), audio, SAMPLE_RATE)
        seconds[key] = len(audio) / SAMPLE_RATE
    return seconds


class WalkthroughJourney(Journey):
    """One walk through the scenes. The class attributes are set by main(); the journey test leaves them empty."""
    clip_seconds = {}  # scene -> narration length, from narrate()
    record_to = None  # folder for the recording, or None to walk without recording
    starts = {}  # scene -> when it began, in seconds from the start of the recording; written to timing.json
    overruns = []  # scenes whose own actions ran past their line

    def test_the_walkthrough_start_to_finish(self):
        self.brokers.list_fastbackgroundcheck()
        context_args = {'viewport': VIEW}
        if self.record_to:
            context_args.update(record_video_dir=str(self.record_to), record_video_size=VIEW)
        self.context = self.chrome.new_context(**context_args)
        self.page = self.context.new_page()
        self.t0 = time.monotonic()
        for key in NARRATION:
            self.starts[key] = round(time.monotonic() - self.t0, 3)
            getattr(self, 'scene_' + key)()
            self.hold(key)
        video = self.page.video.path() if self.record_to else None
        self.context.close()
        if video:
            shutil.move(str(video), str(self.record_to / 'walkthrough.webm'))

    def hold(self, key):
        """Keep the scene on screen until its line has been read; say so if the scene itself ran past it."""
        length = self.clip_seconds.get(key, QUIET_SCENE)
        remaining = self.starts[key] + length + GAP - (time.monotonic() - self.t0)
        if remaining > 0:
            self.page.wait_for_timeout(remaining * 1000)
        elif self.clip_seconds:
            self.overruns.append(key)

    # Helpers that play the same parts a person would press.

    def login(self, address):
        """A person types their email and password, in a browser with no earlier sign-in."""
        if address not in self.sim.chosen:
            self.sim.sign_in(address)
        self.context.clear_cookies()
        page = self.page
        page.goto(self.sim.base + '/sign-in/')
        page.fill('input[name=login]', address)
        page.fill('input[name=password]', SITE_PASSWORD)
        page.click('button[type=submit]')
        page.wait_for_selector('text=Sign out')

    def glide(self, pixels):
        self.page.evaluate('(y) => window.scrollTo({top: y, behavior: "smooth"})', pixels)

    def wait_for_words(self, words, seconds=150):
        """The job page refreshes itself; the walk waits for the words without reloading the page."""
        try:
            self.page.wait_for_function('(words) => document.body.innerText.includes(words)', arg=words, timeout=seconds * 1000)
        except Exception as error:
            text = self.page.inner_text('body')
            raise AssertionError('"' + words + '" never appeared at ' + self.page.url + '. The page ended with:\n' + text[-900:]) from error

    def title_card(self, title, subtitle):
        self.page.set_content(
            '<html><body style="margin:0;height:100vh;display:flex;flex-direction:column;justify-content:center;'
            'align-items:center;font-family:-apple-system,Helvetica,Arial,sans-serif;color:#fff;'
            'background:linear-gradient(120deg,#23157a,#4a2fe0 55%,#6d4aff)">'
            '<div style="font-size:54px;font-weight:700">' + title + '</div>'
            '<div style="font-size:26px;margin-top:14px;opacity:.85">' + subtitle + '</div></body></html>')

    # The scenes. Each one asserts what it shows, so a page that changes fails the walk, not the narration.

    def scene_title(self):
        self.title_card('Family removal site', 'A walkthrough with made-up people')

    def scene_front(self):
        self.page.goto(self.sim.base + '/about/')
        self.assertIn('Take your family off the sites that sell them', self.page.inner_text('body'))
        self.glide(600)

    def scene_plans(self):
        self.page.goto(self.sim.base + '/plans/')
        self.assertIn('We handle it', self.page.inner_text('body'))

    def scene_sign_up(self):
        page = self.page
        page.goto(self.sim.base + '/sign-up/')
        page.fill('#id_first_name', 'Jordan')
        page.fill('#id_email', JORDAN_MAIL)
        page.fill('input[name=password1]', SITE_PASSWORD)
        page.fill('input[name=password2]', SITE_PASSWORD)
        page.click('label:has-text("We handle it")')
        before = len(self.sim.mail.messages)
        page.click('button:has-text("Create my account")')
        self.assertIn('Tick the box', page.inner_text('body'))
        self.assertEqual(self.sim.mail.mail_to(JORDAN_MAIL, before), [])
        page.check('input[name=agree]')
        page.fill('input[name=password1]', SITE_PASSWORD)
        page.fill('input[name=password2]', SITE_PASSWORD)

    def scene_account(self):
        page = self.page
        page.click('button:has-text("Create my account")')
        page.wait_for_selector('text=Nothing is charged')
        page.click('button:has-text("Continue without paying")')
        page.wait_for_selector('input[name=mailbox]')
        page.fill('input[name=name]', JORDAN)
        page.fill('input[name=city]', 'Sampleville')
        page.fill('input[name=state]', 'California')
        page.fill('input[name=emails]', 'jordan.old@example.com')
        page.fill('input[name=mailbox]', JORDAN_MAIL)
        page.fill('input[name=smtp_server]', self.sim.mail.hostport)
        page.fill('input[name=app_password]', 'stand-in-app-password-1')
        page.click('button[type=submit]')
        self.wait_for_words('Finished.')

    def scene_member_home(self):
        self.login('sam.rivera@example.com')
        self.assertIn('Good', self.page.inner_text('.hero h1'))
        self.assertIn('next for you', self.page.inner_text('.next').lower())

    def scene_add_relative(self):
        page = self.page
        page.goto(self.sim.base + '/relatives/add/')
        page.fill('input[name=name]', CHRIS)
        page.fill('input[name=city]', 'Springfield')
        page.fill('input[name=state]', 'Illinois')
        page.fill('input[name=emails]', 'chris.old@example.com')
        page.fill('input[name=approval_email]', CHRIS_MAIL)
        page.click('button[type=submit]')
        page.wait_for_selector('text=' + CHRIS)
        self.before_link = len(self.sim.mail.messages)
        page.click('button:has-text("Mail the approval link")')
        self.assertTrue(self.sim.mail.mail_to(CHRIS_MAIL, self.before_link), 'the approval link was not mailed')

    def scene_sign(self):
        page = self.page
        self.context.clear_cookies()
        link = self.sim.mail.mail_to(CHRIS_MAIL, self.before_link)[-1]['body']
        page.goto(self.sim.base + re.search(r'/approve/[\w-]+/', link).group(0))
        page.fill('input[name=typed_name]', CHRIS)
        page.check('input[name=agree]')
        page.click('button:has-text("Sign")')
        page.wait_for_selector('text=Thank you')

    def scene_search(self):
        self.login('sam.rivera@example.com')
        page = self.page
        page.goto(self.sim.base + self.path())
        self.open_step(page, 3)
        page.click('text=Search the brokers now')
        self.wait_for_words('TruePeopleSearch asks you to confirm you are a person.')
        self.assertIn("Answer TruePeopleSearch's check in Chrome", page.inner_text('.next'))
        self.brokers.answer_check()
        self.wait_for_words('Finished.')

    def scene_board(self):
        page = self.page
        self.assertEqual(page.locator('.board .site').count(), 8)
        page.locator('.board').scroll_into_view_if_needed()

    def scene_proof(self):
        page = self.page
        page.goto(self.sim.base + self.path())
        self.open_step(page, 4)
        self.assertIn('found', page.locator('#removals').inner_text())
        page.locator('#removals').scroll_into_view_if_needed()

    def scene_recheck(self):
        page = self.page
        page.goto(self.sim.base + self.path())
        self.open_step(page, 4)
        page.click(FBC + ' summary')
        page.click(FBC + ' button:has-text("I submitted it")')
        self.assertIn('Recorded the FastBackgroundCheck form as submitted for Maria.', page.inner_text('body'))
        with closing(sqlite3.connect(str(self.sim.home / 'site' / 'db.sqlite3'))) as db, db:
            db.execute('update portal_removal set recheck_on = ? where site_key = ? and person_slug = ?',
                       ((date.today() - timedelta(days=1)).isoformat(), 'fastbackgroundcheck', self.maria_slug))
        page.goto(self.sim.base + self.path())
        self.open_step(page, 4)
        page.click('button:has-text("due now")')
        self.wait_for_words('Finished.')
        page.goto(self.sim.base + self.path())
        self.open_step(page, 4)

    def scene_rename(self):
        page = self.page
        page.goto(self.sim.base + self.path('edit/'))
        page.fill('input[name=name]', 'Maria Lucia Rivera')
        page.click('button:has-text("Save")')
        self.wait_for_words('was mailed a new approval link')

    def scene_mailbox(self):
        page = self.page
        self.page.goto(self.sim.base + '/me/mailbox/')
        self.assertIn('Letters go from your own mailbox', self.page.inner_text('body'))

    def scene_admin(self):
        self.login(MAILBOX)
        self.page.goto(self.sim.base + '/')
        self.assertIn('ADMINISTRATOR', self.page.inner_text('.hero .badge').upper())
        self.page.click('.family details.fold > summary')
        self.assertIn('progress only', self.page.inner_text('.family'))

    def scene_viewer(self):
        self.login(MARIA_VIEWER)
        self.page.goto(self.sim.base + '/')
        self.assertIn('here is where your details stand', self.page.inner_text('.hero h1'))
        self.assertNotIn('Sam Rivera', self.page.inner_text('body'))

    def scene_end(self):
        self.title_card('Thank you', 'Made-up people, on one computer')

def mux(folder, video, seconds, starts, out):
    """Build the H.264 video with one AAC track: each line starts at the moment its scene did."""
    webm = folder / 'walkthrough.webm'
    silent = folder / 'picture.mp4'
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', str(webm), '-vf', 'fps=24,format=yuv420p',
                    '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-movflags', '+faststart', '-an', str(silent)], check=True)
    inputs, parts = [], []
    for index, key in enumerate(NARRATION):
        inputs += ['-i', str(folder / 'voice' / (key + '.wav'))]
        delay = int(round(starts[key] * 1000))
        parts.append('[%d:a]adelay=%d|%d,volume=1.0[a%d]' % (index + 1, delay, delay, index))
    mix = ''.join('[a%d]' % index for index in range(len(NARRATION)))
    graph = ';'.join(parts) + ';' + mix + 'amix=inputs=%d:normalize=0:dropout_transition=0[voice]' % len(NARRATION)
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', str(silent)] + inputs +
                   ['-filter_complex', graph, '-map', '0:v', '-map', '[voice]', '-c:v', 'copy',
                    '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', str(video)], check=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--out', required=True, help='a scratch folder for the narration, timing and recording')
    parser.add_argument('--video', help='where the finished H.264 video goes; without it the walk runs silently')
    args = parser.parse_args(argv)
    folder = Path(args.out)
    folder.mkdir(parents=True, exist_ok=True)
    seconds = {}
    if args.video:
        (folder / 'voice').mkdir(exist_ok=True)
        seconds = narrate(folder / 'voice')
        WalkthroughJourney.clip_seconds = seconds
        WalkthroughJourney.record_to = folder
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(WalkthroughJourney)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        return 1
    if args.video:
        starts = dict(WalkthroughJourney.starts)
        (folder / 'timing.json').write_text(repr({'starts': starts, 'seconds': seconds}))
        mux(folder, Path(args.video), seconds, starts, args.video)
        print('scenes that ran past their line: ' + (', '.join(WalkthroughJourney.overruns) or 'none'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
