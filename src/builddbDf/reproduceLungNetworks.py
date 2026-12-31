#!/usr/bin/env python3
"""GRAND database (https://grand.networkmedicine.org): Lung and Lung adenocarcinoma, networks built
separately for men and for women, PANDA and PANDA-LIONESS, netZooPy 0.9.10.

Computes the PANDA network of the men or of the women of a data set again from the inputs GRAND
serves, then the LIONESS networks of the samples asked for, and compares each with the network
GRAND serves.

    reproduceLungNetworks.py lgrc female                          the network of the 59 women
    reproduceLungNetworks.py lgrc female --samples GSM1149950     and the network of this woman

Sets     gtex_2023_08, gtex_2023_02, lgrc                         on the Lung page
         tcga_2023_08, tcga_2023_02, gse68465_2023_08,
         gse68465_2023_01, gis031                                 on the Lung adenocarcinoma page
         GTEx, TCGA and GEO GSE68465 were run twice; the number is the month of the run.
Tool     netZooPy 0.9.10, classes Panda and Lioness; Python 3.9 or 3.10
         pip install "numpy<1.24" "pandas<2" "setuptools<81" tables https://github.com/netZoo/netZooPy/archive/refs/tags/0.9.10.zip
Inputs   under https://granddb.s3.us-east-2.amazonaws.com/, downloaded into --folder when they are not there
         expression   ..._expression.csv in the folder of the set (SETS below): genes by samples, the
                      men first; empty where the run was given no value (genes of the Y chromosome in women)
         prior        TF, gene, weight. GTEx and TCGA: tissues/motif/MotifPriorGencode_p5.txt for the men,
                      tissues/motif/MotifPriorGencode_p5_female_PARonX.txt for the women. The others:
                      ..._<sex>_motif.tsv in the folder of the set, with gene symbols
         PPI          tissues/ppi/ppi_Gencode_p5.txt: TF, TF, weight
Output   <folder>/computed/, under the names of the served files

Method   1. PANDA on the samples of one sex, with the genes both the expression and the prior have
            (modeProcess='intersection'), alpha 0.1;
         2. LIONESS: for each sample asked for, PANDA once more on the N - 1 other samples, then
            N x (network of all N) - (N - 1) x (network without the sample).
         In single precision, as the authors' runs, on a GPU, were: S in the Precision column of the pages.

Estimates of the FIRST GENE of these networks are not reliable: TSPAN6 (ENSG00000000003) in GTEx and
TCGA, A1BG-AS1 in LGRC, A1CF in GSE68465, A1BG in GIS031. In this mode, netZooPy up to 0.9.10 writes the
inputs of the genes it leaves out over the first gene, which ends up the most targeted of all (corrected
since: https://netzoo.github.io/#changes-that-may-affect-results). This script runs 0.9.10 and gives the
networks as they were published, that gene included.

Checked  December 2026, all eight sets, men and women. The PANDA networks come back to 0.0025 (their edges
         run from -10 to 23) and one LIONESS network of each to 0.25 (from -900 to 460); correlation 0.999995
         or more.
         GIS031 has an exception: 127 genes of the men and 151 of the women have the same expression in all
         samples, so their correlations are rounding errors, which LIONESS multiplies by the number of
         samples. Their edges differ by up to 1.2, and 114 in a LIONESS network; the other genes come
         back as above.
Needs    for the PANDA network and one sample, with 6 to 8 threads: 36 GB of memory and half an hour for GTEx
         and TCGA, 17 GB and 15 minutes for GIS031, 10 GB and 10 minutes for LGRC and GSE68465. With
         --precision double, up to twice that memory.

Publications: Saha et al., Biology of Sex Differences 2024 (doi 10.1186/s13293-024-00634-y) and Saha
et al., npj Aging 2025 (doi 10.1038/s41514-025-00247-8). Their analyses of these networks are in
https://github.com/Enakshi-Saha/Sex-Differences-Lung-Adenocarcinoma and
https://github.com/Enakshi-Saha/Aging-LUAD.
"""
import argparse
import os
import urllib.request

