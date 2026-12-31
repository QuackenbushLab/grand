"""Builds grandapp/data/gene_profiles.npz, what the page of one gene and the page of one TF read.

A gene page answers three questions, and a TF page the same three: where in the body is it targeted
most, where is it expressed most, and which regulators or targets does it sit with.  None of that can
be worked out while a visitor waits, because every answer runs over whole networks, so it is worked
out here, once, and kept as a small table.

For each set of networks that were built the same way (the GTEx tissues, the TCGA cancers of 2021 and
the ten of 2024) this writes:

    <family>|networks          the object key of every network of the set, without its extension
    <family>|gene|names        the genes the set has, in the order of its rows
    <family>|gene|z            their standardised targeting, one column per network
    <family>|gene|expression   the median expression of each gene in the samples the networks were
                               built from, one column per network, where the file is in the bucket
    <family>|gene|regulators   for each gene, the rows of the five regulators whose edge to it is
                               heaviest, averaged over the networks of the set
    <family>|gene|weights      those five edge weights
    <family>|tf|names          the regulators of the set, and then the same four tables for them,
    <family>|tf|z              their targets in place of their regulators
    <family>|tf|targets
    <family>|tf|weights

The expression files name their genes by Ensembl gene id, as the networks do, while the regulators are
named by symbol, so only the genes have an expression table; a TF page reads the row of the gene it is.

Targeting is standardised within each network, as the targeting tabs and the volcano plots standardise
it (grandapp/targeting.py), so that one network can be compared with another.  Expression is left as
the file gives it: the three sets were quantified differently, so a value means something only next to
the values of its own set.

It reads every network of these sets from the bucket, one matrix at a time, so it takes a few hours
and about a gigabyte of memory per worker.  Run it again when a network of one of these sets is added
or replaced, or when the expression behind one changes:

    python src/builddbDf/geneProfiles.py grandapp/data/gene_profiles.npz

One network, to see that it still reads:

    python src/builddbDf/geneProfiles.py /tmp/one.npz --only tissues/networks/Whole_Blood.csv

The families here are the ones src/builddbDf/targetingReference.py uses, read from it, so that the two
files always describe the same networks.
"""
import io
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import boto3
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from targetingReference import BUCKET, REGION, FAMILIES, networks, plain, standardised  # noqa: E402

WORKERS = 4

# How many regulators of a gene, and how many targets of a regulator, the pages list.
REGULATORS = 5
TARGETS = 10

# The sets this builds for, and where the expression the networks were built from sits: a function of
# the network's object key, or None where the bucket has no such file.
BUILT = ('gtex', 'tcga_2021', 'tcga_2024')
EXPRESSION = {
    'gtex': lambda key: 'tissues/expression/' + key.split('/')[-1],
    'tcga_2021': lambda key: 'cancer/aggnets/expression/expression_tcga_%s.txt' % key.split('panda_')[-1][:-4],
    'tcga_2024': lambda key: ('cancer/aggnets/expression/recount3_tcga_%s_purity03_normlogcpm_'
                              'mintpm1_fracsamples01_tissueall_nodot.txt' % key.split('panda_tcga_')[-1][:-4]),
}


def client():
    return boto3.client('s3', region_name=REGION)


def matrix(s3, key):
    """One network, as it is served: regulators down the rows, genes across the columns."""
    body = s3.get_object(Bucket=BUCKET, Key=key)['Body'].read()
    return pd.read_csv(io.BytesIO(body), index_col=0)


def expression(s3, key):
    """The expression the networks of a set were built from: genes down the rows, samples across.
    The sets are kept in different formats, so the separator is taken from the first line."""
    body = s3.get_object(Bucket=BUCKET, Key=key)['Body'].read()
    first = body[:body.find(b'\n')].decode('utf-8', 'replace')
    apart = '\t' if first.count('\t') > first.count(',') else ','
    return pd.read_csv(io.BytesIO(body), index_col=0, sep=apart)


