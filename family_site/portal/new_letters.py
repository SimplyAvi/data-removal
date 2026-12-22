"""New first letters a weekly run wrote for one person and left unsent until the letters tool's warning is answered.

The letters tool asks its warning about companies that may not hold the person yet only in its own send, at a
terminal. Until a yes is saved in that person's folder, family.py run writes up to 20 new letters for them each
week and sends none. The person's page asks the same question, and a yes is saved there as family.py send saves it.
"""

from family import report, upstream

from . import company_forms


def held(person):
    """The companies whose new letters wait for the answer, for a person the weekly run sends for."""
    # A relative's first batch held for their signed form goes out by optout-all in the next run, before anything
    # else. The tool's own send, which the answer runs, would mail those drafts as ordinary first letters.
    if company_forms.waits_for_signature(person) or person.get('first_batch_held'):
        return []
    # Read by path, not through FDB_HOME: that is process-wide, and the site serves several people at once.
    state = report.load_state(person)
    if not state.get('profile') or not state.get('requests'):
        return []
    state.setdefault('brokers', {})
    return upstream.new_letters_held(state)


def answered(person):
    """Whether the letters tool's scheduled send now sends this person's new first letters."""
    from fuck_data_brokers import tracker
    state = report.load_state(person)
    return bool(state.get('profile')) and not tracker.needs_letters_warning(state)
