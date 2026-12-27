"""Per-compound targeting scores -> CLUEreg's database, in the formats the site reads (src/cluereg/data/).

    python finish_cluereg.py <out dir>

constructOutDegreeMatrix.m (2019): z-score every gene / TF across compounds (sample standard deviation), up = z > 2, down = z < -2;
the site's matrices stack [up ; -down] (csc, float64).  Compounds: every compound-treatment name of GEO's table (19,812), listed
in the order of their names as file names (a "/" is dropped: three names hold one, and it cannot be in a file name or a URL).
drugNamesAug.csv has GEO's pert_info for each compound, compound rows only, with three columns appended (the site reads columns
by position).  tfMat.npy and regMat.npy are the scores before the z-score, TFs or genes x compounds in the order of drugNames.csv.
"""
import csv, glob, os, pickle, sys, numpy as np, pandas as pd, scipy.sparse as sp

SRC = '/data/out/cluereg'; OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)
comp = pickle.load(open('/data/work/compounds.pkl', 'rb')); names = list(comp['names']); N = len(names)
gene_names = pickle.load(open('/data/work/genes.pkl', 'rb'))['ensembl']; tf_names = pickle.load(open('/data/work/tfs.pkl', 'rb'))
assert len(tf_names) == 644 and len(gene_names) == 12282
tf = np.full((644, N), np.nan); gene = np.full((12282, N), np.nan); n = np.zeros(N, int); steps = np.zeros(N, int)
for f in sorted(glob.glob(os.path.join(SRC, 'part_*.npz'))):
    z = np.load(f); k = z['k']
    tf[:, k] = z['tf'].T; gene[:, k] = z['gene'].T; n[k] = z['n']; steps[k] = z['steps']
have = ~np.isnan(tf[0])
print('compounds computed: %d of %d; all values finite: %s; PANDA steps %d to %d' % (have.sum(), N, bool(np.isfinite(tf[:, have]).all() and np.isfinite(gene[:, have]).all()), steps[have].min(), steps[have].max()))
assert have.all(), 'build not finished'
assert (n == np.array([len(r) for r in comp['true_rows']])).all()

# --- compound list ------------------------------------------------------------------------------------------------------------
safe = [x.replace('/', '') for x in names]                                    # three names hold a "/": not usable in a file name or a URL
assert len(set(safe)) == N
order = sorted(range(N), key=lambda k: safe[k] + '.txt')

# --- z-scores and the two matrices ------------------------------------------------------------------------------------------------
def zscore(X):
    mu = X.mean(axis=1, keepdims=True); sd = X.std(axis=1, ddof=1, keepdims=True); sd[sd == 0] = 1.0
    return (X - mu) / sd

def pack(Z):
    up = sp.csc_matrix((Z > 2).astype(np.float64)); down = sp.csc_matrix(-(Z < -2).astype(np.float64))
    M = sp.vstack([up, down]).tocsc(); M.sort_indices()
    return M

for label, X, npz, raw in (('TF', tf, 'sparse_cmapregtf.npz', 'tfMat.npy'), ('gene', gene, 'sparse_cmapreg.npz', 'regMat.npy')):
    X = X[:, order]; Z = zscore(X); M = pack(Z)
    sp.save_npz(os.path.join(OUT, npz), M)
    np.save(os.path.join(OUT, raw), X)
    up = np.asarray((M[:X.shape[0]] != 0).sum(0)).ravel(); down = np.asarray((M[X.shape[0]:] != 0).sum(0)).ravel()
    print('%s: %s %s, %d entries. Per compound, up: median %d, down: median %d; compounds with an empty signature: %d'
          % (label, npz, M.shape, M.nnz, np.median(up), np.median(down), int(((up + down) == 0).sum())))
    print('   constant rows (no variation across compounds): %d' % int((X.std(axis=1) == 0).sum()))

# --- names and the drug table -------------------------------------------------------------------------------------------------------
pd.Series(gene_names).to_csv(os.path.join(OUT, 'geneNames.csv'), header=False, index=False)
pd.Series(tf_names).to_csv(os.path.join(OUT, 'tfNames.csv'), header=False, index=False)
new_names = [safe[k] for k in order]
with open(os.path.join(OUT, 'drugNames.csv'), 'w', newline='') as f:                # one name per line, every name quoted, as the site's file has it
    w = csv.writer(f, quoting=csv.QUOTE_ALL, lineterminator='\n')
    for x in new_names:
        w.writerow([x])
pi = pd.read_csv('/data/geo/GSE92742_Broad_LINCS_pert_info.txt', sep='\t', dtype=str)
cols = ['pert_id', 'pert_iname', 'pert_type', 'is_touchstone', 'inchi_key_prefix', 'inchi_key', 'canonical_smiles', 'pubchem_cid']
assert list(pi.columns) == cols, list(pi.columns)
cpd = pi[pi['pert_type'] == 'trt_cp'].drop_duplicates('pert_iname', keep='first').set_index('pert_iname', drop=False)
aug = pd.DataFrame({'0': new_names})
lincs_name = [names[k] for k in order]
for c in cols:
    aug[c] = [cpd.at[x, c] if x in cpd.index else np.nan for x in lincs_name]
aug['is_touchstone'] = aug['is_touchstone'].astype(float)
inst = pd.read_csv('/data/geo/GSE92742_Broad_LINCS_inst_info.txt', sep='\t', dtype=str, usecols=['inst_id', 'cell_id', 'pert_id'])
assert (inst['inst_id'].values == comp['inst_id']).all()
cell = inst['cell_id'].values; pid = inst['pert_id'].values
aug['n_profiles'] = [len(comp['true_rows'][k]) for k in order]
aug['n_cell_lines'] = [len(set(cell[comp['true_rows'][k]])) for k in order]
aug['n_pert_ids'] = [len(set(pid[comp['true_rows'][k]])) for k in order]
aug.to_csv(os.path.join(OUT, 'drugNamesAug.csv'))
print('drug table: %d rows; without a compound row in pert_info: %d %s' % (len(aug), int(aug['pert_id'].isna().sum()), aug.loc[aug['pert_id'].isna(), '0'].tolist()[:12]))
print('   names used by more than one pert_id in the profiles: %d' % int((aug['n_pert_ids'] > 1).sum()))
print('written to', OUT, sorted(os.listdir(OUT)))
