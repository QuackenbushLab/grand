#!/usr/bin/env python3
"""GRAND database (https://grand.networkmedicine.org): Breast cancer, GSE19783, BONOBO, netZooPy 0.10.0.

Computes the BONOBO miRNA-gene networks of the 101 samples again from the expression table GRAND serves
and compares each with the network GRAND serves.

    reproduceBonoboBreast.py --samples GSM496794       one sample
    reproduceBonoboBreast.py                           all 101 samples

Tool     netZooPy 0.10.0, class netZooPy.ligress.bonobo.Bonobo
         pip install "numpy<2" "pandas<3" "setuptools<81" https://github.com/netZoo/netZooPy/archive/refs/tags/0.10.0.zip
Input    https://granddb.s3.us-east-2.amazonaws.com/cancer/breast_cancer/bonobo/GSE19783_miRNA_mRNA_expression.csv
         19,888 rows (19,504 genes, then 384 miRNAs) by 101 samples, comma-separated
Output   networks/BRCA_mirna_bonobo_<sample>.csv, 384 miRNAs (rows) by 19,504 genes (columns), as served at
         https://granddb.s3.us-east-2.amazonaws.com/cancer/breast_cancer/bonobo/networks/BRCA_mirna_bonobo_<sample>.csv

Method   For each sample, BONOBO with the settings of the served networks, which are the defaults of
         run_bonobo: expression in single precision (precision='single'), the weight delta estimated from
         the data for each sample (delta=None), no sparsification (sparsify=False). BONOBO gives the
         sample-specific correlation matrix of all 19,888 rows; the served network is its block
         "miRNAs by genes" (rows 19,505 to 19,888, columns 1 to 19,504).

Needs    about 20 GB of memory (several 19,888 x 19,888 matrices) and a few minutes for each sample.

Checked  December 2026, sample GSM496794, netZooPy 0.10.0 with numpy 1.26.4: this recipe, run on blocks of
         genes with the delta of the whole table, gives the served file to 1e-16; in double precision
         it differs by 8.5e-06, and with delta 0.3 by 0.29. The whole script was not run at full
         size (the machine at hand had 17 GB).
"""
import argparse
import os

import numpy as np
import pandas as pd

GRAND = 'https://granddb.s3.us-east-2.amazonaws.com/cancer/breast_cancer/bonobo/'
EXPRESSION = GRAND + 'GSE19783_miRNA_mRNA_expression.csv'
SERVED = GRAND + 'networks/BRCA_mirna_bonobo_%s.csv'
N_GENES = 19504      # the first 19,504 rows of the expression table are genes, the last 384 are miRNAs
N_MIRNA = 384


def mirna_gene_network(bonobo, sample, n_genes=N_GENES, delta=None):
    """Run BONOBO for one sample and return its miRNA-by-gene block as a data frame.

    delta=None estimates the weight from the data, as for the served networks.
    """
    # an empty output folder keeps the matrix in memory instead of writing a text file of several GB
    bonobo.run_bonobo(output_folder='', keep_in_memory=True, sample_names=[sample],
                      delta=delta, precision='single', sparsify=False)
    full = bonobo.bonobos.pop(sample)            # all rows by all rows; the columns carry the names
    network = full.iloc[n_genes:, :n_genes]
    network.index = full.columns[n_genes:]
    return network


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--expression', default=EXPRESSION, help='expression table (default: the file GRAND serves)')
    parser.add_argument('--samples', nargs='*', default=[], help='samples to compute (default: all)')
    parser.add_argument('--outdir', default='networks')
    parser.add_argument('--no-check', action='store_true', help='do not compare with the networks GRAND serves')
    args = parser.parse_args()

    from netZooPy.ligress.bonobo import Bonobo

    # the table is comma-separated; the reader of netZooPy 0.10.0 expects tabs, so it is read here
    expression = pd.read_csv(args.expression, index_col=0)
    assert expression.shape[0] == N_GENES + N_MIRNA, 'unexpected number of rows: %d' % expression.shape[0]
    samples = args.samples or list(expression.columns)
    os.makedirs(args.outdir, exist_ok=True)

    bonobo = Bonobo(expression)
    for sample in samples:
        network = mirna_gene_network(bonobo, sample)
        network.to_csv(os.path.join(args.outdir, 'BRCA_mirna_bonobo_%s.csv' % sample))
        print('%s: %d miRNAs x %d genes, delta %.6f' % (sample, network.shape[0], network.shape[1], bonobo.delta[sample]))
        if not args.no_check:
            served = pd.read_csv(SERVED % sample, index_col=0)
            assert list(served.index) == list(network.index) and list(served.columns) == list(network.columns)
            print('   largest difference with the served network: %.3g' % np.abs(served.values - network.values).max())


if __name__ == '__main__':
    main()
