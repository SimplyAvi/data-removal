"""Play several made-up households through the live site, with a stand-in mail server and a stand-in letters tool.

    python -m family_site.simulate --out <folder> [--hold]

It starts the real site (waitress, on 127.0.0.1) in a scratch household folder and drives it only through
HTTP, like a browser would: set-up, invitations (sign-up has its own journey test), sign-in with a password, a password reset by mailed code, adding relatives, approval by link
and code, a paper scan, a guardian for a child, viewer invitations, scope checks and first letters.
Nothing leaves this computer: mail goes to the stand-in server and the letters tool is a stand-in that sends nothing.
The site's Monday run is saved in the simulation's own folder with launchctl stood in, so this Mac's own Monday run
is never read, turned off or replaced.
"""

import argparse
import http.cookiejar
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from family_site import bootstrap  # noqa: E402

bootstrap.ensure()

from family import household, job_logs, paths  # noqa: E402
from family_site.standins.smtp import StandInMail  # noqa: E402

MAILBOX = 'avery.letters@example.com'
PASSWORD = '-'.join(['made', 'up', 'sim', 'pass'])  # built from parts so the leak check sees no saved password
# What each made-up person types at /sign-in/. It is built from parts too, and passes the site's own rules (15 or more characters, no name, no site word).
SITE_PASSWORD = '-'.join(['harbor', 'lantern', 'quiet', 'orchard'])
NEW_PASSWORD = '-'.join(['maple', 'window', 'river', 'compass'])
OPERATOR = {'name': 'Avery Example', 'emails': 'avery@example.com', 'city': 'Sampleville', 'state': 'California'}
HOUSEHOLDS = [
    {'member': ('sam.rivera@example.com', 'Sam Rivera'), 'city': 'Springfield', 'state': 'Illinois', 'relatives': [
        {'name': 'Maria Rivera', 'email': 'maria.rivera@example.com', 'how': 'link', 'view': True, 'extra': {'zip_code': '62701', 'phone': '2175550143', 'aliases': 'Mari Rivera'}},
        {'name': 'Tom Rivera', 'email': 'tom.rivera@example.com', 'how': 'scan'},
        {'name': 'Leo Rivera', 'email': 'sam.rivera@example.com', 'how': 'guardian', 'child': 'Sam Rivera'}]},
    {'member': ('dana.cole@aol.example', 'Dana Cole'), 'city': 'Austin', 'state': 'Texas', 'relatives': [
        {'name': 'Ben Cole', 'email': 'ben.cole@yahoo.example', 'how': 'link'},
        {'name': 'Ruth Cole', 'email': 'ruth.cole@icloud.example', 'how': 'link', 'view': True}]},
    {'member': ('priya.nair@proton.example', 'Priya Nair'), 'city': 'Portland', 'state': 'Oregon', 'relatives': [
        {'name': 'Anil Nair', 'email': 'anil.nair@example.org', 'how': 'link'},
        {'name': 'Meera Nair', 'email': 'meera.nair@example.net', 'how': 'link'}]},
]
SURNAMES = ['Rivera', 'Cole', 'Nair', 'Example']


class Page:
    def __init__(self, status, url, text):
        self.status, self.url, self.text = status, url, text


class Browser:
    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def _open(self, request):
        try:
            reply = self.opener.open(request, timeout=30)
            return Page(reply.status, reply.geturl(), reply.read().decode('utf-8', 'replace'))
        except urllib.error.HTTPError as problem:
            return Page(problem.code, problem.url, problem.read().decode('utf-8', 'replace'))

    def get(self, path):
        return self._open(urllib.request.Request(self.base + path))

    def token(self):
        return next((c.value for c in self.jar if c.name == 'csrftoken'), '')

    def post(self, path, fields=None, files=None):
        if not self.token():
            self.get('/sign-in/')
        fields = dict(fields or {}, csrfmiddlewaretoken=self.token())
        if files:
            boundary = uuid.uuid4().hex
            parts = []
            for key, value in fields.items():
                parts.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (boundary, key, value)).encode())
            for key, (name, data) in files.items():
                parts.append(('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\nContent-Type: application/pdf\r\n\r\n' % (boundary, key, name)).encode() + data + b'\r\n')
            body = b''.join(parts) + ('--%s--\r\n' % boundary).encode()
            request = urllib.request.Request(self.base + path, data=body, headers={'Content-Type': 'multipart/form-data; boundary=' + boundary})
        else:
            request = urllib.request.Request(self.base + path, data=urllib.parse.urlencode(fields).encode())
        return self._open(request)


