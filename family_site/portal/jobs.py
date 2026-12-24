"""Run the letters tool for a person in the background, as family.py setup does, and keep what it printed."""

import contextlib
import io
import json
import threading
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.utils import timezone

from family import upstream
from family.errors import HouseholdError

from .models import Job

# One run at a time: the tool's progress is read from standard output, which the whole process shares.
_ONE_AT_A_TIME = threading.Lock()
# A quiet job (the broker search) prints nothing and writes its lines with note(), so it never waits for the
# letters tool. Quiet jobs still run one at a time: each opens the same Chrome profile.
_ONE_QUIET = threading.Lock()
_running = threading.local()


def current():
    """The job this thread is running, or None."""
    return getattr(_running, 'job_id', None)


def note(text):
    """A line on the running job's page at once, for something the person has to do while a step is still going."""
    job_id = current()
    if job_id is None:
        print(text)
    else:
        _append(job_id, text + '\n')


def first_letters_steps(person, password):
    """The same three calls as family.upstream.setup_person, so the stored data and the Keychain are handled as before."""
    home = Path(person['home'])
    extra = upstream.sender_env(person)
    lines = upstream.mail_lines(password, person['mailbox'], person.get('smtp_server', ''))
    return [
        ('Saving the details in the letters tool', lambda: upstream.run(home, ['setup'], upstream.profile_lines(person), secret=password, extra_env=extra)),
        ('Saving the mailbox password in the Keychain', lambda: upstream.run(home, ['setup', '--mail', 'smtp', '--remember'], lines, secret=password, extra_env=extra)),
        ('Writing and sending the first letters', lambda: upstream.run(home, ['optout-all'], upstream.optout_lines(home), secret=password, extra_env=extra)),
    ]


def mailbox_steps(person, password):
    """Save a member's own mailbox: the first two calls of the first letters, with no letters sent."""
    return first_letters_steps(person, password)[:2]


def relatives_mailbox_steps(relatives, password):
    """Each relative's folder keeps its own copy of the sender's mailbox password, so it is saved there again too."""
    steps = []
    for relative in relatives:
        first = relative['name'].split()[0]
        steps += [('For ' + first + ': ' + label, action) for label, action in first_letters_steps(relative, password)[:2]]
    return steps


def new_letters_steps(person):
    """family.py send's two parts, as page steps: save the yes to the letters tool's warning in the person's folder,
    then run the tool's own send there, which no longer asks and sends what waited from the saved mailbox."""
    home = Path(person['home'])
    extra = upstream.sender_env(person)
    return [
        ('Saving the answer in the letters tool', lambda: upstream.answer_warning(person)),
        ('Sending the letters that waited', lambda: upstream.run(home, ['send'], [], extra_env=extra)),
    ]


def update_details_steps(person):
    home = Path(person['home'])
    extra = upstream.sender_env(person)
    return [('Saving the changed details in the letters tool', lambda: upstream.run(home, ['setup'], upstream.profile_lines(person), extra_env=extra))]


def start(kind, person_slug, steps, user, quiet=False):
    """Create the job and run it. In tests it runs inline, so the result is there when this returns."""
    job = Job.objects.create(kind=kind, person_slug=person_slug, started_by=user, step_count=len(steps),
                             step_labels=json.dumps([label for label, _ in steps]))
    if getattr(settings, 'JOBS_INLINE', False):
        run(job.pk, steps, quiet)
    else:
        threading.Thread(target=run, args=(job.pk, steps, quiet), daemon=True).start()
    return job


def now(action, wait=20):
    """Run one short letters-tool call inside the web request, under the same lock as the background runs.

    A background run redirects the process's standard output while it holds the lock, so this call's output
    would land in that run's log. A run can hold the lock for minutes while it sends, so this waits `wait` seconds.
    """
    if not _ONE_AT_A_TIME.acquire(timeout=wait):
        raise HouseholdError('The letters tool is busy with another step. Nothing was changed. Try again in a minute.')
    try:
        with contextlib.redirect_stdout(io.StringIO()) as shown:
            action()
        return shown.getvalue()
    finally:
        _ONE_AT_A_TIME.release()


def _append(job_id, text):
    job = Job.objects.get(pk=job_id)
    job.log += text
    job.save(update_fields=['log'])


def run(job_id, steps, quiet=False):
    try:
        with _ONE_QUIET if quiet else _ONE_AT_A_TIME:
            _running.job_id = job_id
            failed = ''
            for number, (label, action) in enumerate(steps, 1):
                Job.objects.filter(pk=job_id).update(step=number)
                _append(job_id, 'Step ' + str(number) + ' of ' + str(len(steps)) + ': ' + label + '\n')
                shown = io.StringIO()
                try:
                    with contextlib.nullcontext() if quiet else contextlib.redirect_stdout(shown):
                        action()
                except HouseholdError as problem:
                    failed = str(problem)
                except Exception as problem:  # a crash must end the job, never leave it looking busy
                    failed = 'The letters tool stopped unexpectedly (' + type(problem).__name__ + ').'
                _append(job_id, shown.getvalue())
                if failed:
                    _append(job_id, 'Stopped: ' + failed + '\n')
                    break
            Job.objects.filter(pk=job_id).update(state='failed' if failed else 'done', finished=timezone.now(), reason=failed)
    finally:
        _running.job_id = None
        if not getattr(settings, 'JOBS_INLINE', False):
            connection.close()
