"""Other names a person may be listed under. Suggestions only: the person ticks the ones that are theirs."""

NICKNAMES = {
    'william': ['Bill', 'Will', 'Billy'], 'robert': ['Bob', 'Rob', 'Bobby'], 'james': ['Jim', 'Jimmy'],
    'john': ['Jack', 'Johnny'], 'richard': ['Rick', 'Rich'], 'elizabeth': ['Liz', 'Beth', 'Betty'],
    'margaret': ['Maggie', 'Peggy'], 'michael': ['Mike'], 'thomas': ['Tom', 'Tommy'], 'charles': ['Chuck', 'Charlie'],
    'edward': ['Ed', 'Ted'], 'joseph': ['Joe'], 'katherine': ['Kate', 'Kathy'], 'catherine': ['Kate', 'Cathy'],
    'patricia': ['Pat', 'Patty'], 'jennifer': ['Jen', 'Jenny'], 'susan': ['Sue'], 'deborah': ['Debbie'],
    'barbara': ['Barb'], 'christopher': ['Chris'], 'daniel': ['Dan', 'Danny'], 'matthew': ['Matt'],
    'anthony': ['Tony'], 'steven': ['Steve'], 'andrew': ['Andy'], 'nicholas': ['Nick'], 'alexander': ['Alex'],
    'samuel': ['Sam'], 'benjamin': ['Ben'], 'rebecca': ['Becky'], 'jessica': ['Jess'], 'samantha': ['Sam'],
}
SUFFIXES = {'jr', 'jr.', 'sr', 'sr.', 'ii', 'iii', 'iv'}


def split(name):
    parts = name.split()
    suffix = parts.pop() if len(parts) > 2 and parts[-1].casefold() in SUFFIXES else ''
    if len(parts) < 2:
        return parts[0] if parts else '', [], '', suffix
    return parts[0], parts[1:-1], parts[-1], suffix


def suggestions(name, have=()):
    """Variants of a full name: without or with a middle initial, and common short forms of the first name."""
    first, middle, last, suffix = split(name)
    if not first or not last:
        return []
    found = []
    def add(*pieces):
        text = ' '.join(piece for piece in pieces if piece)
        if text.casefold() != ' '.join(name.split()).casefold() and text.casefold() not in (item.casefold() for item in found):
            found.append(text)
    if middle:
        add(first, last)
        add(first, middle[0][0] + '.', last)
    for nick in NICKNAMES.get(first.casefold(), []):
        add(nick, last)
    if middle:
        add(first[0] + '.', last)
    if suffix:
        add(first, last)
    taken = {item.casefold() for item in have}
    return [item for item in found if item.casefold() not in taken][:8]
