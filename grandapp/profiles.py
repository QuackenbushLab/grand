"""What the page of one gene and the page of one regulator show.

Both pages answer the same questions over the whole database: where in the body is this gene targeted
most, where is it expressed most, which regulators target it, and which compounds change its targeting.
The first three run over whole networks, so they are worked out once by src/builddbDf/geneProfiles.py
and kept in grandapp/data/gene_profiles.npz; the fourth is read from the matrices of CLUEreg, which
the view passes in.

Targeting is standardised within each network, as the targeting tabs and the volcano plots standardise
it, so that one network can be compared with another.  Expression is the median over the samples the
networks were built from, in the units of their own expression file: the three sets were quantified
differently, so a value means something only beside the values of its own set.
"""
import functools
import os

import numpy as np

from . import networks

PROFILES = os.path.join(os.path.dirname(__file__), 'data', 'gene_profiles.npz')

# The sets of networks a page walks through, in the order it shows them, and how it names each.
SETS = (
    ('gtex', 'tissues', 'the 38 GTEx tissues'),
    ('tcga_2021', 'cancers', 'the TCGA cancers of 2021'),
    ('tcga_2024', 'cancers', 'the TCGA cancers of 2024'),
)

# How many networks a chart draws at most, and how many compounds a page lists.
MOST_DRAWN = 40
MOST_COMPOUNDS = 50


@functools.lru_cache(maxsize=1)
def tables():
    """gene_profiles.npz, read once per worker.  Empty when the file is not there, which leaves the
    pages saying that the tables are missing rather than failing."""
    if not os.path.exists(PROFILES):
        return {}
    with np.load(PROFILES, allow_pickle=False) as held:
        return {key: held[key] for key in held.files}


def built():
    """Whether the tables were built."""
    return bool(tables())


def named(family, which):
    """The genes, or the regulators, of one set of networks."""
    return tables().get('%s|%s|names' % (family, which), np.array([], dtype=str))


def rowOf(family, which, name):
    """Where a name sits among them, or None."""
    found = np.flatnonzero(named(family, which) == name)
    return int(found[0]) if len(found) else None


@functools.lru_cache(maxsize=2)
def everyName(which):
    """Every gene, or every regulator, that any of the sets has."""
    found = set()
    for family, _, _ in SETS:
        found.update(named(family, which).tolist())
    return found


@functools.lru_cache(maxsize=1)
def places():
    """Where each network of the database is: its name and the page that serves it, by the object key
    of its file without the extension, which is how gene_profiles.npz names it."""
    found = {}
    for entry in networks.aggregates():
        try:
            key = networks.path(entry.network)
        except IndexError:
            continue
        for end in ('.csv', '.txt', '.h5'):
            if key.endswith(end):
                key = key[:-len(end)]
        found[key] = (entry.type, entry.page)
    return found


def label(key):
    """What to call a network on a page: the name of its tissue or cancer where the database has one,
    otherwise the name of its file."""
    name, page = places().get(key, (None, None))
    return name or key.split('/')[-1].replace('_', ' '), page


@functools.lru_cache(maxsize=8)
def shown(family):
    """The networks of a set a page draws: those the database serves, in the order of the file.  A few
    files of the bucket are older versions that no page of the site has, and they are left out; if the
    database answers for none of them, they are all drawn rather than none."""
    keys = tables().get('%s|networks' % family)
    if keys is None:
        return ()
    mine = [(column, str(key)) for column, key in enumerate(keys)]
    served = [(column, key) for column, key in mine if key in places()]
    return tuple(served or mine)


def ranked(family, which, index, what='z'):
    """Every network of a set and the value of one gene in it, largest first."""
    values = tables().get('%s|%s|%s' % (family, which, what))
    if values is None or index is None or index >= len(values):
        return []
    found = []
    for column, key in shown(family):
        value = float(values[index, column])
        if np.isfinite(value):
            name, page = label(key)
            found.append({'name': name, 'page': page, 'value': round(value, 3)})
    return sorted(found, key=lambda network: -network['value'])


def partners(family, which, index):
    """The regulators whose edge to a gene is heaviest, or the genes a regulator targets most,
    averaged over the networks of the set."""
    places_, weights = ('gene|regulators', 'gene|weights') if which == 'gene' else ('tf|targets', 'tf|weights')
    rows = tables().get('%s|%s' % (family, places_))
    heavy = tables().get('%s|%s' % (family, weights))
    other = named(family, 'tf' if which == 'gene' else 'gene')
    if rows is None or index is None or index >= len(rows):
        return []
    return [{'name': str(other[place]), 'weight': round(float(weight), 2)}
            for place, weight in zip(rows[index], heavy[index])
            if 0 <= place < len(other) and np.isfinite(weight)]


def compounds(matrix, names, drugs, name):
    """What the CLUEreg database holds about one gene or one regulator: the compounds whose signature
    has it among the genes they target more, and those that target it less.  The matrix holds the two
    halves one under the other, as views.drugDatabase reads it, and a compound has a column of it for
    every signature LINCS measured of it, so a name is kept once."""
    found = np.flatnonzero(np.asarray(names) == name)
    if not len(found):
        return None
    row = int(found[0])
    half = len(names)
    answer = {}
    for side, offset in (('up', 0), ('down', half)):
        line = matrix[row + offset]
        if hasattr(line, 'todense'):            # the database is held by column, so take the row out
            line = np.asarray(line.todense()).ravel()
        where = np.flatnonzero(line)
        listed = {}
        for place in where:
            if place < len(drugs):
                listed.setdefault(str(drugs[place]), None)
        answer[side] = {'count': len(listed), 'compounds': sorted(listed, key=lambda one: one.lower())}
    return answer


def profile(name, which, symbol=None, ensembl=None, compoundsFound=None):
    """Everything the page of one gene or one regulator needs: for each set of networks the targeting
    of the name, the expression of its gene, and the regulators or targets it sits with.

    name: the gene's Ensembl id on a gene page, the regulator's symbol on a page of a regulator.
    symbol: the symbol to show.  ensembl: the gene the regulator is, where it is known; the expression
    of a regulator is the expression of that gene, since only the genes are named by Ensembl id."""
    sets = []
    for family, group, about in SETS:
        index = rowOf(family, which, name)
        if index is None:
            continue
        gene = index if which == 'gene' else (rowOf(family, 'gene', ensembl) if ensembl else None)
        targeting = ranked(family, which, index, 'z')
        expression = ranked(family, 'gene', gene, 'expression') if gene is not None else []
        sets.append({
            'family': family, 'group': group, 'about': about,
            'targeting': targeting, 'expression': expression,
            'highest': targeting[0]['name'] if targeting else None,
            'lowest': targeting[-1]['name'] if targeting else None,
            'mostExpressed': expression[0]['name'] if expression else None,
            'networks': len(targeting),
            'partners': partners(family, which, index),
        })
    return {'name': name, 'which': which, 'symbol': symbol, 'ensembl': ensembl,
            'sets': sets, 'compounds': compoundsFound,
            'found': bool(sets), 'built': built()}
