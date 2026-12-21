"""Household commands around f*ck_data_brokers. Upstream files stay untouched."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_source = str(ROOT / 'src')
if _source not in sys.path:
    sys.path.insert(0, _source)
