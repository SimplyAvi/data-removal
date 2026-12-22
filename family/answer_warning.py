"""Save a yes to the letters tool's warning before new first letters, in the folder FDB_HOME names.

The tool asks it only in its own send, at a terminal, and saves a y there with tracker.accept_letters_warning;
its MCP server saves an answer an assistant relays the same way. The family site asks the question on a person's
page and runs this in that person's folder. It is its own process because the tool finds the folder through
FDB_HOME, one value for a whole process, while the site serves several people at once.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))


def main():
    from fuck_data_brokers import errors, storage, tracker
    try:
        # The tool's own lock: a scheduled run that read the state before this save would otherwise save over the answer.
        with storage.one_at_a_time():
            state = storage.load()
            tracker.accept_letters_warning(state)
            storage.save(state)
    except errors.Oops as problem:
        print(problem, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
