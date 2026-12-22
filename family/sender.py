"""What a letter says when the member's mailbox sends it for a relative.

The letters tool's own note says the sending address is one used only for privacy requests. That is
untrue of a member's mailbox, so the hook swaps it for one sentence naming the member as the sender.
"""

import os

PRIVACY_ONLY = 'an address I use only for privacy requests'


def sentence(name, address, guardian=False):
    permission = 'the signed permission of my parent or guardian' if guardian else 'my signed permission'
    return name + ' is sending this request for me, with ' + permission + ', from ' + address + '. Please send any reply to that address.'


def from_env(env=None):
    env = os.environ if env is None else env
    name, address = env.get('FAMILY_SENDER_NAME', ''), env.get('FAMILY_SENDER_ADDRESS', '')
    if not name or not address:
        return None
    return sentence(name, address, env.get('FAMILY_SENDER_FOR') == 'guardian')


def install(note):
    """Replace the letters tool's reply-only wording in this process. Nothing on disk changes."""
    from fuck_data_brokers import person, templates
    person.reply_only_note = lambda profile: note
    # Newer versions of the tool add their own privacy-only sentence to the follow-up letter about one searched address.
    original = getattr(templates, 'search_again_letter', None)
    if original:
        templates.search_again_letter = lambda profile, *rest: original(dict(profile, reply_only=False), *rest)
