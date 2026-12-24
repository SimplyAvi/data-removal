"""The people-search tool's config: built from household.json, written encrypted, never left in plaintext."""

import json
import re
import subprocess

from . import household, paths, ps_install, ps_keys
from .errors import HouseholdError

ZIP = re.compile(r'^\d{5}(-\d{4})?$')
NO_ONE = 'No one can run yet. Set yourself up, and record a signed form for each relative.'


def clean_zip(text):
    text = text.strip()
    if not ZIP.fullmatch(text):
        raise HouseholdError('Enter a 5-digit ZIP code, such as 94105.')
    return text


def clean_phone(text):
    digits = re.sub(r'\D', '', text)
    if len(digits) == 11 and digits.startswith('1'):
        digits = digits[1:]
    if len(digits) != 10:
        raise HouseholdError('Enter a 10-digit US phone number.')
    return digits


def phone_formatted(digits):
    return '(' + digits[:3] + ') ' + digits[3:6] + '-' + digits[6:]


def split_name(name):
    parts = name.split()
    if len(parts) < 2:
        raise HouseholdError('The people-search tool needs a first and a last name for ' + name + '.')
    return parts[0], parts[-1]


def person_entry(person):
    if not person.get('zip'):
        raise HouseholdError(person['name'] + ' has no ZIP. Run: python3 family.py setup --name "' + person['name'] + '"')
    from fuck_data_brokers import coverage
    code = coverage.state_code(person['state'])
    if not code:
        raise HouseholdError('Enter a US state or DC for ' + person['name'] + '.')
    first, last = split_name(person['name'])
    entry = {
        'firstName': first, 'lastName': last, 'fullName': person['name'],
        'aliases': list(person.get('aliases') or []),
        'city': person['city'], 'country': 'US', 'state': code, 'zip': person['zip'],
        'email': person['mailbox'],
    }
    # Someone with no phone (a child, say) is left without one; the tool skips phone-keyed forms itself.
    if person.get('phone'):
        entry.update(phone=person['phone'], phoneFormatted=phone_formatted(person['phone']))
    return entry


def build(people):
    """The config object. CAPTCHAs are answered by hand, in a visible browser, with no solver.

    A pass gives it one person at a time (prepare): with more than one, the tool keys its records by first and last
    name only, which two different people can share (ps_state)."""
    if not people:
        raise HouseholdError(NO_ONE)
    return {
        'persons': [person_entry(person) for person in people],
        'allowlist': [],
        'captcha': {'manual': True, 'manualTimeoutSec': 180},
        'profileDir': str(ps_install.home_dir() / 'browser'),
    }


def run_env(passphrase, home):
    env = ps_install.command_env(ps_install.require()['node'])
    env['AIDR_HOME'] = str(home)
    env['AIDR_PASSPHRASE'] = passphrase
    env.pop('AIDR_PASSPHRASE_FILE', None)
    # A visible browser is how a person solves a CAPTCHA.
    env['HEADLESS'] = 'false'
    return env


def write_encrypted(config, passphrase, home):
    """Write the config in this AIDR_HOME, have the tool encrypt it, and make sure no plaintext copy stays."""
    info = ps_install.require()
    plain = home / 'config.json'
    paths.private_file(plain, json.dumps(config, indent=1) + '\n')
    try:
        done = subprocess.run([info['node'], 'watcher.js', '--encrypt-config'], cwd=str(ps_install.app_dir()),
                              env=run_env(passphrase, home), capture_output=True, text=True, check=False)
    except OSError as problem:
        plain.unlink(missing_ok=True)
        raise HouseholdError('Could not start the tool to encrypt its config: ' + str(problem)[:200]) from problem
    if done.returncode != 0 or plain.exists() or not (home / 'config.json.enc').is_file():
        plain.unlink(missing_ok=True)
        raise HouseholdError('The config was not encrypted, so none was kept. ' + (done.stderr or done.stdout).strip()[:300])
    return home / 'config.json.enc'


def configs(data, *, only=None):
    """The people who may run, or only the one whose slug is given, and a config of their own for each. Every config
    is built before any is written, so one person's missing ZIP leaves no new file."""
    people = household.eligible(data)
    if only is not None:
        people = [person for person in people if person['slug'] == only]
        if not people:
            raise HouseholdError('The people-search pass runs only for someone who may run: yourself, or a person whose '
                                 'signed form is recorded.')
    if not people:
        raise HouseholdError(NO_ONE)
    return people, [build([person]) for person in people]


def passphrase(create=True):
    found = ps_keys.passphrase(create=create)
    if not found:
        raise HouseholdError('No config passphrase in the Keychain.')
    return found


def write_for(person, phrase):
    """Encrypt this person's config in their own folder, from their record as it is now."""
    return write_encrypted(build([person]), phrase, ps_install.person_home(person['slug']))


def prepare(data, *, only=None, create_passphrase=True):
    """Build and encrypt a config of their own, in their own folder, for each person who may run, or for only the one
    whose slug is given. Returns the passphrase and the people."""
    people, built = configs(data, only=only)
    phrase = passphrase(create=create_passphrase)
    for person, config in zip(people, built):
        write_encrypted(config, phrase, ps_install.person_home(person['slug']))
    return phrase, people


def form_brokers():
    """Names of the tool's form sites: the people-search and caller-ID sites it fills in a browser.

    Passed to --only, which also leaves out its generic 500-site pass and its email sites.
    """
    info = ps_install.require()
    code = ("console.log(JSON.stringify(require('./brokers.js')"
            ".filter(b => b.method === 'search-form' || b.method === 'direct-form').map(b => b.name)))")
    try:
        done = subprocess.run([info['node'], '-e', code], cwd=str(ps_install.app_dir()),
                              env=ps_install.command_env(info['node']), capture_output=True, text=True, check=True)
        names = json.loads(done.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as problem:
        raise HouseholdError('Could not read the tool’s broker list.') from problem
    if not isinstance(names, list) or not names or not all(isinstance(name, str) and ',' not in name for name in names):
        raise HouseholdError('The tool’s broker list had an unexpected shape.')
    return names
