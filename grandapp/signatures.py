"""The targeting profile of one compound, as CLUEreg holds it.

A query to CLUEreg is compared with the profile of every compound of the database: the genes and the TFs
whose targeting the compound raises, and those whose targeting it lowers.  The database keeps one column
per compound, +1 at a name it targets more and -1 at a name it targets less (views.drugDatabase), and
this reads one of those columns back so that a page can show what the query was compared with.

How the profiles were made is on the help page: one PANDA network per compound from all its expression
profiles in CLUE, the targeting of every TF and every gene standardized across the 19,812 compounds, and
the names more than two standard deviations above or below the mean kept.
"""
import io
import csv
import json

import numpy as np


def lookup(drugs):
    """Where each compound sits in the database, by its name and by its Broad identifier, both lowered.
    Two compounds of the 19,812 share a name; the first of them answers for it."""
    found = {}
    for column, (name, identifier) in enumerate(zip(drugs['pert_iname'], drugs['pert_id'])):
        found.setdefault(str(name).strip().lower(), column)
        found.setdefault(str(identifier).strip().lower(), column)
    return found


def place(places, typed):
    """The column of the compound a visitor asked for, or None."""
    return places.get(str(typed or '').strip().lower())


def profile(matrix, names, column, half):
    """The names the compound targets more and the names it targets less, in the order of the database.

    matrix holds the two halves one under the other, as views.drugDatabase reads it: the first half is
    where a name is targeted more, the second where it is targeted less."""
    line = matrix[:, column]
    if hasattr(line, 'todense'):
        line = np.asarray(line.todense()).ravel()
    names = np.asarray(names, dtype=str)
    high = names[np.flatnonzero(line[:half])]
    low = names[np.flatnonzero(line[half:])]
    return [str(name) for name in high], [str(name) for name in low]


# The most names of a query a result keeps, so that one long list cannot make a large row.
MOST_ASKED = 5000


def asked(kind, up, down):
    """The names a query was made with, as a result keeps them (models.Params.asked)."""
    return json.dumps({'kind': 'gene' if kind == 1 else 'tf',
                       'up': [str(name) for name in up[:MOST_ASKED]],
                       'down': [str(name) for name in down[:MOST_ASKED]]})


def marks(kept, which):
    """The names of a kept query to mark in a list of `which` ('gene' or 'tf'): (the up ones, the down ones).

    A query of genes has nothing to say about the TFs of a profile, and the other way round, so a list of the
    other kind is left unmarked.  Empty for a result kept before the queries were."""
    try:
        query = json.loads(kept) if kept else None
    except ValueError:
        return set(), set()
    if not isinstance(query, dict) or query.get('kind') != which:
        return set(), set()
    return set(query.get('up') or ()), set(query.get('down') or ())


def mark(listed, up, down, high):
    """A list of the profile with each name said to be in the up list of the query, in its down list, or in
    neither.  Returns the list, how many of its names the query holds, and how many of those go the other
    way round: a name sent as up that the compound targets less, or one sent as down that it targets more.
    That is what CLUEreg scores, less the names that go the same way."""
    other = 'down' if high else 'up'
    for one in listed:
        one['asked'] = 'up' if one['name'] in up else 'down' if one['name'] in down else ''
    return (listed, sum(1 for one in listed if one['asked']),
            sum(1 for one in listed if one['asked'] == other))


def asFile(compound, parts):
    """The profile as a file: one row per name, with what it is and which way it goes.

    parts: (what the names are, the high-targeted ones, the low-targeted ones) for the genes and for
    the TFs, each name a pair of what to write and what to show."""
    out = io.StringIO()
    rows = csv.writer(out)
    rows.writerow(['compound', 'kind', 'name', 'symbol', 'targeting'])
    for kind, high, low in parts:
        for targeting, listed in (('high', high), ('low', low)):
            for name, symbol in listed:
                rows.writerow([compound, kind, name, symbol, targeting])
    return out.getvalue()
