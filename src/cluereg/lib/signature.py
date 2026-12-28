"""The targeting profile of a compound, from PANDA networks, in the form CLUEreg takes.

    python signature.py --treated treated.csv [more ...] --control control.csv [more ...] [--out compound] [--cutoff 2]

A network is a file as the netZoo tools and GRAND write them: an adjacency matrix with the TFs in the
rows and the genes in the columns, named in the first column and in the first line, or a list of
edges with the columns TF, gene, weight (or TF, gene, motif, weight, as PANDA saves it), with or
without a header.  Either is separated by commas, tabs or spaces, and holds one network.
The networks of the two sides should be built in the same way: same tool, same motif and
protein-protein interaction priors, same genes.

For each TF the script takes its targeting, the sum of the weights of its edges, and for each gene
the sum of the weights of the edges that reach it; with several networks on a side, their mean.  The
difference, treated minus control, is standardised across the TFs (and, apart, across the genes).
The names more than `cutoff` standard deviations above the mean have high targeting under the
compound, the names as far below it have low targeting.  CLUEreg's database draws the line at the
same place, 2, for the targeting of its compounds, which it standardises across them.

It writes, with a name on each line:

    <out>_TF_up.txt     <out>_TF_down.txt       TFs with high and with low targeting
    <out>_gene_up.txt   <out>_gene_down.txt     genes with high and with low targeting

to paste under "Score a compound of your own" at https://grand.networkmedicine.org/analysis/, or to
send to the API as own_up and own_down (https://grand.networkmedicine.org/redoc/), and
<out>_TF_scores.csv and <out>_gene_scores.csv with the numbers behind the lists.  CLUEreg knows 644
TFs, by their symbol, and 12,282 genes, by their symbol or Ensembl ID; it leaves other names out.

The profile of a disease, to query CLUEreg with, is made the same way from the networks of the
disease and of its control.

Requires numpy and pandas.
"""
import argparse
import re
import sys

import numpy as np
import pandas as pd


LINES = 2000000        # of a list of edges read at a time


def _number(text):
    try:
        float(text)
        return True
    except ValueError:
        return False


def read_network(path, layout='auto'):
    """The targeting of the TFs and of the genes of one network file, as two Series."""
    with open(path) as f:
        first, second = f.readline(), f.readline()
    if not second.strip():
        sys.exit('%s: no network in this file' % path)
    sep    = ',' if ',' in first else ('\t' if '\t' in first else r'\s+')
    split  = (lambda line: line.strip().split(sep)) if sep != r'\s+' else (lambda line: line.split())
    width  = len(split(second))
    if layout == 'auto':
        # An edge is two names, then one or two numbers; a row of a matrix is a name, then a number for each gene.
        layout = 'edges' if width in (3, 4) else 'matrix'
    if layout == 'edges':
        if width not in (3, 4):
            sys.exit('%s: a list of edges has the columns TF, gene, weight, or TF, gene, motif, weight; '
                     'this file has %d columns' % (path, width))
        weight = width - 1
        header = None if _number(split(first)[-1].strip('"\'')) else 0
        tfs, genes = [], []
        # In parts: the list of a whole network has a line for every pair of a TF and a gene.
        for part in pd.read_csv(path, sep=sep, header=header, names=list(range(width)), usecols=[0, 1, weight],
                                dtype={0: str, 1: str}, keep_default_na=False,
                                na_values={weight: ['', 'NA', 'NaN', 'nan']}, chunksize=LINES):
            if not pd.api.types.is_numeric_dtype(part[weight]):
                sys.exit('%s: the last column of a list of edges should hold the weights, and they are not all numbers' % path)
            tfs.append(part.groupby(0, sort=False)[weight].sum())
            genes.append(part.groupby(1, sort=False)[weight].sum())
        tfs, genes = (pd.concat(parts).groupby(level=0, sort=False).sum() for parts in (tfs, genes))
    else:
        matrix = pd.read_csv(path, sep=sep, index_col=0)
        matrix.index, matrix.columns = matrix.index.astype(str), matrix.columns.astype(str)
        if not all(pd.api.types.is_numeric_dtype(kind) for kind in matrix.dtypes):
            sys.exit('%s: read as an adjacency matrix, but not all its cells are numbers. A list of edges holds one '
                     'network, in the columns TF, gene, weight, or TF, gene, motif, weight; this file has %d columns'
                     % (path, width))
        if all(_number(name) for name in matrix.index[:50]):
            sys.exit('%s: this matrix does not name its rows; the script needs the names of the TFs, '
                     'in the first column, and of the genes, in the first line' % path)
        tfs, genes = matrix.sum(axis=1), matrix.sum(axis=0)
        # A name the file lists twice counts once, with all its edges.
        tfs, genes = tfs.groupby(level=0, sort=False).sum(), genes.groupby(level=0, sort=False).sum()
    print('%s: %s, %d TFs and %d genes' % (path, 'list of edges' if layout == 'edges' else 'adjacency matrix', len(tfs), len(genes)))
    return tfs, genes