import numpy as np
import pandas as pd

GRAND = 'https://granddb.s3.us-east-2.amazonaws.com/'
PRIOR = {'male': 'tissues/motif/MotifPriorGencode_p5.txt',
         'female': 'tissues/motif/MotifPriorGencode_p5_female_PARonX.txt'}
PPI = 'tissues/ppi/ppi_Gencode_p5.txt'
# the folder of a set, what its files are about, its run, how many men it has (the first columns of
# its expression table), and its prior files where they are not in its folder
SETS = {
    'gtex_2023_08':     ('tissues/networks/lung_gtex_panda_lioness_2023_08/', 'lung_gtex', '2023_08', 395, PRIOR),
    'gtex_2023_02':     ('tissues/networks/lung_gtex_panda_lioness_2023_02/', 'lung_gtex', '2023_02', 397, PRIOR),
    'lgrc':             ('tissues/networks/lung_lgrc_panda_lioness/', 'lung_lgrc', '', 49, None),
    'tcga_2023_08':     ('cancer/lung_cancer/lung_adenocarcinoma_tcga_panda_lioness_2023_08/', 'lung_adenocarcinoma_tcga', '2023_08', 238, PRIOR),
    'tcga_2023_02':     ('cancer/lung_cancer/lung_adenocarcinoma_tcga_panda_lioness_2023_02/', 'lung_adenocarcinoma_tcga', '2023_02', 273, PRIOR),
    'gse68465_2023_08': ('cancer/lung_cancer/lung_adenocarcinoma_gse68465_panda_lioness_2023_08/', 'lung_adenocarcinoma_gse68465', '2023_08', 218, None),
    'gse68465_2023_01': ('cancer/lung_cancer/lung_adenocarcinoma_gse68465_panda_lioness_2023_01/', 'lung_adenocarcinoma_gse68465', '2023_01', 223, None),
    'gis031':           ('cancer/lung_cancer/lung_adenocarcinoma_gis031_panda_lioness/', 'lung_adenocarcinoma_gis031', '', 75, None),
}


def key_of(name, tool, *rest):
    """Where GRAND keeps a file of a set."""
    folder, about, run = SETS[name][:3]
    return folder + '_'.join(part for part in (about, tool, run) + rest if part)


def prior_of(name, sex):
    """Where GRAND keeps the regulation prior of the networks of one sex of a set."""
    return SETS[name][4][sex] if SETS[name][4] else key_of(name, 'panda', sex, 'motif.tsv')


def fetched(folder, key):
    """The file of the folder that holds this file of GRAND; downloaded first when it is not there."""
    path = os.path.join(folder, os.path.basename(key))
    if not os.path.exists(path):
        print('Downloading %s' % (GRAND + key))
        urllib.request.urlretrieve(GRAND + key, path + '.part')
        os.replace(path + '.part', path)
    return path


def inputs(name, sex, folder):
    """What the run of one sex of a set was given: its expression, its regulation prior, the PPI.
    The names are read as they are written: a probe without a gene is called None, or nothing."""
    expression = pd.read_csv(fetched(folder, key_of(name, '', 'expression.csv')), index_col=0, keep_default_na=False, na_values=[''])
    expression.index = expression.index.fillna('')
    men = SETS[name][3]
    expression = expression.iloc[:, :men] if sex == 'male' else expression.iloc[:, men:]
    prior = pd.read_csv(fetched(folder, prior_of(name, sex)), sep='\t', header=None, keep_default_na=False)
    ppi = pd.read_csv(fetched(folder, PPI), sep='\t', header=None, keep_default_na=False)
    return expression, prior, ppi


