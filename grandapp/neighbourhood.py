"""The part of a network around the genes or the regulators a visitor named.

A network of GRAND has a weight on every regulator-gene pair, so every gene is one step from every
regulator and "the network around a gene" only means something once the weak edges are left out.  A
step here follows the STRONGEST edges of a node: from a gene to the regulators that target it most,
and from a regulator to the genes it targets most.  Radius 0 is the gene itself with its regulators,
which is what the network view has always shown; radius 1 adds the genes that share a strongest
regulator with it, radius 2 the regulators of those genes, and so on.

The sets are capped (MOST_GENES, MOST_REGULATORS): a step multiplies them by the number of edges it
follows, and a drawing of more than a few hundred nodes says nothing anyway.  The view then keeps the
heaviest edges of what is left, as it does without a radius.
"""
import numpy as np

# How many of a node's strongest edges a step follows, and how far the sets may grow.
EDGES_FOLLOWED = 5
MOST_GENES = 300
MOST_REGULATORS = 100


def strongest(series, how_many):
    """The names of the largest values of a row or a column, the largest first."""
    if series.empty:
        return []
    return list(series.sort_values(ascending=False).index[:how_many])


def around(df, genes=(), regulators=(), radius=1, edges=EDGES_FOLLOWED):
    """The part of `df` (regulators in the rows, genes in the columns) within `radius` steps of the
    names given, following the `edges` strongest edges of each node.

    Returns the smaller network and how many genes and regulators it holds.  Names the network does
    not have are left out; with none of them in it, the network is returned whole.
    """
    genes = [name for name in genes if name in df.columns]
    regulators = [name for name in regulators if name in df.index]
    if not genes and not regulators:
        return df, 0, 0
    inGenes, inRegulators = list(dict.fromkeys(genes)), list(dict.fromkeys(regulators))
    for step in range(max(0, int(radius))):
        # a step out of the genes, then out of the regulators: each follows the strongest edges
        grown = list(inRegulators)
        for name in inGenes:
            grown.extend(strongest(df[name], edges))
        inRegulators = list(dict.fromkeys(grown))[:MOST_REGULATORS]
        grown = list(inGenes)
        for name in inRegulators:
            grown.extend(strongest(df.loc[name], edges))
        inGenes = list(dict.fromkeys(grown))[:MOST_GENES]
        if len(inGenes) >= MOST_GENES and len(inRegulators) >= MOST_REGULATORS:
            break
    rows = df.loc[inRegulators] if inRegulators else df
    columns = rows.loc[:, inGenes] if inGenes else rows
    return columns, len(columns.columns), len(columns.index)


def asked(value, most=3):
    """The radius a visitor asked for: a whole number between 0 and `most`, 0 when nothing was typed."""
    try:
        return max(0, min(int(value), most))
    except (TypeError, ValueError):
        return 0
