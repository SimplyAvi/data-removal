"""Open broker pages in a real Chrome window on this Mac and keep a copy of what each one showed.

The window is visible because some sites first ask the visitor to confirm they are a person. The search
never answers or gets around such a check: it says so on the job page and in a notification, and waits
while the person answers it in the window. A site that refuses the visit outright is reported as such.
The browser keeps its own profile in the household folder, so a check answered once is not asked again
for a while, and nothing touches the person's everyday Chrome profile.
"""

import os
import queue
import re
import threading
import time

from family import paths
from family.errors import HouseholdError

# Each link to a listing that carries the searched name marks one listing; its text is the largest block
# around the link that holds no other such link. A site's own card selector, where given, is used instead,
# and each card counts once however many listing links it holds.
CARDS = r'''(args) => {
  const pattern = new RegExp(args.pattern);
  const words = (href) => { try { return decodeURIComponent(new URL(href).pathname).toLowerCase().split(/[^a-z']+/).filter(Boolean); } catch (e) { return []; } };
  const named = (href) => { if (!args.firsts.length) return true; const t = words(href); return args.firsts.some(f => t.includes(f)) && args.lasts.some(l => t.includes(l)); };
  const key = (a) => a.href.replace(/[?#].*$/, '');
  const listing = (a) => pattern.test(a.href) && named(a.href);
  const inside = (el) => new Set(Array.from(el.querySelectorAll('a[href]')).filter(listing).map(key));
  const cards = new Map();
  const used = new Set();
  for (const a of Array.from(document.querySelectorAll('a[href]')).filter(listing)) {
    const k = key(a);
    if (cards.has(k)) continue;
    let card = args.card ? a.closest(args.card) : null;
    if (!card) {
      card = a;
      let el = a.parentElement;
      while (el && el !== document.body) {
        if (inside(el).size > 1 || el.innerText.length > 6000) break;
        card = el;
        el = el.parentElement;
      }
    }
    if (used.has(card)) continue;
    used.add(card);
    cards.set(k, card);
  }
  return Array.from(cards.entries()).map(([k, c]) => ({link: k, text: c.innerText.slice(0, 4000)}));
}'''

CHECK = re.compile(r'confirm you are (?:a )?(?:person|human)|verify(?:ing)? (?:that )?you are (?:a )?human|performing security verification|'
                   r'checking your browser|checking if the site connection is secure|checking your connection|are you a robot|'
                   r'press (?:and|&) hold|complete the security check|one quick check|pass a captcha|are you human\?', re.I)
CHECK_TITLES = ('just a moment', 'one moment', 'checking your browser', 'security check', 'are you a robot', 'verify you are human',
                'quick check')
CHECK_URL = re.compile(r'/(?:bot-?check|captcha)\b', re.I)
BLOCKED = re.compile(r'you have been blocked|access denied|request was blocked|verification failed|unusual activity|'
                     r'attention required', re.I)


def state_of(title, text, url):
    """What a page is: 'blocked' (the site refused the visit), 'check' (a person can answer it) or 'read'."""
    if BLOCKED.search(title.casefold() + '\n' + text[:3000]):
        return 'blocked'
    if title.casefold().startswith(CHECK_TITLES) or CHECK.search(text[:3000]) or CHECK_URL.search(url):
        return 'check'
    return 'read'


# Playwright's words when the page it is reading sends itself on to another, as a site's first page does
# when it moves to its check page. Reading again once the new page settles gets the page the site meant.
NAVIGATING = re.compile(r'execution context was destroyed|page is navigating', re.I)
READ_TRIES = 3

SCRIPTS = re.compile(r'<script\b.*?</script\s*>|<noscript\b.*?</noscript\s*>', re.I | re.S)
SHOT_HEIGHT = 6000


def check_wait():
    """Seconds to wait for a person to answer a site's check."""
    value = os.environ.get('FAMILY_SEARCH_CHECK_WAIT', '')
    return int(value) if value.isdigit() else 120


def settle_ms():
    value = os.environ.get('FAMILY_SEARCH_SETTLE_MS', '')
    return int(value) if value.isdigit() else 2500


class Visit:
    """What one page showed: 'read', 'check' (not answered), 'blocked' or 'error', with its text, listings and copies."""

    def __init__(self, url):
        self.url, self.final_url, self.status, self.title, self.text = url, url, None, '', ''
        self.state, self.why, self.cards, self.shot, self.html = 'error', '', [], b'', ''


