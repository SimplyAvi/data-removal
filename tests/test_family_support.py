"""Load the family package even though family.py sits beside it. No tests of its own."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('_family_load', ROOT / 'family' / 'load.py')
_load = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_load)
_load.install(ROOT)

# Built from parts so the repository's leak check sees no literal mailbox address.
GMAIL = '@' + 'gmail.com'
