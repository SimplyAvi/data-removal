"""The site's tests. They need the packages in requirements.txt, so without them they are skipped.

Run them with the site's own Python:  ~/FamilyDataRemoval/site-venv/bin/python -m unittest discover -s family_site/tests -t .
"""

import atexit
import os
import tempfile
import unittest

try:
    import django
except ImportError:
    raise unittest.SkipTest('Django is not installed here. Run: python3 family.py site install')

# The database lives in the household folder, so point that at a scratch folder before Django reads its settings.
_scratch = tempfile.TemporaryDirectory()
atexit.register(_scratch.cleanup)
os.environ['FAMILY_DATA_HOME'] = os.path.join(_scratch.name, 'database-home')
os.environ['DJANGO_SETTINGS_MODULE'] = 'family_site.settings'
django.setup()

from django.core.management import call_command  # noqa: E402
from django.test.utils import setup_test_environment  # noqa: E402

call_command('migrate', interactive=False, verbosity=0)
setup_test_environment()