class Session:
    """One Chrome window for one search. start(), visit() and close() may be called from any one thread.

    The browser runs in a thread of its own. Playwright's sync API marks an asyncio loop as running in the
    thread that uses it, between its calls too, and Django refuses database calls in such a thread; the
    job that runs a search writes its progress to the database, so it must never drive the browser itself.
    Lines for the job page are handed back and written by the calling thread.
    """

    def __init__(self, note=print, alert=None):
        self.note, self.alert = note, alert
        self.playwright = self.context = None
        self.status = None
        self._calls, self._notes = queue.Queue(), queue.Queue()
        self._thread = None

    def _serve(self):
        while True:
            call = self._calls.get()
            if call is None:
                return
            action, reply = call
            try:
                reply.put((True, action()))
            except BaseException as problem:  # handed to the caller, which raises it in its own thread
                reply.put((False, problem))

    def _call(self, action):
        reply = queue.Queue()
        self._calls.put((action, reply))
        while True:
            try:
                done, value = reply.get(timeout=0.5)
            except queue.Empty:
                self._pass_notes()
                continue
            self._pass_notes()
            if done:
                return value
            raise value

    def _pass_notes(self):
        while True:
            try:
                self.note(self._notes.get_nowait())
            except queue.Empty:
                return

    def _say(self, message):
        self._notes.put(message)

    def start(self):
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        try:
            self._call(self._start)
        except BaseException:
            self._calls.put(None)
            raise
        return self

    def visit(self, url, **options):
        return self._call(lambda: self._visit(url, **options))

    def close(self):
        if self._thread is None:
            return
        self._call(self._close)
        self._calls.put(None)
        self._thread.join(timeout=30)
        self._thread = None

    def _start(self):
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError as problem:
            raise HouseholdError('The site is missing its browser package. Run: python3 family.py site install') from problem
        standin = os.environ.get('FAMILY_SEARCH_STANDIN', '')
        options = {'headless': os.environ.get('FAMILY_SEARCH_HEADLESS') == '1', 'viewport': {'width': 1280, 'height': 900}, 'args': []}
        if standin:
            # Tests point every site name at the stand-in brokers on this Mac, so nothing leaves it.
            options['args'].append('--host-resolver-rules=MAP * ' + standin)
            options['ignore_https_errors'] = True
        profile = paths.private_dir(paths.data_root() / 'broker-search' / 'browser')
        self.playwright = sync_playwright().start()
        for channel in ('chrome', None):
            try:
                self.context = self.playwright.chromium.launch_persistent_context(str(profile), channel=channel, **options) if channel else \
                    self.playwright.chromium.launch_persistent_context(str(profile), **options)
                break
            except Error:
                continue
        if self.context is None:
            self._close()
            raise HouseholdError('Chrome could not be started. Install Google Chrome (free, from google.com/chrome) on this Mac, then search again.')

    def _close(self):
        for thing in (self.context, self.playwright):
            try:
                if thing is self.playwright and thing:
                    thing.stop()
                elif thing:
                    thing.close()
            except Exception:  # a browser the person already closed must not stop the record being saved
                pass
        self.context = self.playwright = None

    def _watch(self, page):
        def seen(response):
            if response.request.is_navigation_request() and response.frame == page.main_frame:
                self.status = response.status
        page.on('response', seen)

    def _look(self, page, visit):
        for attempt in range(1, READ_TRIES + 1):
            try:
                visit.title = page.title()
                visit.final_url = page.url
                visit.text = page.inner_text('body') if page.query_selector('body') else ''
                return state_of(visit.title, visit.text, visit.final_url)
            except Exception as problem:
                if attempt == READ_TRIES or not NAVIGATING.search(str(problem)):
                    raise
                self._settle(page)

    def _visit(self, url, *, site, pattern, card='', firsts=(), lasts=()):
        visit = Visit(url)
        page = self.context.new_page()
        self.status = None
        self._watch(page)
        try:
            page.goto(url, wait_until='domcontentloaded', timeout=45000)
            self._settle(page)
            state = self._look(page, visit)
            if state == 'check':
                state = self._wait_for_person(page, visit, site)
            visit.state, visit.status = state, self.status
            if state == 'read' and pattern:
                visit.cards = page.evaluate(CARDS, {'pattern': pattern, 'card': card, 'firsts': list(firsts), 'lasts': list(lasts)})
            self._keep(page, visit)
        except Exception as problem:  # one site's failure is recorded for that site and the search goes on
            visit.state, visit.why = 'error', type(problem).__name__ + ': ' + str(problem).splitlines()[0][:160]
            try:
                self._keep(page, visit)
            except Exception:
                pass
        finally:
            page.close()
        return visit

    def _settle(self, page):
        try:
            page.wait_for_load_state('load', timeout=15000)
        except Exception:
            pass
        page.wait_for_timeout(settle_ms())

    def _wait_for_person(self, page, visit, site):
        wait = check_wait()
        message = site + ' asks you to confirm you are a person. Answer it in the Chrome window the family site opened; the search waits up to ' + \
            (str(wait // 60) + ' minutes' if wait >= 120 else str(wait) + ' seconds') + '.'
        self._say(message)
        if self.alert:
            self.alert(message)
        try:
            page.bring_to_front()
        except Exception:
            pass
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            page.wait_for_timeout(2000)
            try:
                state = self._look(page, visit)
            except Exception:  # the page is navigating after the answer
                continue
            if state != 'check':
                self._settle(page)
                state = self._look(page, visit)
                self._say(site + ': thank you, the check was answered.' if state == 'read' else site + ' still refused the visit.')
                return state
        self._say(site + ': nobody answered the check in time, so this site is marked "could not tell".')
        return 'check'

    def _keep(self, page, visit):
        height = page.evaluate('() => document.documentElement.scrollHeight') or 900
        clip = {'x': 0, 'y': 0, 'width': 1280, 'height': min(int(height), SHOT_HEIGHT)}
        visit.shot = page.screenshot(full_page=True, clip=clip, type='jpeg', quality=70)
        visit.html = SCRIPTS.sub('', page.content())[:3_000_000]
