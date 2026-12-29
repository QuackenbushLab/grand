"""Level 4 -> Level 5 for the Drug Repurposing Hub signatures, combined as the custom cmapM of the 2020 run combined them
(commit 54f3590: replicates clipped to +-10, weights from Spearman correlations over all 12,328 genes, weighted Stouffer).

Each signature is made from its own replicate profiles, found in GEO's Level 4 matrix by profile id.

Reads   /data/geo/<Level 4 matrix of the data set>.gctx
        /data/in2020/<inst_info of the data set>_DRH_aug.txt   the profiles kept for the Drug Repurposing Hub compounds (column
                                                               cid) and the signature each belongs to (column exp_id);
                                                               both tables are in s3://granddb/drugs/lincs/
Writes  /data/work/level5_<data set>.npy        signatures x genes, float32, signatures in order of first appearance in the table
        /data/work/level5_ids_<data set>.npy    signature ids
        /data/work/level5_rid_<data set>.npy    gene ids, in the order of the matrix

usage: level5.py GSE92742|GSE70138 [n_workers]
"""
import sys, time, math
import numpy as np, pandas as pd
from multiprocessing import Pool
from scipy.stats import rankdata
import lincs

D = dict(
    GSE92742=dict(l4='/data/geo/GSE92742_Broad_LINCS_Level4_ZSPCINF_mlr12k_n1319138x12328.gctx',
                  aug='/data/in2020/GSE92742_Broad_LINCS_inst_info_DRH_aug.txt'),
    GSE70138=dict(l4='/data/geo/GSE70138_Broad_LINCS_Level4_ZSPCINF_mlr12k_n345976x12328_2017-03-06.gctx',
                  aug='/data/in2020/GSE70138_Broad_LINCS_inst_info_2017-03-06_DRH_aug.txt'))


def combine(X):
    """modzs(..., 'metric', 'wt_stouffer') of the custom cmapM for replicates X (n x genes, already clipped)."""
    n, g = X.shape
    if n == 1:
        return X[0].astype(np.float32), np.ones(1)
    R = rankdata(X, axis=1).astype(np.float64)                # tiedrank: ties get the average rank. Double precision, whatever
                                                              # SciPy returns (1.18 gives single-precision ranks for single-precision input)
    sd = R.std(axis=1, ddof=1, keepdims=True); sd[sd == 0] = 1.0
    Z = (R - R.mean(axis=1, keepdims=True)) / sd
    cc = Z @ Z.T / (g - 1)
    np.fill_diagonal(cc, 0.0)                                 # cc - diag(diag(cc))
    cc = np.clip(cc, 0.0, None)                               # clip_low_cc
    wt = np.clip(0.5 * cc.sum(axis=1), 0.01, None)            # clip_low_wt
    w = wt / math.sqrt((wt ** 2).sum())
    return (X.astype(np.float64).T @ w.astype(np.float32).astype(np.float64)).astype(np.float32), w


G = {}


def init(name, off4, shape4, out_path):
    G['l4'] = lincs.memmap(D[name]['l4'], off4, shape4)
    G['out'] = np.load(out_path, mmap_mode='r+')


def work(job):
    lo, groups = job                                           # groups: for each signature, the matrix columns of its replicates
    for i, ct in enumerate(groups):
        b, w = combine(np.clip(np.asarray(G['l4'][np.sort(ct)]), -10, 10))     # order of replicates does not matter
        G['out'][lo + i] = b
    G['out'].flush()
    return len(groups)


if __name__ == '__main__':
    name = sys.argv[1]; nw = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    d = D[name]; t0 = time.time()
    aug = pd.read_csv(d['aug'], sep='\t', dtype=str, keep_default_na=False)
    mm4, cid4, rid4 = lincs.open_gctx(d['l4'])
    col_of = {x: i for i, x in enumerate(cid4)}
    assert len(col_of) == len(cid4)
    true = np.array([col_of[c] for c in aug['cid'].values])                   # matrix column that holds each kept profile
    exp = aug['exp_id'].values
    order, members = [], {}
    for j, e in enumerate(exp):                                               # grp2idx: groups in order of first appearance, '' is missing
        if e == '':
            continue
        if e not in members:
            members[e] = []; order.append(e)
        members[e].append(j)
    print('%s: %d profiles kept; signatures: %d; profiles without a signature: %d' % (name, len(true), len(order), int((exp == '').sum())), flush=True)
    out_path = '/data/work/level5_%s.npy' % name
    out = np.lib.format.open_memmap(out_path, mode='w+', dtype=np.float32, shape=(len(order), len(rid4))); del out
    np.save('/data/work/level5_ids_%s.npy' % name, np.array(order)); np.save('/data/work/level5_rid_%s.npy' % name, rid4)
    groups = [true[members[e]] for e in order]
    step = 200
    jobs = [(lo, groups[lo:lo + step]) for lo in range(0, len(groups), step)]
    off4, shape4 = lincs.layout(d['l4'])
    done = 0
    with Pool(nw, initializer=init, initargs=(name, off4, shape4, out_path)) as pool:
        for i, r in enumerate(pool.imap_unordered(work, jobs)):
            done += r
            if (i + 1) % 50 == 0:
                print('   %d / %d signatures, %.0f s' % (done, len(groups), time.time() - t0), flush=True)
    n = np.array([len(g) for g in groups])
    print('\n%s, %d signatures (%d profiles), %.0f s' % (name, len(groups), int(n.sum()), time.time() - t0))
    print('replicates per signature: 1: %d   2: %d   3: %d   4 or more: %d (largest %d)' % ((n == 1).sum(), (n == 2).sum(), (n == 3).sum(), (n >= 4).sum(), n.max()))
