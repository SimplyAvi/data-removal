"""The narrated walkthrough's scenes, walked silently in a real browser against the live site.

Intent (DAR-61, from the captain's brief): the walkthrough is recorded again whenever the pages change, so its
scenes must keep walking the site start to finish. This runs the same walk as the recorder without the voice and the
video, so a page that moves or a button that is renamed fails here, before a recording is made. The recorder itself is
family_site/tests/walkthrough.py: python -m family_site.tests.walkthrough --out <folder> --video <file.mp4>.
"""

from .walkthrough import WalkthroughJourney  # noqa: F401  (unittest finds the walk through this import)
