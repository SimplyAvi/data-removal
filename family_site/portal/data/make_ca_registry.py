"""Maintainer script: boil the California data broker registry CSV down to the facts a company card shows.

Run: python3 -I family_site/portal/data/make_ca_registry.py registry.csv > family_site/portal/data/ca_registry.json
The CSV is https://cppa.ca.gov/data_broker_registry/registry.csv, the same file the letters tool's update-list reads.
Columns are found by their headings, so a reordered file still reads; a renamed heading stops the script.
"""

import csv
import json
import sys

COLLECTS = [
    ('minors', 'children'), ('account', 'account logins'), ('government', 'government ID numbers'),
    ('citizenship', 'citizenship or immigration status'), ('union', 'union membership'), ('sexual', 'sexual orientation'),
    ('gender', 'gender identity'), ('biometric', 'biometric data'), ('precise', 'precise location'),
    ('reproductive', 'reproductive health care data'),
]
SHARED = [
    ('foreign', 'a foreign actor'), ('federal government', 'the federal government'), ('other state', 'other state governments'),
    ('law enforcement', 'law enforcement'), ('genai', 'makers of generative AI'),
]


def main(path):
    with open(path, encoding='utf-8-sig', newline='') as handle:
        rows = list(csv.reader(handle))
    header = [' '.join(title.lower().split()) for title in rows[0]]

    def find(*words, after=0):
        for index, title in enumerate(header):
            if index >= after and all(word in title for word in words):
                return index
        raise SystemExit('The registry changed its columns: ' + ' '.join(words))

    id_, name, dba, site = find('broker id'), find('data broker name'), find('doing business as'), find('primary website', after=3)
    privacy, city, state, country = find('how consumers can exercise'), find('city'), find('data broker state'), find('country')
    collects = [(find('collects', word), label) for word, label in COLLECTS]
    shared = [(find('shared or sold', word), label) for word, label in SHARED]
    delete_total = find('requests to delete', 'total requests received')
    delete_whole = find('requests to delete', 'complied in whole')
    delete_part = find('requests to delete', 'complied in part')
    delete_denied = find('requests to delete', 'denied')
    delete_median = find('requests to delete', 'median')
    out = {}
    for row in rows[1:]:
        if not row or not row[id_].strip().isdigit():
            continue
        cell = lambda index: row[index].strip() if index < len(row) else ''
        number = lambda index: int(cell(index)) if cell(index).isdigit() else None
        out[row[id_].strip()] = {
            'name': cell(name), 'dba': cell(dba), 'website': cell(site), 'privacy': cell(privacy), 'city': cell(city), 'state': cell(state),
            'country': cell(country).title(),
            'collects': [label for index, label in collects if cell(index).lower() == 'yes'],
            'shared': [label for index, label in shared if cell(index).lower() == 'yes'],
            'delete': {'received': number(delete_total), 'whole': number(delete_whole), 'part': number(delete_part), 'denied': number(delete_denied),
                       'median_days': number(delete_median)},
        }
    json.dump({'source': 'California Privacy Protection Agency data broker registry, 2024 reporting year',
               'url': 'https://cppa.ca.gov/data_broker_registry/', 'brokers': out}, sys.stdout, indent=0, sort_keys=True, ensure_ascii=False)
    print()


if __name__ == '__main__':
    main(sys.argv[1])
