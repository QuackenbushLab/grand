"""Inputs of the compound build, prepared the way the MATLAB code of 2019 prepared them.

Reads
  /data/in/geneIDS_Ensembl_bioDBnet.txt       Entrez to Ensembl table of the 12,328 LINCS genes       (batchPanda.m;
                                              s3://granddb/drugs/lincs/geneIDS_Ensembl_bioDBnet.txt)
  /data/in/tissues_motif.txt                  motif prior: TF, gene, weight (s3://granddb/tissues/motif/tissues_motif.txt)
  /data/in/ppi2015_freeze.txt                 protein-protein prior: TF, TF, weight (s3://granddb/drugs/lincs/ppi2015_freeze.txt)
  /data/geo/GSE92742_Broad_LINCS_inst_info.txt
Writes to /data/work
  genes.pkl        which rows of the expression matrix are kept, and their Ensembl names (batchPanda.m)
  tfs.pkl          the TFs of the motif prior, sorted
  RegNet0.npy      normalised motif prior, TFs x genes                                   (readNetworks.m)
  TFCoop0.npy      normalised protein-protein prior, TFs x TFs                           (readNetworks.m)
  compounds.pkl    the compounds (every name of a compound treatment, in the order of the table), the table rows of each
                   compound's profiles, and the profile id of every table row
"""
import os, pickle, time
import numpy as np, pandas as pd
import panda2019 as P

IN, GEO, OUT = '/data/in', '/data/geo', '/data/work'
os.makedirs(OUT, exist_ok=True)

# ---- genes: batchPanda.m ----
conv = pd.read_csv(IN + '/geneIDS_Ensembl_bioDBnet.txt', sep='\t', dtype=str, keep_default_na=False)
ens = conv['Ensembl Gene ID'].tolist()
names = ['' if e == '-' else e[:15] for e in ens]
first = {}
for i, e in enumerate(names):
    first.setdefault(e, i)
keep = np.array([i for i, e in enumerate(names) if e != '' and first[e] == i])
gene_names = [names[i] for i in keep]
print('genes: %d in the table, %d not converted, %d kept' % (len(names), sum(e == '' for e in names), len(keep)))
pickle.dump({'keep': keep, 'ensembl': gene_names, 'entrez_in_table_order': conv['Gene ID'].tolist()}, open(OUT + '/genes.pkl', 'wb'))

# ---- motif prior: readNetworks.m ----
t = time.time()
m = pd.read_csv(IN + '/tissues_motif.txt', sep='\t', header=None, names=['tf', 'gene', 'w'], dtype={'tf': str, 'gene': str, 'w': float})
tfs = sorted(m['tf'].unique())
print('motif: %d lines, %d TFs, %d genes   (%.0fs)' % (len(m), len(tfs), m['gene'].nunique(), time.time() - t))
pickle.dump(tfs, open(OUT + '/tfs.pkl', 'wb'))
ti = {x: i for i, x in enumerate(tfs)}; gi = {x: i for i, x in enumerate(gene_names)}
j = m['gene'].map(gi)
ok = j.notna().values
i_idx = m['tf'].map(ti).values[ok]; j_idx = j.values[ok].astype(int); w = m['w'].values[ok]
print('   lines whose gene is among the %d kept genes: %d (%d repeated pairs); weights used: %s'
      % (len(gene_names), ok.sum(), len(w) - len(set(zip(i_idx.tolist(), j_idx.tolist()))), sorted(pd.unique(w).tolist())[:6]))
RegNet = np.zeros((len(tfs), len(gene_names)))
RegNet[i_idx, j_idx] = w
print('   prior edges: %d   genes with no edge at all: %d   genes absent from the motif file: %d'
      % (int((RegNet != 0).sum()), int((RegNet.sum(0) == 0).sum()), len(set(gene_names) - set(m['gene'].unique()))))
del m

# ---- protein-protein prior ----
p = pd.read_csv(IN + '/ppi2015_freeze.txt', sep='\t', header=None, names=['a', 'b', 'w'], dtype={'a': str, 'b': str, 'w': float})
missing = sorted((set(p['a']) | set(p['b'])) - set(tfs))
print('PPI: %d lines; proteins not among the motif TFs: %d %s' % (len(p), len(missing), missing[:5]))
assert not missing, 'the MATLAB code would have stopped here, so this is not the prior it used'
TFCoop = np.eye(len(tfs))
ia = p['a'].map(ti).values; ib = p['b'].map(ti).values
TFCoop[ia, ib] = p['w'].values
TFCoop[ib, ia] = p['w'].values
np.save(OUT + '/RegNet0.npy', P.normalize_network(RegNet, np))
np.save(OUT + '/TFCoop0.npy', P.normalize_network(TFCoop, np))

# ---- compounds ----
info = pd.read_csv(GEO + '/GSE92742_Broad_LINCS_inst_info.txt', sep='\t', dtype=str, keep_default_na=False)
print('\nmetadata table: %d rows; columns %s' % (len(info), list(info.columns)))
cp_rows = info['pert_type'].str.contains('trt_cp', regex=False)
drugs = pd.unique(info.loc[cp_rows, 'pert_iname']).tolist()                         # unique(...,'stable')
rows_of = info.groupby('pert_iname', sort=False).indices
is_cp = cp_rows.values
exact = {}
for name in drugs:
    own = rows_of[name]                                                             # the exact name ...
    exact[name] = own[is_cp[own]]                                                   # ... and compound treatments only
n_true = np.array([len(exact[n]) for n in drugs])
print('compounds: %d; profiles per compound: median %d (min %d, max %d)' % (len(drugs), np.median(n_true), n_true.min(), n_true.max()))
print('compounds with 1 profile: %d   2: %d   3-5: %d   6-20: %d   more: %d'
      % ((n_true == 1).sum(), (n_true == 2).sum(), ((n_true >= 3) & (n_true <= 5)).sum(), ((n_true >= 6) & (n_true <= 20)).sum(), (n_true > 20).sum()))
pickle.dump({'names': drugs, 'true_rows': [exact[n] for n in drugs], 'inst_id': info['inst_id'].values}, open(OUT + '/compounds.pkl', 'wb'))
print('saved')
