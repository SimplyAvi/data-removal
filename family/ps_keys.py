"""Secrets for the people-search tool, kept in the macOS Keychain.

The Keychain Services call is the one the letters tool already uses, so a
secret never appears on a command line. FAMILY_KEYSTORE_FILE swaps in a private
JSON file for tests and demos on a machine whose Keychain must stay untouched.
"""

import json
import os
import secrets
import sys
from pathlib import Path

from . import paths
from .errors import HouseholdError

PASSPHRASE = 'family-data-removal/people-search-passphrase'


def _file():
    chosen = os.environ.get('FAMILY_KEYSTORE_FILE')
    return Path(chosen).expanduser() if chosen else None


def _mac():
    if sys.platform != 'darwin':
        raise HouseholdError('The people-search tool keeps its passphrase in the macOS Keychain.')
    from fuck_data_brokers import vault
    return vault.mac


def get(name):
    file = _file()
    if file:
        try:
            return json.loads(file.read_text(encoding='utf-8')).get(name)
        except (OSError, ValueError):
            return None
    try:
        return _mac()(name, 'read', '') or None
    except OSError:
        return None


def put(name, value):
    file = _file()
    if file:
        try:
            current = json.loads(file.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            current = {}
        current[name] = value
        paths.private_file(file, json.dumps(current))
        return
    try:
        _mac()(name, 'save', value)
    except OSError as problem:
        raise HouseholdError('Could not save to the Keychain: ' + str(problem)[:200]) from problem
    if get(name) != value:
        raise HouseholdError('The Keychain did not keep the new value. Nothing was encrypted with it.')


def passphrase(create=False):
    """The config passphrase. A new random one is made only when create is true and none exists."""
    found = get(PASSPHRASE)
    if found or not create:
        return found
    fresh = secrets.token_urlsafe(32)
    put(PASSPHRASE, fresh)
    return fresh
