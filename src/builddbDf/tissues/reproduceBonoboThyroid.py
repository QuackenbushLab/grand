#!/usr/bin/env python3
"""GRAND database (https://grand.networkmedicine.org): Thyroid, GTEx, BONOBO-PANDA, netZooPy 0.10.0.

Computes the BONOBO-PANDA network of one of the 653 samples again from the inputs GRAND serves and
compares it with the network GRAND serves.

    reproduceBonoboThyroid.py GTEX-111CU-0226-SM-5GZXC male

Tool     netZooPy 0.10.0
         pip install "numpy<2" "pandas<3" "setuptools<81" https://github.com/netZoo/netZooPy/archive/refs/tags/0.10.0.zip
         The served networks were made in August 2023 with the class Ligress of the branch that brought
         BONOBO to netZooPy. Release 0.10.0 has the BONOBO function of that branch (compute_bonobo, same
         code) and not the class, so this script chains what the class called: the readers of
         netZooPy.ligress.io, compute_bonobo, then PANDA (netZooPy.panda.calculations) on the BONOBO matrix.
Inputs   https://granddb.s3.us-east-2.amazonaws.com/tissues/expression/GTEx_thyroid_allSex.txt   (comma-separated, 26,792 genes, 653 samples)
         https://granddb.s3.us-east-2.amazonaws.com/tissues/motif/MotifPriorGencode_p5.txt                  (prior for male donors)
         https://granddb.s3.us-east-2.amazonaws.com/tissues/motif/MotifPriorGencode_p5_female_PARonX.txt    (prior for female donors)
         https://granddb.s3.us-east-2.amazonaws.com/tissues/ppi/ppi_Gencode_p5.txt
         They are downloaded into --folder when they are not there. The sex of each donor is in the
         sample table of the GRAND page and in the GTEx subject phenotypes.
Output   THY_PANDA_BONOBO_<sample>.csv, 997 TFs (rows) by 26,469 genes (columns), as served at
         https://granddb.s3.us-east-2.amazonaws.com/tissues/networks/panda_bonobo/THY_PANDA_BONOBO_<sample>.csv

Method   1. genes = the genes of the expression table that are in the prior, sorted; TFs = the TFs of the
            PPI that are in the prior, sorted (mode_process='intersection'); the PPI is used as 0/1 with
            a diagonal of 1;
         2. BONOBO for the sample: expression in single precision, delta estimated from the data
            (tune_delta=True);
         3. PANDA with the BONOBO matrix in place of the co-expression matrix, the 0/1 PPI and the prior
            of the donor's sex, alpha 0.1, on CPU.

Needs    about 64 GB of memory (several 26,469 x 26,469 matrices) and about an hour for one sample.

Checked  December 2026, sample GTEX-111CU-0226-SM-5GZXC (male donor), netZooPy 0.10.0 with numpy 1.26.4:
         - the recipe, computed with the same functions in single precision and in blocks of rows (the
           machine at hand had 17 GB), gives the served network after the 40 steps PANDA takes: largest
           difference 2.6e-05, median 6e-08 (the served network was computed in double precision);
         - on a problem cut down to 300 genes and 40 samples, this script and the class Ligress give the
           same networks for two male and two female donors (1e-14).
         The script itself was not run at full size.
"""
import argparse
import os
import urllib.request

import numpy as np
import pandas as pd

GRAND = 'https://granddb.s3.us-east-2.amazonaws.com/tissues/'
EXPRESSION = 'expression/GTEx_thyroid_allSex.txt'
PRIOR = {'male': 'motif/MotifPriorGencode_p5.txt', 'female': 'motif/MotifPriorGencode_p5_female_PARonX.txt'}
PPI = 'ppi/ppi_Gencode_p5.txt'
SERVED = GRAND + 'networks/panda_bonobo/THY_PANDA_BONOBO_%s.csv'


def fetched(folder, key):
    """The file of the folder that holds this input; downloaded first when it is not there."""
    path = os.path.join(folder, os.path.basename(key))
    if not os.path.exists(path):
        print('Downloading %s' % (GRAND + key))
        urllib.request.urlretrieve(GRAND + key, path + '.part')
        os.replace(path + '.part', path)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('sample', help='sample name as in the served file, e.g. GTEX-111CU-0226-SM-5GZXC')
    parser.add_argument('sex', choices=['male', 'female'], help='sex of the donor: it selects the motif prior')
    parser.add_argument('--folder', default='thyroid_files', help='folder of the inputs and of the result')
    parser.add_argument('--no-check', action='store_true', help='do not compare with the network GRAND serves')
    args = parser.parse_args()

    from netZooPy.ligress import io
    from netZooPy.ligress.bonobo import compute_bonobo
    from netZooPy.panda import calculations as calc

    os.makedirs(args.folder, exist_ok=True)
    prior_file = fetched(args.folder, PRIOR[args.sex])
    ppi_file = fetched(args.folder, PPI)

    # the expression table is comma-separated and its sample names end in ".1"
    expression = pd.read_csv(fetched(args.folder, EXPRESSION), index_col=0)
    column = args.sample if args.sample in expression.columns else args.sample + '.1'

    # 1. genes and TFs, as Ligress(..., mode_process='intersection') builds them
    ppi, ppi_tfs = io.read_ppi(ppi_file)                                    # 0/1, diagonal of 1
    prior_tfs, prior_genes = io.read_motif_universe({column: prior_file}, mode='union')
    genes = sorted(set(expression.index).intersection(prior_genes))
    tfs = sorted(set(ppi_tfs).intersection(prior_tfs))
    motif, _, _ = io.read_motif(prior_file, tf_names=list(tfs), gene_names=list(genes), pivot=True)
    ppi = ppi.loc[tfs, tfs]
    expression = expression.loc[genes, :].astype('float32')                # precision='single'

    # 2. BONOBO: sample-specific correlation matrix, delta estimated from the data
    values = expression.values
    mean = np.mean(values, axis=1, keepdims=True)
    bonobo, delta, _ = compute_bonobo(values, mean, list(expression.columns).index(column), delta=None)
    print('%s: delta %.6f' % (args.sample, delta))

    # 3. PANDA on the BONOBO matrix
    network = calc.compute_panda(calc.normalize_network(bonobo),
                                 calc.normalize_network(ppi.values),
                                 calc.normalize_network(motif.astype(float).values),
                                 computing='cpu', alpha=0.1)

    out = pd.DataFrame(network, index=pd.Index(tfs, name='TF'), columns=genes)
    path = os.path.join(args.folder, 'THY_PANDA_BONOBO_%s.csv' % args.sample)
    out.to_csv(path)
    print('Written: %s, %d TFs x %d genes' % (path, out.shape[0], out.shape[1]))
    if not args.no_check:
        served = pd.read_csv(SERVED % args.sample, index_col=0)
        assert list(served.index) == list(out.index) and list(served.columns) == list(out.columns)
        print('Largest difference with the served network: %.3g' % np.abs(served.values - out.values).max())


if __name__ == '__main__':
    main()