def networks(expression, prior, ppi, samples=(), work='.', precision='single'):
    """The PANDA network of all the samples of the table, and {sample: its LIONESS network}: TFs by genes."""
    from netZooPy.lioness.lioness import Lioness
    from netZooPy.panda.panda import Panda
    # Lioness computes the samples of a range of columns: the samples asked for go first
    samples = list(samples)
    expression = expression[samples + [sample for sample in expression.columns if sample not in set(samples)]]
    panda = Panda(expression, prior, ppi, precision=precision, modeProcess='intersection', alpha=0.1, remove_missing=False,
                  keep_expression_matrix=True, save_memory=False, save_tmp=False)
    single = {}
    if samples:
        # output: what the class keeps in memory; each network goes to a file (save_single)
        Lioness(panda, precision=precision, alpha=0.1, start=1, end=len(samples), save_dir=work, save_fmt='npy',
                save_single=True, output='gene_targeting')
        for sample in samples:
            path = os.path.join(work, 'lioness.%s.npy' % sample)
            single[sample] = pd.DataFrame(np.load(path), index=panda.panda_network.index, columns=panda.panda_network.columns)
            os.remove(path)
        os.remove(os.path.join(work, 'lioness.npy'))
    return panda.panda_network, single


def compare(what, made, served):
    """Say how far a network is from the served one, and return the largest difference."""
    if list(made.index) != list(served.index) or list(made.columns) != list(served.columns):
        print('%s: %d TFs and %d genes, %d and %d in the served network; compared where both have a value'
              % ((what,) + made.shape + served.shape))
        served = served.reindex(index=made.index, columns=made.columns)
    ours, theirs = made.to_numpy(dtype='float64').ravel(), served.to_numpy(dtype='float64').ravel()
    both = np.isfinite(ours) & np.isfinite(theirs)
    ours, theirs = ours[both], theirs[both]
    largest = float(np.abs(ours - theirs).max())
    print('%s: largest difference with the served network %.3g (its edges run from %.3g to %.3g), correlation %.9f'
          % (what, largest, theirs.min(), theirs.max(), np.corrcoef(ours, theirs)[0, 1]))
    return largest


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[1])
    parser.add_argument('set', choices=sorted(SETS))
    parser.add_argument('sex', choices=['male', 'female'])
    parser.add_argument('--samples', nargs='+', default=[], help='samples to compute the network of, under the names of the page')
    parser.add_argument('--folder', default='lung_files', help='folder of the downloaded files and of the results')
    parser.add_argument('--precision', choices=['double', 'single'], default='single', help='single, as the networks GRAND serves, unless told otherwise')
    parser.add_argument('--no-check', action='store_true', help='do not compare with the networks GRAND serves')
    args = parser.parse_args()

    out = os.path.join(args.folder, 'computed')
    os.makedirs(out, exist_ok=True)
    expression, prior, ppi = inputs(args.set, args.sex, args.folder)
    unknown = [sample for sample in args.samples if sample not in expression.columns]
    if unknown:
        parser.error('not a sample of the %ss of %s: %s' % (args.sex, args.set, ', '.join(unknown)))
    print('%s, %s: %d genes, %d samples' % (args.set, args.sex, expression.shape[0], expression.shape[1]))
    everyone, single = networks(expression, prior, ppi, args.samples, out, args.precision)

    key = key_of(args.set, 'panda', args.sex, 'network.csv')
    everyone.to_csv(os.path.join(out, os.path.basename(key)), index_label='tf')
    if not args.no_check:
        compare('All %d samples' % expression.shape[1], everyone, pd.read_csv(fetched(args.folder, key), index_col=0))
    for sample, network in single.items():
        key = key_of(args.set, 'panda_lioness', '%s_network.h5' % sample)
        network.astype('float32').to_hdf(os.path.join(out, os.path.basename(key)), key='lioness', mode='w', format='fixed')
        if not args.no_check:
            compare(sample, network, pd.read_hdf(fetched(args.folder, key)))


if __name__ == '__main__':
    main()
