"""How unusual the targeting of a gene or of a TF is in one network, next to the networks like it.

The targeting score a page shows is standardised within its network: it says which genes are targeted
most there, not which are targeted differently there than elsewhere.  The volcano plot of a targeting
tab answers the second question, and for that it needs the other networks of the same kind: the 38
aggregate GTEx tissue networks, the 26 TCGA cancer networks of 2021, the 10 of 2024, and the two sets
of 38 PUMA networks.  data/targeting_reference.npz holds, for each of those families and for each name
in it, the sum and the sum of squares of the standardised targeting over the networks of the family,
written by src/builddbDf/targetingReference.py; mean and spread follow from them, and the network on
the page is left out of its own family's mean and spread, so that nothing is compared with itself.

A name is then placed by

    d = (its targeting here - the mean of the family without this network) / the spread of that family

in standard deviations, and the evidence by a two-sided t-test with the degrees of freedom the family
leaves, corrected over all the names tested (Benjamini-Hochberg).  Comparing two networks subtracts
their two deviations, which under the same model has a spread of sqrt(2).

A network of no family - an upload, a single sample, a compound - has nothing to be compared with, and
the page says so instead of drawing a plot.
"""
import os

import numpy as np
from scipy import stats

REFERENCE = os.path.join(os.path.dirname(__file__), 'data', 'targeting_reference.npz')

# What each family is called on the page, and the networks it holds.
FAMILIES = {
    'gtex':            'the %d aggregate GTEx tissue networks',
    'tcga_2021':       'the %d aggregate TCGA cancer networks of 2021',
    'tcga_2024':       'the %d aggregate TCGA cancer networks of 2024',
    'puma_targetscan': 'the %d PUMA tissue networks built with TargetScan',
    'puma_miranda':    'the %d PUMA tissue networks built with miRanda',
}

_reference = {}


def reference():
    """The file, read once per worker; {} when it is not on the server."""
    if not _reference:
        if not os.path.exists(REFERENCE):
            return {}
        with np.load(REFERENCE, allow_pickle=True) as held:
            _reference.update({name: held[name] for name in held.files})
    return _reference


def plain(key):
    """An object key without the extension of its file, as the reference lists it."""
    for end in ('.csv', '.txt', '.h5'):
        if str(key).endswith(end):
            return str(key)[:-len(end)]
    return str(key)


def familyOf(key):
    """The family a network belongs to, by its object key, and None for a network of no family."""
    held = reference()
    for family in FAMILIES:
        networks = held.get('%s|networks' % family)
        if networks is not None and plain(key) in set(networks.tolist()):
            return family
    return None


def named(family, how):
    """The names of a family and the two sums over its networks: (names, sum, sum of squares, n)."""
    held = reference()
    side = 'gene' if how == 'gene' else 'tf'
    return (held['%s|%s|names' % (family, side)], held['%s|%s|sum' % (family, side)].astype(float),
            held['%s|%s|square' % (family, side)].astype(float), len(held['%s|networks' % family]))


def standardised(sums):
    """Targeting as the pages show it: the sums over the names of one network, standardised."""
    sums = np.asarray(sums, dtype=float)
    spread = sums.std(ddof=0)
    return (sums - sums.mean()) / spread if spread else np.zeros(len(sums))


def corrected(pvalues):
    """Benjamini-Hochberg over the names tested."""
    pvalues = np.asarray(pvalues, dtype=float)
    n = len(pvalues)
    if not n:
        return pvalues
    order = np.argsort(pvalues)
    stepped = np.minimum.accumulate((pvalues[order] * n / np.arange(1, n + 1))[::-1])[::-1]
    qvalues = np.empty(n)
    qvalues[order] = stepped
    return np.minimum(qvalues, 1.0)


def deviations(names, scores, family, leaveOut=True, how='gene'):
    """How far each name's targeting sits from the same name in the other networks of the family.

    names, scores: the names of one network and their standardised targeting.
    leaveOut: whether this network is one of the family's, and so has to be left out of its mean.

    Returns (the names the family also holds, the difference between the targeting here and the mean
    of the family, the spread of the family for each name, the degrees of freedom).  The difference is
    what a plot shows on its x axis, in the units of the standardised targeting itself; divided by the
    spread it becomes the deviation that is tested.  The names the family does not hold are dropped,
    as there is nothing to compare them with.
    """
    held, total, squares, count = named(family, how)
    where = {name: i for i, name in enumerate(held.tolist())}
    kept = np.array([name in where for name in names])
    if not kept.any():
        return np.array([]), np.array([]), np.array([]), 0
    at = np.array([where[name] for name in np.asarray(names)[kept].tolist()])
    scores = np.asarray(scores, dtype=float)[kept]
    others = count - 1 if leaveOut else count
    if others < 3:
        return np.asarray(names)[kept], np.zeros(kept.sum()), np.ones(kept.sum()), 0
    mean = (total[at] - scores) / others if leaveOut else total[at] / count
    var = (squares[at] - scores ** 2) / others - mean ** 2 if leaveOut else squares[at] / count - mean ** 2
    spread = np.sqrt(np.maximum(var, 1e-12))
    return np.asarray(names)[kept], scores - mean, spread, others - 1


