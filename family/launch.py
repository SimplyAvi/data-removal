"""Run the letters tool, with the family layer's hooks.

Upstream files stay untouched: this script imports the tool, patches functions in its own process,
and then runs the same entry point as fuck_data_brokers.py. One hook words the letter a member's mailbox
sends for a relative. One adds a person's saved past addresses to the lookup details of each letter. The last makes the tool's new first letters go to the phone-and-mail companies in
priority.py before the rest.
"""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

# Loaded by path: family.py sits beside the family package, and `import family` could pick the launcher.
_spec = importlib.util.spec_from_file_location('_family_sender', ROOT / 'family' / 'sender.py')
sender = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sender)
_spec = importlib.util.spec_from_file_location('_family_priority', ROOT / 'family' / 'priority.py')
priority = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(priority)
_spec = importlib.util.spec_from_file_location('_family_lookup', ROOT / 'family' / 'lookup.py')
lookup = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lookup)


def wrap_prepare(original):
    """The tool's prepare, changed so a plain run of new letters, as `auto` and `letters` make it, takes the list first.

    A call that names a company, forms, keys, a batch or a number is the person's own choice and is left alone.
    """
    def prepare(state, limit=20, match='', forms=False, everything=False, confirm=None, keys=None, my_number=None, batch=False, registered=False):
        # Only passed on when set, so a tool that takes no `registered` keeps working as before.
        extra = {'registered': True} if registered else {}
        if forms or match or everything or keys is not None or my_number is not None or batch:
            return original(state, limit, match, forms, everything, confirm, keys, my_number, batch, **extra)
        priority.ensure_caller_id_apps(state)
        answer = []

        def asked_once():
            # The tool asks before its first letter; the second pass must not ask again, or repeat a refusal.
            if not answer:
                answer.append(confirm() if confirm is not None else True)
            return answer[0]

        ask = asked_once if confirm is not None else None
        made = []
        # One company at a time, so the list's own order decides which come first; the tool alone sorts a set by name.
        for key in priority.keys_in_order(state['brokers']):
            if len(made) >= limit or (answer and not answer[0]):
                break
            made += original(state, limit - len(made), keys={key}, confirm=ask, **extra)
        if len(made) < limit and not (answer and not answer[0]):
            made += original(state, limit - len(made), confirm=ask, **extra)
        return made

    return prepare


def install_priority():
    from fuck_data_brokers import tracker
    tracker.prepare = wrap_prepare(tracker.prepare)


if __name__ == '__main__':
    note = sender.from_env()
    if note:
        sender.install(note)
    lookup.install(lookup.from_env())
    install_priority()
    from fuck_data_brokers import main
    raise SystemExit(main() or 0)
