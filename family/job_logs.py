"""The logs launchd keeps for the Monday run, the people-search pass and the family site, and taking people out of them.

launchd appends every run of a job to the same two files (schedule.job, ps_schedule.job, site.job), and the family site
shows the end of the Monday run's on the administrator's home page (family_site/portal/weekly.py). The runs print
people's names there, and the site's own log gets a person's folder name in the page addresses its warnings give and
in the paths its errors give, so Stop and delete calls forget, or a deleted person would stay named in these files.
"""

import logging
import os
import re

from . import household, paths
from .errors import HouseholdError

WEEKLY = ('weekly.log', 'weekly.err')
PEOPLE_SEARCH = ('people-search.log', 'people-search.err')
SITE = ('site.log', 'site.err')
# family.py run (family/cli.py) starts each person's turn with TURN and their name, then prints what the letters tool
# printed for them. A person it skips gets one line that starts with SKIPPED.
TURN = 'Running for '
SKIPPED = 'Skipped '


def folder():
    """Where the three jobs' logs are. Read without creating the folder."""
    return paths.data_root() / 'logs'


def forget(people):
    """Take these people out of the three jobs' logs. Returns a sentence for each file that could not be cleaned.

    A line goes when it names one of them: by their name, by a name a rename replaced (the jobs print the name of the
    day), or by their folder name where a site address or a path prints it. In the Monday run's printed log each of
    their turns goes whole, up to the next person's, so the letters tool's lines about them are not left under someone
    else's name. A log cannot tell namesakes apart, so a line naming someone who stays with the same name goes too.
    """
    naming = _naming(people)
    if naming is None:
        return []
    notes = []
    for name in WEEKLY + PEOPLE_SEARCH + SITE:
        path = folder() / name
        if path.is_symlink() or not path.is_file():
            continue
        try:
            _rewrite(path, naming, turns=name == WEEKLY[0])
        except OSError as problem:
            notes.append('The log ' + name + ' could not be cleaned (' + str(problem)[:80] + ').')
    return notes


def _naming(people):
    found = []
    for person in people:
        for name in household.names_of(person):
            found.append(r'(?<!\w)' + r'\s+'.join(re.escape(word) for word in str(name).split()) + r'(?!\w)')
        if person.get('slug'):
            # A bare folder name can be a plain word ("person" for a name with no Latin letters), so it counts only
            # where the site and the folders print it: after a slash.
            found.append('/' + re.escape(person['slug']) + r'(?![a-z0-9-])')
    return re.compile('|'.join(found), re.IGNORECASE) if found else None


def _kept(text, naming, turns):
    kept, dropping = [], False
    # Lines end at a newline only: the tools' output can carry a carriage return inside one.
    pieces = text.split('\n')
    for line in [piece + '\n' for piece in pieces[:-1]] + [piece for piece in pieces[-1:] if piece]:
        if turns and line.startswith((TURN, SKIPPED)):
            dropping = line.startswith(TURN) and bool(naming.search(line))
        if not dropping and not naming.search(line):
            kept.append(line)
    return ''.join(kept)


def _rewrite(path, naming, turns):
    with open(str(path), 'r+b') as handle:
        before = os.fstat(handle.fileno())
        old = handle.read()
        new = _kept(old.decode('utf-8', 'surrogateescape'), naming, turns).encode('utf-8', 'surrogateescape')
        if new == old:
            return
        handle.seek(0)
        handle.write(new)
        # launchd opens these files to append, so a job working for another household can add lines meanwhile. They
        # land past the old end, which the shorter text written above does not reach, and are moved down behind it.
        end = len(old)
        while True:
            handle.seek(end)
            added = handle.read()
            if not added:
                break
            handle.seek(len(new) + end - len(old))
            handle.write(added)
            end += len(added)
        handle.truncate(len(new) + end - len(old))
    if end == len(old):
        # The home page says when the Monday run last ran from this time, so a stop leaves it as the run left it.
        os.utime(str(path), ns=(before.st_atime_ns, before.st_mtime_ns))


# A page address on the site (family_site/portal/urls.py) and a path in the household folder both give a person's
# folder name right after this.
FOLDER = re.compile(r'(/people/)([^/\s\'"?#]+)')
UNLISTED = '(not listed)'


class UnlistedFolders(logging.Filter):
    """Write a folder name into the site's log only while household.json lists it.

    forget cleans the log once, when the stop runs. A page of a deleted person asked for after that, from a tab left
    open, would put their folder name back in a Not Found line. A record that cannot be read hides every folder name.
    """

    def filter(self, record):
        try:
            message = record.getMessage()
        except Exception:
            # A filter runs in the code that logged, so raising here would fail its page. The handler reports a record
            # whose arguments do not fit its message itself, without raising.
            return True
        if '/people/' not in message:
            return True
        try:
            listed = {person.get('slug') for person in household.load()[0]['people']}
        except (HouseholdError, OSError):
            listed = set()
        record.msg = FOLDER.sub(lambda found: found.group(0) if found.group(2) in listed else found.group(1) + UNLISTED,
                                message)
        record.args = None
        return True
