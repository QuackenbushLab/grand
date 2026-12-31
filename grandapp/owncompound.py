"""A visitor's own compound in CLUEreg.

CLUEreg compares a query, the names with high and with low targeting, with the targeting profile of
each compound of its database.  With the query a visitor may send the profile of a compound the
database does not hold, and it is scored against the query as a compound of the database is:

    overlap, cosine  the formulas of the result table, on a database of one compound
    p-value          the share of the 10,000 random queries of the null tables that score a cosine at
                     least as extreme against the compound.  src/builddbDf/drugs/lincs/nulls.py writes
                     those queries next to the database (sparse_randomqueries.npz for genes,
                     sparse_randomqueriestf.npz for TFs), so the compound meets the very lists the
                     compounds of the database met
    tau              the same share among the compounds of the database taken as queries
    q-value          the p-value corrected together with those of the compounds searched, as one more
    rank             where its overlap puts it in each of the two result tables

A compound of the database sent as a visitor's own gets the overlap, cosine, p-value and tau of its
row in the result table.

Everything here computes on what it is given, except randomQueries, which reads the two files;
views.clueregResults puts the pieces together.
"""
import os

import numpy as np
import scipy.sparse
from statsmodels.stats import multitest

FOLDER  = 'src/cluereg/data'
QUERIES = {1: 'sparse_randomqueries.npz', 0: 'sparse_randomqueriestf.npz'}    # genes, TFs
SENSES  = ('reverse', 'similar')

_randomQueries = {}
_signatures    = {}


def sizes(queries):
    """The length of each row of queries as a vector; 1 for an empty row, as nulls.py has it, so
    that an empty query scores 0 instead of dividing by zero."""
    size = np.sqrt(np.asarray(queries.multiply(queries).sum(axis=1), dtype=np.float64).ravel())
    size[size == 0] = 1.0
    return size


def randomQueries(gene, names):
    """The random queries of a database's null table and their sizes: one row for each query, +1 at
    the names it lists as up and -1 at the ones it lists as down.  None if the file is not there or
    is not over the database's names, and then the compound gets no p-value.  Read once per worker,
    and again when the file changes."""
    path = os.path.join(FOLDER, QUERIES[gene])
    try:
        stat = os.stat(path)
    except FileNotFoundError:
        return None
    version = (stat.st_size, stat.st_mtime_ns)
    if _randomQueries.get(gene, (None,))[0] != version:
        queries = scipy.sparse.load_npz(path).tocsr().astype(np.float64)
        _randomQueries[gene] = (version, queries, sizes(queries))
    queries, size = _randomQueries[gene][1:]
    return (queries, size) if queries.shape[1] == names else None


def signatures(profiles):
    """The compounds of a database as queries, and their sizes.  profiles is the database with the
    two halves of each compound added together (names x compounds); kept for as long as it is."""
    kept = _signatures.get(id(profiles))
    if kept is None or kept[0] is not profiles:
        queries = profiles.transpose().tocsr()
        kept = _signatures[id(profiles)] = (profiles, queries, sizes(queries))
    return kept[1:]


def column(up, down):
    """A compound as the database stores one: a column in two halves, +1 at its names with high
    targeting in the first and -1 at its names with low targeting in the second.  up and down mark
    those names with 1 among the names of the database."""
    stored = np.concatenate([up, -np.asarray(down)]).astype(np.float64)
    return scipy.sparse.csc_matrix(stored.reshape(-1, 1))


def cosines(queries, size, profile):
    """The cosine of each query with a compound's profile (+1, -1 and 0 over the names).

    The arithmetic of nulls.py, value for value: the product, divided by the size of the query, then
    by the size of the profile.  The null tables hold these numbers for the compounds of the
    database, so a tie with the compound's own cosine falls on the same side here as there."""
    profile = np.asarray(profile, dtype=np.float64)
    own     = np.sqrt(np.dot(profile, profile))
    return np.asarray(queries @ profile, dtype=np.float64).ravel() / size / (own if own else 1.0)


def share(null, cosine, sense):
    """The share of the null values at or beyond the cosine: at or above it for the question whether
    the compound resembles the query, at or below it for whether it reverses it."""
    beyond = null >= cosine if sense == 'similar' else null <= cosine
    return float(np.sum(beyond)) / len(null)


def place(overlaps, overlap, sense):
    """Where the compound's overlap puts it in a result table, and how many compounds of the table
    have that same overlap.  The table of the compounds that reverse the query has the largest
    overlap first, the table of the ones that resemble it the smallest."""
    overlaps = np.asarray(overlaps)
    ahead    = overlaps > overlap if sense == 'reverse' else overlaps < overlap
    return int(np.sum(ahead)) + 1, int(np.sum(overlaps == overlap))


def corrected(pvalues, pvalue):
    """The compound's p-value corrected for multiple testing (Benjamini-Hochberg) with those of the
    compounds searched, as one more of them."""
    return float(multitest.fdrcorrection(np.append(np.asarray(pvalues, dtype=np.float64), pvalue))[1][-1])


def zscore(fromRandom, cosine):
    """Where the cosine sits in the cosines of the random queries: their mean is 0 of the scale and
    their standard deviation its unit.  None when there are no random queries to compare with, or
    when they are all the same value."""
    if fromRandom is None or len(fromRandom) < 2:
        return None
    spread = float(np.std(fromRandom, ddof=1))
    if not spread or not np.isfinite(spread):
        return None
    return round((cosine - float(np.mean(fromRandom))) / spread, 2)


def score(up, down, queryUp, queryDown, profiles, randoms, overlaps, pvalues, scores):
    """What a result row holds, for a visitor's own compound, in each of the two senses.

    up, down             the compound: 1 at its names with high and with low targeting, among the names
                         of the database; a name in both counts for neither
    queryUp, queryDown   the query, marked the same way
    profiles             the database, names x compounds, the two halves of each compound added
    randoms              what randomQueries returns
    overlaps             the overlap of each compound the query searched
    pvalues              for each sense, the p-value of each compound searched, or None if unknown
    scores               the function that scores a query against a database: views.overlapAndCosine

    Returns the overlap, the cosine (rounded as the result rows round it) and the z-score of that
    cosine among the random queries, how many names of each list the database has, and for each
    sense the p-value, q-value, tau and rank; None where a file it needs is missing."""
    up, down = np.asarray(up), np.asarray(down)
    stored   = column(up, down)
    half     = len(up)
    profile  = stored[:half, :] + stored[half:, :]
    overlap, cosine = scores(queryUp, queryDown, stored, profile)
    overlap, cosine = float(overlap[0]), round(cosine[0], 4)
    profile  = np.asarray(profile.todense()).ravel()
    fromRandom   = cosines(randoms[0], randoms[1], profile) if randoms is not None else None
    fromDatabase = cosines(*signatures(profiles), profile)
    found = {'up': int(np.count_nonzero(up)), 'down': int(np.count_nonzero(down)),
             'names': int(np.count_nonzero(profile)), 'overlap': overlap, 'cosine': float(cosine),
             'searched': int(len(overlaps)), 'zval': zscore(fromRandom, cosine)}
    for sense in SENSES:
        pvalue = share(fromRandom, cosine, sense) if fromRandom is not None else None
        qvalue = None
        if pvalue is not None and pvalues.get(sense) is not None:
            qvalue = round(corrected(pvalues[sense], pvalue), 4)
        rank, tied = place(overlaps, overlap, sense)
        found[sense] = {'pval': pvalue, 'qval': qvalue, 'tval': round(share(fromDatabase, cosine, sense), 4),
                        'rank': rank, 'tied': tied}
    return found
