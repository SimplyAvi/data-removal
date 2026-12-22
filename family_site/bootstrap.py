"""Make the family package and the letters tool importable inside the site's own process."""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def ensure():
    # family.py sits beside the family package, so the same finder family.py installs is needed here.
    spec = importlib.util.spec_from_file_location('_family_load', ROOT / 'family' / 'load.py')
    load = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(load)
    load.install(ROOT)
    source = str(ROOT / 'src')
    if source not in sys.path:
        sys.path.insert(0, source)
