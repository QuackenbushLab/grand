"""The PubChem id of each compound that has a page, from the two sources that describe it.

Writes grandapp/migrations/data/0291_pubchem_ids.csv, the table migration 0291 puts into the database:
one row for each compound whose identifier changes, with what each source says and why the new value is
what it is (grandapp/compounds.agreed).

Run from the root of the repository, with CLUE's table in place:

    python src/builddbDf/drugs/pubchemIds.py

The hub's values are read from the database (grandapp_drugdesc), which is what the pages serve;
src/cluereg/data/drugNamesAug.csv is CLUE's table, as CLUEreg reads it.

Only the compounds that have a page are written: the other 17,000 of CLUEreg keep CLUE's identifier,
which is the only one there is for them.
"""
import csv
import os
import sqlite3
import sys

sys.path.insert(0, os.getcwd())
from grandapp import compounds                                       # noqa: E402

CLUE     = 'src/cluereg/data/drugNamesAug.csv'
DATABASE = 'db.sqlite3'
WRITE    = 'grandapp/migrations/data/0291_pubchem_ids.csv'


def read(path, name, *fields):
    with open(path, newline='') as handle:
        return {row[name]: tuple(row[field] for field in fields) for row in csv.DictReader(handle)}


def main():
    clue  = read(CLUE, 'pert_iname', 'pubchem_cid', 'inchi_key')
    with sqlite3.connect('file:%s?mode=ro' % DATABASE, uri=True) as database:
        pages = [row[0] for row in database.execute('select distinct drug from grandapp_druglanding order by drug')]
        hub   = {row[0]: (row[1], row[2]) for row in
                 database.execute('select pert_iname, pubchem_cid, InChIKey from grandapp_drugdesc')}
    counted, rows = {}, []
    for name in pages:
        hubId, hubKey   = hub.get(name, ('', ''))
        clueId, clueKey = clue.get(name, ('', ''))
        found, why      = compounds.agreed(hubId, hubKey, clueId, clueKey)
        counted[why]    = counted.get(why, 0) + 1
        if found != compounds.number(hubId):      # the pages are built from the hub's table
            rows.append({'compound': name, 'hub': compounds.number(hubId), 'clue': compounds.number(clueId),
                         'pubchem_cid': found, 'why': why})
    os.makedirs(os.path.dirname(WRITE), exist_ok=True)
    with open(WRITE, 'w', newline='') as handle:
        writer = csv.DictWriter(handle, ['compound', 'hub', 'clue', 'pubchem_cid', 'why'])
        writer.writeheader()
        writer.writerows(rows)
    print('%d compounds with a page: %s' % (len(pages), ', '.join('%d %s' % (count, why) for why, count in sorted(counted.items()))))
    print('%d of them change: %s' % (len(rows), WRITE))


if __name__ == '__main__':
    main()
