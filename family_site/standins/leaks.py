"""A stand-in for the Have I Been Pwned password check, so tests and the demo send nothing to the internet.

It answers from a short list of made-up passwords, the way the real service answers a count for a leaked one.
"""

LEAKED = {
    'made-up-leaked-password-1',
    'leaked-in-a-made-up-breach',
}


def times_leaked(password):
    return 3 if password in LEAKED else 0