class Family:
    """What is known of one set of networks while it is being read: the names of its rows, the
    targeting of each of its networks, and the edge weights added up over them."""

    def __init__(self, name):
        self.name = name
        self.lock = threading.Lock()
        self.tfs = None            # the names the edge weights are added up over: the first network's
        self.genes = None
        self.edges = None          # the sum of those weights, regulators by genes
        self.counted = None        # how many networks each of them was seen in
        self.gene = {}             # network key -> standardised targeting of every gene
        self.tf = {}

    def add(self, key, table):
        values = table.to_numpy('float64')
        geneZ = standardised(values.sum(axis=0))
        tfZ = standardised(values.sum(axis=1))
        genes = np.array(table.columns, dtype=str)
        tfs = np.array(table.index, dtype=str)
        with self.lock:
            if self.genes is None:
                self.genes, self.tfs = genes, tfs
                self.edges = np.zeros(values.shape, dtype='float32')
                self.counted = np.zeros(values.shape, dtype='int16')
            self.gene[key] = pd.Series(geneZ, index=genes)
            self.tf[key] = pd.Series(tfZ, index=tfs)
            if np.array_equal(genes, self.genes) and np.array_equal(tfs, self.tfs):
                self.edges += values.astype('float32')
                self.counted += 1
            else:
                # the ten TCGA networks of 2024 were each built on their own genes: an edge the
                # network does not have is left out of its own mean, not counted as a zero
                aligned = table.reindex(index=self.tfs, columns=self.genes).to_numpy('float32')
                seen = np.isfinite(aligned)
                self.edges += np.where(seen, aligned, 0)
                self.counted += seen

    def names(self, which):
        """Every gene, or every regulator, that any network of the set has, in the order of the first
        network and then the rest, so that a network with genes of its own is not left out."""
        held = self.gene if which == 'gene' else self.tf
        backbone = self.genes if which == 'gene' else self.tfs
        found = list(backbone)
        known = set(found)
        for key in sorted(held):
            for name in held[key].index:
                if name not in known:
                    known.add(name)
                    found.append(name)
        return np.array(found, dtype=str)

    def table(self, which, keys, names):
        """The targeting of every network of the set, as one matrix in the order of the names."""
        held = self.gene if which == 'gene' else self.tf
        out = np.full((len(names), len(keys)), np.nan, dtype='float32')
        for column, key in enumerate(keys):
            out[:, column] = held[key].reindex(names).to_numpy('float32')
        return out

    def strongest(self, how_many, axis, mineNames, theirNames):
        """For each gene the regulators whose mean edge to it is heaviest (axis 0), or for each
        regulator its heaviest targets (axis 1): where each sits among theirNames, and the weight.

        The edge weights are added up over the networks that share the names of the first one, and an
        edge a network does not have is left out of its own mean rather than counted as a zero.  A
        name that first network does not have gets no list, which is a row of -1."""
        if self.edges is None or not self.counted.any():
            return None, None
        mean = np.where(self.counted > 0, self.edges / np.maximum(self.counted, 1), -np.inf)
        mine, theirs = (self.genes, self.tfs) if axis == 0 else (self.tfs, self.genes)
        if axis == 0:
            mean = mean.T                                  # a gene's regulators: genes down the rows
        how_many = min(how_many, mean.shape[1])
        places = np.argpartition(-mean, how_many - 1, axis=1)[:, :how_many]
        weights = np.take_along_axis(mean, places, axis=1)
        order = np.argsort(-weights, axis=1)
        places = np.take_along_axis(places, order, axis=1).astype('int32')
        weights = np.take_along_axis(weights, order, axis=1).astype('float32')
        places[~np.isfinite(weights)] = -1
        weights[~np.isfinite(weights)] = np.nan
        # from the places of the networks that were added up to the places of the file's own names
        theirPlace = {str(name): place for place, name in enumerate(theirNames)}
        onwards = np.array([theirPlace.get(str(name), -1) for name in theirs], dtype='int32')
        places = np.where(places >= 0, onwards[places], -1)
        minePlace = {str(name): place for place, name in enumerate(mineNames)}
        outPlaces = np.full((len(mineNames), how_many), -1, dtype='int32')
        outWeights = np.full((len(mineNames), how_many), np.nan, dtype='float32')
        for row, name in enumerate(mine):
            at = minePlace.get(str(name), -1)
            if at >= 0:
                outPlaces[at] = places[row]
                outWeights[at] = weights[row]
        return outPlaces, outWeights


def medians(s3, family, keys, names, how):
    """The median expression of every name of the set, one column per network."""
    where = EXPRESSION.get(family)
    out = np.full((len(names), len(keys)), np.nan, dtype='float32')
    if where is None:
        return out
    for column, key in enumerate(keys):
        try:
            table = expression(s3, where(key))
        except Exception as trouble:                        # a set whose expression is not served
            print('   no expression for %s (%s)' % (key, trouble), file=sys.stderr)
            continue
        values = table.median(axis=1, numeric_only=True)
        values.index = [str(name).split('.')[0] for name in values.index]
        values = values[~values.index.duplicated()]
        out[:, column] = values.reindex([str(name).split('.')[0] for name in names]).to_numpy('float32')
        print('   expression of %s: %d of %d %ss' %
              (key, int(np.isfinite(out[:, column]).sum()), len(names), how))
    return out


def build(destination, only=None):
    s3 = client()
    keys = networks(s3) if only is None else {family: [only] for family in BUILT
                                              if FAMILIES[family](only)}
    out = {}
    for family in BUILT:
        mine = keys.get(family, [])
        if not mine:
            continue
        print('%s: %d networks' % (family, len(mine)))
        held = Family(family)
        started = time.time()

        def one(key):
            begun = time.time()
            held.add(key, matrix(s3, key))
            print('   %-62s %5.0f s' % (key, time.time() - begun))

        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            list(pool.map(one, mine))
        order = sorted(held.gene)
        genes, tfs = held.names('gene'), held.names('tf')
        out['%s|networks' % family] = np.array([plain(key) for key in order], dtype=str)
        out['%s|gene|names' % family] = genes
        out['%s|tf|names' % family] = tfs
        out['%s|gene|z' % family] = held.table('gene', order, genes)
        out['%s|tf|z' % family] = held.table('tf', order, tfs)
        places, weights = held.strongest(REGULATORS, axis=0, mineNames=genes, theirNames=tfs)
        if places is not None:
            out['%s|gene|regulators' % family] = places
            out['%s|gene|weights' % family] = weights
        places, weights = held.strongest(TARGETS, axis=1, mineNames=tfs, theirNames=genes)
        if places is not None:
            out['%s|tf|targets' % family] = places
            out['%s|tf|weights' % family] = weights
        print('   %d networks read in %.0f s, %d genes and %d regulators, the heaviest edges over %d '
              'networks' % (len(order), time.time() - started, len(genes), len(tfs),
                            int(held.counted.max()) if held.counted is not None else 0))
        out['%s|gene|expression' % family] = medians(s3, family, order, genes, 'gene')
        held.edges = held.counted = None

    np.savez_compressed(destination, **out)
    print('wrote %s, %.1f MB' % (destination, os.path.getsize(destination) / 1e6))


if __name__ == '__main__':
    where = sys.argv[1] if len(sys.argv) > 1 else 'grandapp/data/gene_profiles.npz'
    single = sys.argv[sys.argv.index('--only') + 1] if '--only' in sys.argv else None
    build(where, single)
