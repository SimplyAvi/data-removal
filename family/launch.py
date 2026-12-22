"""Run the letters tool, with the family layer's letter hook when a member's mailbox sends for a relative.

Upstream files stay untouched: this script imports the tool, patches two functions in its own process,
and then runs the same entry point as fuck_data_brokers.py.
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

if __name__ == '__main__':
    note = sender.from_env()
    if note:
        sender.install(note)
    from fuck_data_brokers import main
    raise SystemExit(main() or 0)
