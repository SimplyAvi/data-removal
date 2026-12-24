"""What the people-search tool (auto-identity-remove 2.2.0) leaves in the folder every pass shares: from before each
person had a folder of their own, its encrypted config and one run journal per pass, and from every pass, a Chromium
profile for each person.

The shapes come from the pinned release's own code, run once by hand for made-up people: lib/secrets.js
encryptConfig for the envelope, lib/journal.js with lib/logger.js for the journal lines, and lib/browser.js
profileDirFor for the profile names.
"""

import json

from family import paths

# encryptConfig's envelope for a config of Nia Cole, Ana Cole and Rosa Diaz, under a made-up passphrase.
ENVELOPE = {
    'v': 2, 'alg': 'aes-256-gcm', 'kdf': {'N': 131072, 'r': 8, 'p': 1},
    'salt': '7592eac60ecc7a8e0b023209855686c3', 'iv': '5d3e85f4f61bde4836a2755b', 'tag': '389052f9a98555766ae8b73e63e638b8',
    'ciphertext': (
        '842d2b81b9d8b353699e15c9e8a7835dfcbaffe22e0d479a7fcc628a9b4746f5c3095804a47c2157aa15648814856a7f'
        '7aa90f49e0e863c9a1a95f5613f5f29809357ffeb43e9902ffbd53c24f17bbce969eaf8b588ad6413cb841844e71134f'
        'ff662afae4e3c94fe84fe8561bb62e31c94363af18ba2da90882b9b9a5784d00f384dbe1df39f070b9300ade5ab2c589'
        'ccef9a58b927d0afa9299346eebb933bdc9653974ef9638f1a7cd6f6c92ec51b439d3a97724a2371ab20423142bf93e6'
        'a92fe6a4e8972de3bf5cf0570c743f0b9fa4d28283955209e6656cc8aa6d7b91a23f838352b8511ee1c3fd9e64ad228b'
        '1a4e52a6466e4b3b5ba365f1551f09313e270709cd8f6bb56df48061c821d8cdafcd12a9c47a2852b0c60ca1e1bbc804'
        'dff5d9e7f15e396e1c3c0bbef25afa71d1318ccbba9276666bd0291efb1626b5c9d20de99ed329f06f3ce6cbef554c2e'
        '0c442bdc0f36d7d507ff7e6ab82f9f40079571edef236fe1043f926f08ea9317ea93b3be25af479611cee66bee634fd2'
        '22d64d82dc1aa2844f731c759b2b9cc3356197cc11bf1cce693d92decb373e2ffd9345039c5ca79843deb3c916e7d13c'
        'bf6fbda40f8591d07a04132cd5b2a950ec3f23f07b629ab490576008eb7a911f168d7cb45b29fcf97e3fb234a4f67584'
        '0cf6e68d20f32c29793c445fc6ae4e420fac6e2c64c2c55165ede7b5fff394104bf6562e42a52c323965589af491b769'
        'a92fed306725d469056cb501555956b3603864f76fb7617d0f231d6bc78773a424b4b311e08f5cd1e35862b89e2f0287'
        'ad5c77bffa8b0d96dd12ceeec083e563dc8c58ea2f8cb6272ddc9cc66b8a19830b671a7789b9ae4284416443f30e30'
    ),
}

# The journal's first line. The tool writes JSON with no spaces (JSON.stringify).
HEADER = ('{"type":"run","startedAt":"2026-12-01T15:00:00.000Z","mode":"run","partial":true,'
          '"filter":{"only":"Radaris,Spokeo","skip":null,"retryFailed":false,"resume":false}}')


def result_line(person, broker='Radaris'):
    """One result: lib/logger.js stamps it with the person's first and last name, the only name the tool keeps."""
    return json.dumps({'broker': broker, 'status': 'success', 'detail': 'form submitted', 'time': '10:00:05 AM',
                       'person': person, 'host': broker.lower() + '.com', 'fields': ['first name', 'last name', 'email']},
                      separators=(',', ':'))


def end_line(succeeded):
    return json.dumps({'type': 'end', 'finishedAt': '2026-12-01T15:04:00.000Z',
                       'counts': {'succeeded': succeeded, 'skipped': 0, 'notFound': 0, 'captchaFailed': 0, 'manual': 0,
                                  'errors': 0, 'dead': 0, 'pendingConfirm': 0, 'unverified': 0}}, separators=(',', ':'))


def run_summary(result_lines):
    """The run summary beside a journal (watcher.js writes it once, after the last broker): the same result entries,
    in their buckets, with the run's counts and stats. Each entry is a result line's JSON."""
    entries = [json.loads(line) for line in result_lines]
    return json.dumps({'runAt': '2026-12-01T15:00:00.000Z', 'succeeded': entries, 'skipped': [], 'notFound': [],
                       'captchaFailed': [], 'manual': [], 'errors': [], 'dead': [], 'pendingConfirm': [], 'unverified': [],
                       'genericStats': {'attempted': 4, 'submitted': 1, 'no_form_found': 3, 'error': 0}}, indent=2)


def audit_report(people):
    """An opt-out audit report (lib/audit.js): the people the run was for, on its "Requested by" line."""
    return '\n'.join(['# Opt-out audit - 2026-12-01', '', '**Requested by:** ' + '; '.join(people),
                      '**Timestamp:** 2026-12-01T15:04:00.000Z', '', '## Submitted', '', '- Radaris: form submitted'])


def leave_shared_pass(folder, journals):
    """Write the config and the journals, {file name: text}, in the shared people-search folder."""
    paths.private_file(folder / 'config.json.enc', json.dumps(ENVELOPE, indent=2))
    for name, text in journals.items():
        paths.private_file(folder / 'logs' / name, text)


# The profile profileDirFor opens for a one-person pass, which every pass now is, by the first and last name, ZIP,
# email and phone the config gives. The email is the mailbox of the member who added the person.
PROFILES = {
    'Nia Cole, 94105, nia.cole@example.com': 'person-0-3eb2cfebad',
    'Ana Cole, 94105, nia.cole@example.com': 'person-0-4767b71989',
    'Ana Cole, 94105, nia.cole@example.com, 4155550123': 'person-0-ceb4ce324c',
    'Rosa Diaz, 94110, omar.diaz@example.com, 4155550188': 'person-0-770bda497f',
    'Nia Hart, 94105, nia.hart@example.com': 'person-0-29822479e2',
    'Ana Hart, 94105, nia.hart@example.com': 'person-0-4525ea06ab',
    'Ana B Hart, 78701, sam.rivera@example.com': 'person-0-51d16536c9',
    'Maria Rivera, 62701, sam.rivera@example.com, 2175550143': 'person-0-9084ca8583',
}