def tested(deviation, freedom):
    """The two-sided P-value of each deviation, and the corrected one."""
    if not len(deviation) or freedom < 1:
        return np.ones(len(deviation)), np.ones(len(deviation))
    pvalues = 2 * stats.t.sf(np.abs(np.asarray(deviation)), df=freedom)
    return pvalues, corrected(pvalues)


# A point of the plot carries its name, so the names are kept short: the symbols where the network
# writes Ensembl IDs, as the bar charts do.
def plot(names, sums, key, how='gene', symbols=None, other=None, most=6000):
    """What a targeting tab draws beside its bars, or None when the network has nothing to compare with.

    names, sums: the names of one network and their targeting (the sums of the edge weights).
    key: the object key of that network, which says which family it belongs to.
    other: (names, sums, key) of a second network, for the comparison tab; the plot is then of the
    difference between the two, each measured against its own family.
    most: the most points to draw; the rest of the names are tested and counted but not drawn.

    Returns {'family', 'name', 'x', 'y', 'tested', 'drawn', 'every', 'passing', 'most'}: the names,
    the difference in targeting, and -log10 of the corrected P-value, ready for the canvas.
    """
    family = familyOf(key)
    if family is None or not len(names):
        return None
    names, difference, spread, freedom = deviations(np.asarray(names), standardised(sums), family, how=how)
    if not len(names):
        return None
    deviation = difference / spread
    if other is not None:
        otherFamily = familyOf(other[2])
        if otherFamily is None:
            return None
        otherNames, otherDifference, otherSpread, otherFreedom = deviations(
            np.asarray(other[0]), standardised(other[1]), otherFamily, how=how)
        where = {name: i for i, name in enumerate(otherNames.tolist())}
        kept = np.array([name in where for name in names.tolist()])
        if not kept.any():
            return None
        at = np.array([where[name] for name in names[kept].tolist()])
        # The second network less the first, as the bars of that tab show it, each network measured
        # against its own family; two deviations of spread 1 make a difference of spread sqrt(2).
        names = names[kept]
        difference = otherDifference[at] - difference[kept]
        deviation = (otherDifference[at] / otherSpread[at] - deviation[kept]) / np.sqrt(2.0)
        freedom, family = min(freedom, otherFreedom), otherFamily
    pvalues, qvalues = tested(deviation, freedom)
    drawn, every = thinned(deviation, most)
    shown = names[drawn]
    if symbols is not None and len(shown) and str(shown[0])[:4] == 'ENSG':
        shown = np.asarray(symbols(shown))
    these = FAMILIES[family] % len(reference()['%s|networks' % family])
    return {'family': these,
            'about': ('between the two networks, each of them against the networks of its own kind'
                      if other is not None else 'than in ' + these),
            'name': shown.tolist(),
            'x': [round(float(value), 3) for value in difference[drawn]],
            'y': [round(float(-np.log10(max(value, 1e-300))), 3) for value in qvalues[drawn]],
            'tested': int(len(deviation)),
            'drawn': int(len(drawn)),
            'every': int(every),
            'passing': int((qvalues < 0.05).sum()),
            'most': round(float(np.max(np.abs(deviation))), 2) if len(deviation) else 0.0}


def thinned(deviation, most):
    """Which points a plot of this many names draws, and how thinly the rest are sampled.

    Everything is drawn while the names are few.  Beyond that, half the places go to the names that
    deviate most, which carry what the plot is about, and the other half to every n-th of the rest in
    that same order, so that the cloud in the middle keeps its shape and its edges.  The page says how
    many of the names are drawn."""
    order = np.argsort(-np.abs(np.asarray(deviation, dtype=float)))
    if len(order) <= most:
        return order, 1
    half = most // 2
    rest = order[half:]
    every = int(np.ceil(len(rest) / float(most - half)))
    return np.concatenate([order[:half], rest[::every]]), every
