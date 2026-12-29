"""Priors of the per-sample run, prepared exactly as generatecluereg.m (2020) read them.

Reads   /data/work/level5_rid_GSE92742.npy, level5_rid_GSE70138.npy   gene ids of the two data sets (level5.py)
        /data/geo/GSE92742_Broad_LINCS_gene_info.txt
        /data/in2020/Hugo_motifCellLine.txt                            motif prior: TF, gene, weight
        /data/in2020/drugs_ppi.txt                                     protein-protein prior (s3://granddb/drugs/drugs_ppi.txt)
Writes  /data/work/p2020_genes.npy, p2020_tfs.npy, p2020_RegNet.npy (652 x 12328, not normalised), p2020_TFCoop.npy,
        p2020_rid1.npy, p2020_rid2.npy
"""
import numpy as np, pandas as pd
W = '/data/work/'; I = '/data/in2020/'

rid1 = np.load(W + 'level5_rid_GSE92742.npy').tolist(); rid2 = np.load(W + 'level5_rid_GSE70138.npy').tolist()
assert set(rid1) == set(rid2)
print('gene order identical in the two datasets:', rid1 == rid2)
gi = pd.read_csv('/data/geo/GSE92742_Broad_LINCS_gene_info.txt', sep='\t', dtype=str, keep_default_na=False)
sym = dict(zip(gi['pr_gene_id'], gi['pr_gene_symbol']))
genes = np.array([sym[r] for r in rid2])                                  # GeneNames, in the order of the second dataset
print('genes: %d, distinct symbols: %d' % (len(genes), len(set(genes))))
m = pd.read_csv(I + 'Hugo_motifCellLine.txt', sep=r'\s+', header=None, names=['tf', 'gene', 'w'], dtype={'tf': str, 'gene': str, 'w': float}, keep_default_na=False)
tfs = np.array(sorted(set(m['tf'])))                                      # unique(TF): sorted
print('motif file: %d lines, %d TFs, %d genes, weights %s' % (len(m), len(tfs), m['gene'].nunique(), sorted(m['w'].unique())[:6]))
gpos = {}
for k, g in enumerate(genes):
    gpos.setdefault(g, k)                                                 # ismember returns the first position
ti = pd.Series({t: k for k, t in enumerate(tfs)})
j = m['gene'].map(gpos)
keep = j.notna().values
print('%d TFs and %d edges!' % (len(tfs), keep.sum()))
R = np.zeros((len(tfs), len(genes)))
R[m['tf'].map(ti).values[keep], j.values[keep].astype(int)] = m['w'].values[keep]
print('prior: %d non-zero entries; genes without any motif line: %d; all-zero columns: %d; all-zero rows: %d'
      % ((R != 0).sum(), len(genes) - len(set(j.values[keep].astype(int))), int((R == 0).all(0).sum()), int((R == 0).all(1).sum())))
p = pd.read_csv(I + 'drugs_ppi.txt', sep=r'\s+', header=None, names=['a', 'b', 'w'], dtype={'a': str, 'b': str, 'w': float}, keep_default_na=False)
print('%d PPIs!   proteins not among the TFs: %d' % (len(p), int((~p['a'].isin(tfs) | ~p['b'].isin(tfs)).sum())))
T = np.eye(len(tfs))
a = p['a'].map(ti).values; b = p['b'].map(ti).values
T[a, b] = p['w'].values; T[b, a] = p['w'].values
np.save(W + 'p2020_genes.npy', genes); np.save(W + 'p2020_tfs.npy', tfs); np.save(W + 'p2020_RegNet.npy', R); np.save(W + 'p2020_TFCoop.npy', T)
np.save(W + 'p2020_rid1.npy', np.array(rid1)); np.save(W + 'p2020_rid2.npy', np.array(rid2))
