"""The Mac's own time zone, so dates the site writes are the household's local dates."""

import os

MARK = 'zoneinfo/'


def local_zone(environ=None, link='/etc/localtime'):
    """Django sets the process clock to TIME_ZONE; UTC would stamp an evening signature with tomorrow's date."""
    environ = os.environ if environ is None else environ
    if environ.get('TZ'):
        return environ['TZ'].lstrip(':')
    try:
        target = os.readlink(link)
    except OSError:
        return 'UTC'
    return target.split(MARK, 1)[1] if MARK in target else 'UTC'
