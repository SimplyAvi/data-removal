"""Each person's saved past addresses, in the lookup details every letter gives a company.

A company that holds a person under an old address finds them by it, so the letter's "details, provided only so that
you can locate my records" block lists each saved address. The letters tool is not edited: the launcher wraps its
`templates.details` in its own process, and the addresses arrive in FAMILY_PAST_ADDRESSES as a JSON list.
"""

import json
import os

ENV = 'FAMILY_PAST_ADDRESSES'
# The most a letter lists, so one long list cannot bury the other details.
LIMIT = 30


def from_env(env=None):
    env = os.environ if env is None else env
    try:
        listed = json.loads(env.get(ENV) or '[]')
    except ValueError:
        return []
    if not isinstance(listed, list):
        return []
    return [' '.join(item.split()) for item in listed if isinstance(item, str) and item.strip()][:LIMIT]


def to_env(person):
    """The environment entry for a person's saved addresses, or nothing when they have none."""
    addresses = [item for item in person.get('past_addresses') or [] if isinstance(item, str) and item.strip()]
    return {ENV: json.dumps(addresses[:LIMIT])} if addresses else {}


def wrap_details(original, addresses):
    def details(profile):
        lines = list(original(profile))
        where = next((number for number, line in enumerate(lines) if line.startswith('  Location')), len(lines) - 1 if lines else 0)
        lines[where + 1:where + 1] = ['  Past address: ' + address for address in addresses]
        return lines
    return details


def install(addresses):
    """Replace the letters tool's details block in this process. Nothing on disk changes."""
    if not addresses:
        return
    from fuck_data_brokers import templates
    templates.details = wrap_details(templates.details, addresses)
