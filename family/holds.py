"""Which households a run is working for, so Stop and delete never removes one under it.

The weekly run (`family.py run`) and the monthly people-search pass are launchd jobs, so the site's Job rows do not see
them. Before a run does anything for a person it takes a shared lock on the file of that person's household, then reads
household.json again. Stop and delete on the site takes the same lock exclusively and never waits: while a run holds it,
the stop is refused. A run that reaches a household while its stop holds the lock waits for the stop to end, and the
record it then reads has nobody of that household left, so nothing is run or written for them. Without this, a run
works from the copies it read before the stop (the household record, the letters tool's and the people-search tool's
state, the pass's results) and writes the deleted people back into the folders the stop removed.

Lock order: a hold is taken before household.lock (household.edit) and never while holding it, and a stop never waits
for a hold. The pass and a stop each take the saved results' lock (ps_run.edit_results) last and take nothing while
they hold it. So a run and a stop wait on each other only while one of them rewrites results.json.
"""

import contextlib
import os
import re
import sys

from . import household, locks, paths
from .errors import HouseholdError

SLUG = re.compile(r'^[a-z0-9-]+$')
# A relative with no adder left and no operator has no household head. "_" never appears in a folder name.
NO_HEAD = '_none'
WAITING = 'Waiting while a household is stopped and deleted on the family site.'
BUSY = 'A search or letter run for your household has not finished. Wait for it to end, then try again.'


class Busy(HouseholdError):
    """A run is working for the household, so it cannot be stopped now."""


def _name(head):
    if not head:
        return NO_HEAD
    if not SLUG.fullmatch(head):
        raise HouseholdError('household.json names a folder that is not a folder name. Nothing was run.')
    return head


def path(head):
    """The household's hold file. Read without creating the folder."""
    return paths.data_root() / 'holds' / (_name(head) + '.lock')


def _open(head):
    target = path(head)
    paths.private_dir(target.parent)
    if target.is_symlink():
        raise HouseholdError('Refusing a link at ' + str(target) + '.')
    return open(str(target), 'a')


def _unlink_if_same(handle, target):
    """Remove the hold file this handle has open. A file made since, by someone else, is left alone."""
    with contextlib.suppress(OSError):
        if os.stat(str(target)).st_ino == os.fstat(handle.fileno()).st_ino:
            os.unlink(str(target))


def _unlink_once_closed(target):
    """On Windows, remove a deleted household's hold file after its handle is closed.

    Windows refuses to remove a file that any process has open, so _unlink_if_same never removes it there. Once closed,
    the removal is still refused while another process has the file open: a run that waited on the stop removes it
    here once it reads that the household is gone. The same refusal means the file is never replaced under a holder,
    so no check that it is the same file is needed.
    """
    if os.name == 'nt':
        with contextlib.suppress(OSError):
            os.unlink(str(target))


class Runs:
    """The holds one run keeps. Every hold it took is let go when the `with` block ends."""

    def __init__(self):
        self._held = {}

    def __enter__(self):
        return self

    def __exit__(self, *_problem):
        # A run names a person only while it holds their household, and what it printed reaches its log before the
        # hold goes: Stop and delete takes the lines naming its people out of the log once it holds the household, so a
        # line still in this process's buffer would land after that, for good.
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        finally:
            for head in list(self._held):
                self._release(head)

    def _take(self, head):
        handle = _open(head)
        try:
            locks.shared(handle, wait=False)
        except BlockingIOError:
            print(WAITING, flush=True)
            locks.shared(handle)
        except BaseException:
            handle.close()
            raise
        self._held[head] = handle

    def _release(self, head):
        handle = self._held.pop(head)
        try:
            locks.unlock(handle)
        finally:
            handle.close()

    def current(self, slug):
        """This person's record as it is now, with the whole record it came from, once their household is held.

        The person is None when they are no longer in household.json: their household was stopped and deleted. A hold
        file left behind by a deleted household is removed, so no file stays named after it.
        """
        while True:
            data = household.load()[0]
            person = next((item for item in data['people'] if item['slug'] == slug), None)
            if person is None:
                self._forget_gone(data)
                return None, data
            head = household.head_slug(data, person)
            if head in self._held:
                return person, data
            # Taking the hold can wait for a stop, which changes the record, so it is read again.
            self._take(head)

    def _forget_gone(self, data):
        slugs = {item['slug'] for item in data['people']}
        for head, handle in list(self._held.items()):
            if head and head not in slugs:
                _unlink_if_same(handle, path(head))
                self._release(head)
                _unlink_once_closed(path(head))


@contextlib.contextmanager
def stopping(head):
    """Hold the household for Stop and delete, without waiting. Raises Busy while a run holds it.

    Once the stop has finished, its hold file goes before the lock is let go: a run waiting on it then reads a record
    with nobody of the household left. After a stop that failed part way, the file stays, so a later stop and the runs
    still share one file.
    """
    if not head:
        yield
        return
    handle = _open(head)
    try:
        try:
            locks.exclusive(handle, wait=False)
        except BlockingIOError:
            raise Busy(BUSY) from None
        try:
            yield
            _unlink_if_same(handle, path(head))
        finally:
            locks.unlock(handle)
    finally:
        handle.close()
    _unlink_once_closed(path(head))


def busy(head):
    """Whether a run is working for this household now, for a page to say so before anyone presses Stop and delete."""
    if not head:
        return False
    target = path(head)
    if not target.is_file() or target.is_symlink():
        return False
    try:
        handle = open(str(target), 'r')
    except OSError:
        return False
    with handle:
        try:
            locks.exclusive(handle, wait=False)
        except BlockingIOError:
            return True
        locks.unlock(handle)
        return False