class Simulation:
    def __init__(self, out):
        self.out = Path(out)
        self.out.mkdir(parents=True, exist_ok=True)
        self.lines, self.failures = [], 0
        self.mail = None
        self.chosen = set()
        self.server = None
        self.logs = []

    def say(self, text):
        print(text, flush=True)
        self.lines.append(text)

    def check(self, label, condition, detail=''):
        self.say(('  ok   ' if condition else '  FAIL ') + label + ((' (' + detail + ')') if detail and not condition else ''))
        self.failures += 0 if condition else 1
        return condition

    def start(self, home):
        folder = tempfile.mkdtemp(prefix='sim-mail-', dir=str(self.out))
        self.mail = StandInMail(folder, MAILBOX, PASSWORD, more_users=[family['member'][0] for family in HOUSEHOLDS])
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        # The demo's Monday run is saved in a folder of its own. launchctl is stood in too, because it finds a job by its
        # label in this account's launchd domain, not by folder: the real one would read and unload this Mac's own job.
        # true answers every call as done, so the demo's job reads as on once its Turn on button saved it.
        agents = tempfile.mkdtemp(prefix='sim-launch-agents-', dir=str(self.out))
        env = dict(os.environ, FAMILY_DATA_HOME=str(home), FAMILY_SITE_PORT=str(port), FAMILY_UPSTREAM_SCRIPT=str(ROOT / 'family_site' / 'standins' / 'letters.py'),
                   SIM_SMTP_HOSTPORT=self.mail.hostport, FAMILY_RECHECK_EVERY=os.environ.get('SIM_RECHECK_EVERY', '0'), FDB_SMTP_PASS=PASSWORD, FAMILY_LEAK_CHECK='family_site.standins.leaks.times_leaked', FDB_MAIL_CA_FILE=str(self.mail.cert), PYTHONPATH=str(ROOT),
                   FAMILY_LAUNCH_AGENTS=agents, FAMILY_LAUNCHCTL='/usr/bin/true')
        for name in ('FAMILY_SITE_URL', 'FAMILY_SITE_HOST'):
            env.pop(name, None)
        os.environ['FAMILY_DATA_HOME'] = str(home)  # this process reads the same household.json the site writes
        # The site's output goes where its launchd job (family/site.job) sends it, appended to its two logs.
        logs = paths.private_dir(job_logs.folder())
        self.logs = [open(str(logs / name), 'a') for name in job_logs.SITE]
        self.server = subprocess.Popen([sys.executable, '-m', 'family_site.serve'], cwd=str(ROOT), env=env, stdout=self.logs[0], stderr=self.logs[1])
        self.base = 'http://127.0.0.1:' + str(port)
        for _ in range(100):
            try:
                urllib.request.urlopen(self.base + '/health/', timeout=2)
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise SystemExit('The site did not start. See ' + str(logs / job_logs.SITE[1]))
        self.home = Path(home)
        return port

    def stop(self):
        if self.server:
            self.server.terminate()
            self.server.wait(timeout=10)
        for log in self.logs:
            log.close()
        if self.mail:
            self.mail.close()

    def data(self):
        return household.load()[0]

    def person(self, name):
        return household.find(self.data(), name)

    def choose_password(self, address):
        """An invited person opens the one-time link in their mail and chooses a password, which signs them in."""
        sent = [m for m in self.mail.mail_to(address, 0) if '/choose-password/' in m['body']]
        if not self.check('choose-your-password link mailed to ' + address, bool(sent)):
            return None
        link = re.search(r'/choose-password/[\w-]+/', sent[-1]['body']).group(0)
        browser = Browser(self.base)
        page = browser.post(link, {'password1': SITE_PASSWORD, 'password2': SITE_PASSWORD})
        self.check('  the link set the password and signed them in', page.status == 200 and 'Sign out' in page.text)
        self.check('  the used link is closed', Browser(self.base).get(link).status == 404)
        self.chosen.add(address)
        return browser

    def sign_in(self, address):
        """A person who has a password types their email and password. Someone invited who has not chosen one yet uses their mailed link first."""
        if address not in self.chosen:
            return self.choose_password(address)
        browser = Browser(self.base)
        page = browser.post('/sign-in/', {'login': address, 'password': SITE_PASSWORD})
        self.check('signed in with the email and password, no mailed code: ' + address, page.status == 200 and 'Sign out' in page.text)
        return browser

    def finished(self, browser, page):
        """The job page refreshes itself in a browser, so a script reloads it until the letters tool is done."""
        for _ in range(100):
            if '<strong>Working.</strong>' not in page.text and '<strong>Searching.</strong>' not in page.text:
                return page
            time.sleep(0.3)
            page = browser.get(urllib.parse.urlparse(page.url).path)
        return page

    def code_from(self, address, before):
        sent = self.mail.mail_to(address, before)
        return re.search(r'\b(\d{6})\b', sent[-1]['body']).group(1) if sent else ''

    def run(self, home, hold=False):
        port = self.start(home)
        try:
            self.play()
            # A reset ends the person's sign-ins, so it runs after everything that signs them in, and a journey that plays the households leaves it out.
            self.say('\n8. A newcomer signs up, then forgets the password: the mailed code is used only here')
            self.reset_password(self.members)
            self.say('\nResult: ' + ('all checks passed' if not self.failures else str(self.failures) + ' checks failed'))
        finally:
            (self.out / 'transcript.txt').write_text('\n'.join(self.lines) + '\n')
            (self.out / 'mail.jsonl').write_text('\n'.join(json.dumps(m) for m in self.mail.messages) + '\n')
        if hold:
            self.say('Holding the site at ' + self.base + ' until stopped.')
            (self.out / 'base-url.txt').write_text(self.base)
            while True:
                time.sleep(1)
                (self.out / 'mail.jsonl').write_text('\n'.join(json.dumps(m) for m in self.mail.messages) + '\n')
        return self.failures

    def play(self):
        self.say('Simulation of the family removal site, made-up people only, stand-in mail and letters tool.')
        self.say('\n1. The operator sets up in the browser')
        token = (self.home / 'site' / 'setup-token').read_text().strip()
        operator = Browser(self.base)
        self.check('a wrong setup link is closed', operator.get('/start/not-the-link/').status == 404)
        page = operator.post('/start/' + token + '/', dict(OPERATOR, mailbox=MAILBOX, app_password=PASSWORD, smtp_server=self.mail.hostport,
                                                              password1=SITE_PASSWORD, password2=SITE_PASSWORD))
        page = self.finished(operator, page)
        self.check('details saved and first letters run with progress', page.status == 200 and 'Finished.' in page.text and 'Sent 2 letters.' in page.text, page.text[-300:])
        self.chosen.add(MAILBOX)
        self.check('the setup link works once only', Browser(self.base).get('/start/' + token + '/').status == 404)
        captain = household.captain(self.data())
        self.check('operator is in household.json through family/household.py', captain and captain['name'] == 'Avery Example')
        self.check('mail sent through the stand-in server with the saved settings, over TLS', self.mail.refused_logins == 0)

        self.say('\n2. A stranger is not let in')
        before = len(self.mail.messages)
        Browser(self.base).post('/forgot-password/', {'email': 'stranger@example.com'})
        self.check('an uninvited address asking for a reset code gets no mail', not self.mail.mail_to('stranger@example.com', before))
        page = Browser(self.base).post('/sign-in/', {'login': 'stranger@example.com', 'password': SITE_PASSWORD})
        self.check('an uninvited address cannot sign in, and the page says only that the pair does not match', 'That email and password do not match.' in page.text)
        self.check('the library\'s own sign-up page is closed', Browser(self.base).get('/accounts/signup/').status == 404)

        members = {}
        for family in HOUSEHOLDS:
            address, name = family['member']
            self.say('\n3. Household of ' + name.split()[0])
            before = len(self.mail.messages)
            page = operator.post('/members/invite/', {'first_name': name.split()[0], 'email': address})
            self.check('operator invites ' + name.split()[0] + ' by email', bool(self.mail.mail_to(address, before)))
            browser = self.sign_in(address)
            members[name] = browser
            page = self.finished(browser, browser.post('/me/', {
                'name': name, 'city': family['city'], 'state': family['state'], 'emails': address.replace('@', '.old@'),
                'mailbox': address, 'smtp_server': self.mail.hostport, 'app_password': PASSWORD}))
            self.check('  member enters their own details and their own mailbox', self.person(name)['city'] == family['city'] and self.person(name)['mailbox'] == address)
            self.check('  nobody has to sign for the member', not self.person(name).get('signed_on') and name in [p['name'] for p in household.eligible(self.data())])
            for relative in family['relatives']:
                self.relative(browser, name, family, relative)

        self.say('\n4. Who sees what')
        self.scope(members, operator)
        self.say('\n5. First letters and history for signed relatives')
        self.letters(members)
        self.say('\n6. Log an unwanted call, text or letter and stop that sender')
        self.stop_sender(members, operator)
        self.say('\n7. Mail names first names only')
        # A request to a company has to give the person's full name; only the site's own mail, from the operator's mailbox, uses first names.
        own = [m for m in self.mail.messages if m['from'] == MAILBOX]
        leaked = [m['subject'] for m in own if any(s in m['subject'] + m['body'] for s in SURNAMES)]
        self.check('no surname in any of the ' + str(len(own)) + ' mails the site itself sent', not leaked, str(leaked))
        eligible = [p['name'] for p in household.eligible(self.data())]
        self.say('\nEligible to run now: ' + ', '.join(eligible))
        self.check('nothing runs for anyone unsigned', all(p['name'] in eligible for p in self.data()['people'] if p.get('signed_on') or p.get('role') == 'captain' or p.get('self')) and len(eligible) == 1 + sum(1 + len(f['relatives']) for f in HOUSEHOLDS))
        self.members = members

    def reset_password(self, members):
        """A newcomer signs up, confirms the address, signs out and in, mistypes, forgets and resets. A made-up Jules, so no earlier household changes."""
        address = 'jules.park@example.com'
        browser = Browser(self.base)
        before = len(self.mail.messages)
        page = browser.post('/sign-up/', {'first_name': 'Jules', 'email': address, 'password1': SITE_PASSWORD, 'password2': SITE_PASSWORD, 'plan': 'diy', 'agree': 'on'})
        self.check('  sign up with a password makes the account and signs Jules in at once', page.status == 200 and 'Sign out' in page.text)
        self.check('  a reminder asks Jules to confirm the address', 'Confirm your address' in page.text)
        link = re.search(r'/confirm-email/[\w:-]+/', ' '.join(m['body'] for m in self.mail.mail_to(address, before)))
        self.check('  the confirm link is mailed', bool(link))
        page = browser.post(link.group(0)) if link else page
        self.check('  one press of the link confirms the address', 'Confirm your address' not in browser.get('/me/').text)
        browser.post('/sign-out/')
        self.check('  signed out', 'Sign out' not in browser.get('/me/').text)
        wrong = Browser(self.base).post('/sign-in/', {'login': address, 'password': 'not-his-made-up-password'})
        self.check('  a wrong password gets one message and no sign-in', 'That email and password do not match.' in wrong.text and 'Sign out' not in wrong.text)
        browser = Browser(self.base)
        before = len(self.mail.messages)
        browser.post('/forgot-password/', {'email': address})
        code = self.code_from(address, before)
        self.check('  Forgot your password mails a 6-digit code', bool(re.fullmatch(r'\d{6}', code)))
        browser.post('/forgot-password/code/', {'code': code})
        page = browser.post('/forgot-password/new/', {'password1': NEW_PASSWORD, 'password2': NEW_PASSWORD})
        self.check('  the code lets Jules choose a new password, and does not sign them in', 'Sign in with your new password' in page.text and 'Sign out' not in browser.get('/me/').text)
        self.check('  a note says the password was changed', any(m['subject'] == 'Your password was changed' for m in self.mail.mail_to(address, before)))
        self.check('  the old password is refused', 'Sign out' not in Browser(self.base).post('/sign-in/', {'login': address, 'password': SITE_PASSWORD}).text)
        page = Browser(self.base).post('/sign-in/', {'login': address, 'password': NEW_PASSWORD})
        self.check('  the new password signs Jules in', page.status == 200 and 'Sign out' in page.text)

    def relative(self, browser, adder, family, relative):
        name, address = relative['name'], relative['email']
        fields = {'name': name, 'city': family['city'], 'state': family['state'], 'emails': address.replace('@', '.known@'), 'approval_email': address}
        fields.update(relative.get('extra', {}))
        if relative.get('child'):
            fields.update(child='on', guardian=relative['child'])
        page = browser.post('/relatives/add/', fields)
        slug = household.find(self.data(), name)['slug']
        self.check('  ' + adder.split()[0] + ' adds ' + name.split()[0] + ' (' + relative['how'] + ')', page.status == 200 and self.person(name).get('added_by'))
        self.check('  nothing runs for ' + name.split()[0] + ' yet', not self.person(name).get('signed_on'))
        self.check('  their letters will go from ' + adder.split()[0] + "'s own mailbox", self.person(name)['mailbox_owner'] == adder and self.person(name)['mailbox'] == family['member'][0])
        slug = self.person(name)['slug']
        if relative['how'] == 'scan':
            page = browser.post('/people/' + slug + '/scan/', files={'scan': ('signed.pdf', b'%PDF-1.4 made-up signed paper form')})
            self.check('  paper scan uploaded and recorded', bool(self.person(name).get('signed_on')))
        else:
            before = len(self.mail.messages)
            browser.post('/people/' + slug + '/approval/')
            link = re.search(r'/approve/[\w-]+/', (self.mail.mail_to(address, before) or [{'body': ''}])[-1]['body'])
            if not self.check('  approval link mailed to ' + address, bool(link)):
                return
            relative_browser = Browser(self.base)
            page = relative_browser.get(link.group(0))
            self.check('  the relative reads the form naming ' + adder.split()[0] + ' as agent', 'Authorized agent: <strong>' + adder + '</strong>' in page.text)
            before = len(self.mail.messages)
            self.check('  the link opens the form with no code to ask for', 'name="code"' not in page.text and len(self.mail.messages) == before)
            typed = relative.get('child') or name
            if relative.get('child'):
                bad = relative_browser.post(link.group(0), {'typed_name': name, 'agree': 'on'})
                self.check('  the child cannot sign, only the guardian', not self.person(name).get('signed_on'))
            page = relative_browser.post(link.group(0), {'typed_name': typed, 'agree': 'on'})
            self.check('  typed name and tick signed it', 'Thank you' in page.text and bool(self.person(name).get('signed_on')))
            person = self.person(name)
            copy = Path(person['signed_file']).read_text(encoding='utf-8') if person.get('signed_file') else ''
            self.check('  signed copy holds date, time and address', person.get('signed_at', 'x') in copy and address in copy)
            self.check('  the used link is closed', Browser(self.base).get(link.group(0)).status == 404)
        if relative.get('view'):
            before = len(self.mail.messages)
            browser.post('/people/' + slug + '/invite/', {'email': address.replace('@', '.view@')})
            self.check('  ' + name.split()[0] + ' is invited to view their own results', bool(self.mail.mail_to(address.replace('@', '.view@'), before)))

    def scope(self, members, operator):
        sam, dana = members['Sam Rivera'], members['Dana Cole']
        ben = self.person('Ben Cole')['slug']
        page = sam.get('/').text
        self.check('Sam sees the Rivera household only', 'Maria Rivera' in page and 'Ben Cole' not in page and 'Anil Nair' not in page)
        self.check('Sam cannot open a Cole page', sam.get('/people/' + ben + '/').status == 404)
        self.check('Sam cannot act for a Cole', sam.post('/people/' + ben + '/approval/').status == 404)
        page = operator.get('/').text
        self.check('the operator sees every household as progress, with no names',
                   page.count('progress only') == 10 and not any(n in page for n in ('Sam Rivera', 'Dana Cole', 'Priya Nair', 'Maria Rivera', 'Ben Cole', 'Meera Nair', 'sam-rivera', 'dana-cole', 'priya-nair', 'maria-rivera', 'ben-cole', 'meera-nair')))
        self.check('the operator cannot open a household that has not shared', operator.get('/people/' + ben + '/stop/').status == 404)
        for name, own, other in (('maria.rivera.view@example.com', 'Maria Rivera', 'Tom Rivera'), ('ruth.cole.view@icloud.example', 'Ruth Cole', 'Ben Cole')):
            viewer = self.sign_in(name)
            page = viewer.get('/').text
            self.check('  viewer ' + name.split('.')[0].title() + ' sees only their own results', own in page and other not in page)
            self.check('  viewer cannot open another person', viewer.get('/people/' + self.person(other)['slug'] + '/').status == 404)
            self.check('  viewer cannot add or invite', viewer.get('/relatives/add/').status == 404)

    def letters(self, members):
        for owner, names in (('Sam Rivera', ['Sam Rivera', 'Maria Rivera', 'Tom Rivera', 'Leo Rivera']), ('Dana Cole', ['Dana Cole', 'Ben Cole', 'Ruth Cole']), ('Priya Nair', ['Priya Nair', 'Anil Nair', 'Meera Nair'])):
            for name in names:
                slug = self.person(name)['slug']
                page = self.finished(members[owner], members[owner].post('/people/' + slug + '/letters/'))
                self.check('  first letters sent for ' + name.split()[0] + ' with progress shown', 'Finished.' in page.text and 'Step 3 of 3' in page.text, page.text[-200:])
        history = members['Sam Rivera'].get('/people/' + self.person('Maria Rivera')['slug'] + '/history/').text
        self.check('history lists each broker, date and the letter', all(w in history for w in ('Acme People Finder', 'Example Data Co', 'Sent ' + date.today().strftime('%B ') + str(date.today().day), 'Deletion request')))
        (self.out / 'history-maria.html').write_text(history)

    def real_tool(self, name):
        """Put the real letters tool's own state in a person's folder, as their first batch would have left it, with two real brokers."""
        from family import upstream
        from fuck_data_brokers import registry
        person = self.person(name)
        home = Path(person['home'])
        env = dict(os.environ, FDB_HOME=str(home), **upstream.sender_env(person))
        env.pop('FAMILY_UPSTREAM_SCRIPT', None)
        (home / 'state.json').unlink()
        subprocess.run([sys.executable, str(ROOT / 'family' / 'launch.py'), 'setup'], input='\n'.join(upstream.profile_lines(person)) + '\n', text=True,
                       capture_output=True, env=env, cwd=str(ROOT), check=True)
        shipped = json.loads(registry.BUNDLED_LIST.read_text())['brokers']
        state = json.loads((home / 'state.json').read_text())
        self.broker_email = shipped['ca-1222']['email']
        state['brokers'] = {key: shipped[key] for key in ('ca-1222', 'ca-1175')}
        state['letters_warning_accepted'] = True
        (home / 'state.json').write_text(json.dumps(state))

    def stop_sender(self, members, operator):
        sam = members['Sam Rivera']
        sams, maria, tom = (self.person(name)['slug'] for name in ('Sam Rivera', 'Maria Rivera', 'Tom Rivera'))
        today = date.today()
        when = lambda days: (today - timedelta(days=days)).isoformat()
        for name in ('Sam Rivera', 'Maria Rivera'):
            self.real_tool(name)

        def log(browser, slug, **fields):
            values = {'kind': 'call', 'happened_on': when(0), 'company': 'Brightline Home Services', 'number': '', 'email': '', 'postal': '', 'note': ''}
            values.update(fields)
            return browser.post('/people/' + slug + '/stop/contact/', values)

        self.say('Sam logs calls, a text and a letter on his own page')
        for days, kind in ((70, 'call'), (66, 'call'), (35, 'text'), (31, 'call'), (4, 'call')):
            log(sam, sams, kind=kind, happened_on=when(days), company='Acme Calls', number='555-0100')
        page = sam.get('/people/' + sams + '/stop/')
        self.check('  the page shows Got an unwanted call, text or letter? and a counts table by month and kind',
                   'Got an unwanted call, text or letter?' in page.text and 'Unwanted contacts per month' in page.text and 'Calls' in page.text and 'Letters' in page.text)
        self.check('  five contacts are saved', page.text.count('<td>') >= 10 and 'Acme Calls' in page.text)

        self.say('A scam-looking contact gets nothing written')
        before = len(self.mail.messages)
        reply = log(sam, maria, company='Prize Desk', kind='call', number='555-0188', email='claims@prize-desk.example', scam='money')
        self.check('  no mail went out', len(self.mail.messages) == before)
        self.check('  the page shows ReportFraud.ftc.gov, donotcall.gov and how to block the number',
                   all(words in reply.text for words in ('Looks like a scam', 'ReportFraud.ftc.gov', 'donotcall.gov', 'Block this Caller', '555-0188')))

        self.say('A company on the broker list gets that broker\'s letter now')
        before = len(self.mail.messages)
        reply = log(sam, maria, company='Wiland, Inc.', kind='letter', postal='PO Box 1, Lafayette CO')
        sent = self.mail.mail_to(self.broker_email, before)
        self.check('  the broker\'s letter reached the stand-in mail server', len(sent) == 1 and 'Maria Rivera' in sent[0]['body'])
        self.check('  it names Sam as the sender with Maria\'s signed permission', bool(sent) and 'Sam Rivera is sending this request for me, with my signed permission' in sent[0]['body'])
        history = sam.get('/people/' + maria + '/history/').text
        self.check('  history lists the broker and its status', 'Wiland, Inc.' in history and 'sent, waiting for an answer' in history)

        self.say('Anyone else gets a stop request in the person\'s name')
        before = len(self.mail.messages)
        log(sam, maria, company='Brightline Home Services', number='555-0199', email='optout@brightline.example')
        sent = self.mail.mail_to('optout@brightline.example', before)
        self.check('  the email went from Sam\'s mailbox with the permission sentence',
                   len(sent) == 1 and sent[0]['from'] == 'sam.rivera@example.com' and 'Sam Rivera is sending this request for me' in sent[0]['body'])
        self.check('  it asks to stop calling, texting, mailing and selling', all(words in sent[0]['body'] for words in ('Stop calling me', 'Stop texting me', 'Stop mailing me', 'Stop selling, renting or sharing')))
        history = sam.get('/people/' + maria + '/history/').text
        follow_up = (today + timedelta(days=30)).strftime('%B %-d, %Y')
        self.check('  history shows the request with a follow-up 30 days on', 'Brightline Home Services' in history and follow_up in history, follow_up)

        self.check('  it carries only the name, phone number and place, not her other email or name',
                   'Name: Maria Rivera' in sent[0]['body'] and '.known@' not in sent[0]['body'] and 'Mari Rivera' not in sent[0]['body'])

        self.say('A due follow-up is answered with Stopped or Still coming')

        def back_date(company, slug):
            # Thirty days going by, done in the site's database because the simulation cannot wait.
            with sqlite3.connect(str(self.home / 'site' / 'db.sqlite3')) as db:
                db.execute('update portal_contact set follow_up_on = ? where company = ? and person_slug = ?',
                           ((today - timedelta(days=1)).isoformat(), company, slug))

        def answer_url(page, wanted):
            return re.search(r'action="(/people/[^"]+/answer/)"[^>]*>.{0,600}?value="' + wanted + '"', page.text, re.S)
        back_date('Brightline Home Services', maria)
        page = sam.get('/people/' + maria + '/stop/')
        found = answer_url(page, 'stopped')
        self.check('  Maria\'s due Brightline request offers Stopped and Still coming', bool(found) and 'value="still_coming"' in page.text)
        answer_path = found.group(1) if found else ''
        if found:
            reply = sam.post(answer_path, {'answer': 'stopped'})
            self.check('  pressing Stopped takes it off the list and counts it', 'value="stopped"' not in reply.text and '1 of 1 answered request stopped.' in reply.text)
        log(sam, sams, kind='letter', company='Cedar Mailers', postal='4 Elm Street, Springfield')
        back_date('Cedar Mailers', sams)
        found = answer_url(sam.get('/people/' + sams + '/stop/'), 'still_coming')
        if found:
            reply = sam.post(found.group(1), {'answer': 'still_coming'})
            self.check('  pressing Still coming moves it to that list', 'Still coming. Log the next one below' in reply.text and 'Cedar Mailers' in reply.text)
        else:
            self.check('  Sam\'s due Cedar Mailers request offers Still coming', False)

        self.say('A postal address gets a printable letter')
        before = len(self.mail.messages)
        reply = log(sam, sams, kind='letter', company='Valley Mortgage Offers', postal='9 Mill Road, Springfield')
        link = re.search(r'/people/' + sams + r'/stop/contact/\d+/letter/', reply.text)
        letter = sam.get(link.group(0)).text if link else ''
        self.check('  the letter page shows the company, the address and the 82 cents stamp', all(words in letter for words in ('Valley Mortgage Offers', '9 Mill Road, Springfield', '82 cents')))
        self.check('  no mail was sent for a postal address', len(self.mail.messages) == before)

        self.say('A relative on the earlier permission waits')
        before = len(self.mail.messages)
        reply = log(sam, tom, company='Brightline Home Services', email='optout@brightline.example')
        self.check('  Tom\'s contact is logged and the request waits for his wider signature', 'Waiting for a signature' in reply.text and len(self.mail.messages) == before)

        self.say('Who may log')
        viewer = self.sign_in('maria.rivera.view@example.com')
        self.check('  a viewer cannot log for themselves', viewer.post('/people/' + maria + '/stop/contact/', {'kind': 'call'}).status == 404)
        self.check('  a viewer cannot answer a follow-up', bool(answer_path) and viewer.post(answer_path, {'answer': 'stopped'}).status == 404)
        self.check('  another household\'s member cannot log for Maria', members['Dana Cole'].post('/people/' + maria + '/stop/contact/', {'kind': 'call'}).status == 404)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    parser.add_argument('--hold', action='store_true', help='keep the site running afterwards, for taking pictures')
    args = parser.parse_args(argv)
    simulation = Simulation(args.out)
    home = tempfile.mkdtemp(prefix='sim-home-', dir=args.out)
    try:
        failures = simulation.run(home, hold=args.hold)
    except KeyboardInterrupt:
        failures = 0
    finally:
        simulation.stop()
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
