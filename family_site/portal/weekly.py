"""The Monday family.py run, as the operator sees it and turns it on or off from the household list.

Turning it on writes and loads the same launchd job as `family.py schedule install`, and turning it off removes it
as `family.py schedule uninstall` does. Nothing installs it by itself: the run mails for everyone in the household
each week, so the operator chooses it once.
"""

import datetime
import plistlib
from pathlib import Path

from django.utils import timezone

from family import household, priority, report, schedule

# Enough for the last run of a household of a few people; the log keeps every run, appended.
PRINTED_LINES = 60


def next_run(now):
    """The first Monday 9:00 AM local after `now`, an aware local time."""
    when = schedule.WHEN
    # isoweekday counts Monday as 1 and Sunday as 7; launchd's Weekday 1 is also Monday.
    days = (when['Weekday'] - now.isoweekday()) % 7
    start = now.replace(hour=when['Hour'], minute=when['Minute'], second=0, microsecond=0) + datetime.timedelta(days=days)
    return start if start > now else start + datetime.timedelta(days=7)


def _logs():
    """The files launchd writes the run's output to, read from the saved job itself."""
    try:
        saved = plistlib.loads(schedule.plist_path().read_bytes())
    except (OSError, ValueError):
        return None, None
    return tuple(Path(saved[key]) if saved.get(key) else None for key in ('StandardOutPath', 'StandardErrorPath'))


def _tail(path):
    try:
        lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return ''
    return '\n'.join(lines[-PRINTED_LINES:])


def status():
    """off: no job saved. saved: the plist exists but launchd has not loaded it, so it never starts. on: it starts each Monday."""
    upcoming = next_run(timezone.localtime())
    if not schedule.plist_path().is_file():
        return {'state': 'off', 'next': upcoming}
    state = 'on' if schedule.loaded() else 'saved'
    printed, problems = _logs()
    written = [path.stat().st_mtime for path in (printed, problems) if path and path.is_file() and path.stat().st_size]
    last = datetime.datetime.fromtimestamp(max(written), datetime.timezone.utc) if written else None
    return {'state': state, 'next': upcoming, 'last': last,
            'printed': _tail(printed) if printed else '', 'problems': _tail(problems) if problems else ''}


# A run takes minutes; its log is last written when it ends, so a send stamped within this long before then belongs to it.
RUN_WINDOW = datetime.timedelta(hours=6)


def covered(data, last):
    """What the weekly run covers and what its last run did: the people household.eligible returns (the run's own list), the pace
    it passes to the letters tool, and the letters and reminders stamped inside the last run's window, with the people they went for."""
    people = household.eligible(data)
    found = {'people': len(people), 'pace': priority.pace_limit(data), 'sent': None}
    if last is None:
        return found
    start, end = (last - RUN_WINDOW).timestamp(), last.timestamp() + 60
    letters = reminders = 0
    served = set()
    for person in people:
        state = report.load_state(person)
        waiting = {item.get('ref') for item in state.get('mail') or [] if isinstance(item, dict) and item.get('label') == 'reminder'}
        for request in (state.get('requests') or {}).values():
            if not isinstance(request, dict):
                continue
            # The tool stamps 'reminded' also when the reminder only waits on the forms page or in the unsent mail queue; neither went out.
            went = request.get('state') != 'form' and request.get('ref') not in waiting
            first, again = start <= (request.get('sent_at') or 0) <= end, went and start <= (request.get('reminded') or 0) <= end
            letters, reminders = letters + first, reminders + again
            if first or again:
                served.add(person['slug'])
    return dict(found, sent={'letters': letters, 'reminders': reminders, 'people': len(served)})