def side(paths, layout='auto'):
    """The mean targeting over the networks of one side: of the TFs, and of the genes."""
    tfs, genes = zip(*(read_network(path, layout) for path in paths))
    return pd.concat(tfs, axis=1, join='inner').mean(axis=1), pd.concat(genes, axis=1, join='inner').mean(axis=1)


def profile(treated, control):
    """A table of the names both sides have: their targeting on each side, the difference, and the
    difference standardised across the names (z)."""
    table = pd.concat([treated.rename('treated'), control.rename('control')], axis=1, join='inner')
    table['difference'] = table['treated'] - table['control']
    spread     = table['difference'].std(ddof=1)
    table['z'] = (table['difference'] - table['difference'].mean()) / spread if spread and np.isfinite(spread) else 0.0
    return table


def lists(table, cutoff=2.0):
    """The names with high and with low targeting, the furthest from the mean first."""
    up, down = table[table['z'] > cutoff], table[table['z'] < -cutoff]
    return list(up.sort_values('z', ascending=False, kind='stable').index), list(down.sort_values('z', kind='stable').index)


def main(arguments=None):
    parser = argparse.ArgumentParser(description='The targeting profile of a compound, from PANDA networks, for CLUEreg.')
    parser.add_argument('--treated', nargs='+', required=True, help='network(s) of the samples treated with the compound')
    parser.add_argument('--control', nargs='+', required=True, help='network(s) of the control samples')
    parser.add_argument('--out', default='compound', help='start of the names of the files written (default: compound)')
    parser.add_argument('--cutoff', type=float, default=2.0, help='standard deviations from the mean (default: 2)')
    parser.add_argument('--layout', choices=['auto', 'matrix', 'edges'], default='auto',
                        help='how the network files are laid out (default: found from the file)')
    asked = parser.parse_args(arguments)
    treatedTF, treatedGene = side(asked.treated, asked.layout)
    controlTF, controlGene = side(asked.control, asked.layout)
    for kind, treated, control in (('TF', treatedTF, controlTF), ('gene', treatedGene, controlGene)):
        table = profile(treated, control)
        if len(table) < max(len(treated), len(control)):
            print('%ss: %d are in the networks of both sides, of %d and %d' % (kind, len(table), len(treated), len(control)))
        if not len(table):
            sys.exit('The networks of the two sides have no %s in common.' % kind)
        up, down = lists(table, asked.cutoff)
        table.rename_axis(kind).to_csv('%s_%s_scores.csv' % (asked.out, kind))
        for sense, names in (('up', up), ('down', down)):
            with open('%s_%s_%s.txt' % (asked.out, kind, sense), 'w') as f:
                f.write(''.join(name + '\n' for name in names))
        print('%ss: %d with high targeting, %d with low targeting, of %d  ->  %s_%s_up.txt, %s_%s_down.txt'
              % (kind, len(up), len(down), len(table), asked.out, kind, asked.out, kind))


if __name__ == '__main__':
    main()
