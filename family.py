#!/usr/bin/env python3
"""Household layer for f*ck_data_brokers.

    python3 family.py setup
    python3 family.py --help
"""

import importlib.util
import sys
from pathlib import Path

_root = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('_family_load', _root / 'family' / 'load.py')
_load = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_load)
_load.install(_root)

from family.cli import main

raise SystemExit(main() or 0)
