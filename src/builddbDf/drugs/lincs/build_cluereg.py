"""CLUEreg's per-compound PANDA targeting scores from GEO's Level 3 matrix (GSE92742).

For each compound: the profiles of its own treatments (exact name, compound treatments, columns found by profile id), the
gene-gene correlation over them, PANDA with the priors of stage1_prepare.py, then the sum of every TF's and of every gene's edges.
It is the 2019 computation: panda2019.py is the line-by-line port, panda_fast.py the same thing fused for speed.
Results go to <out>/part_<shard>_<n>.npz and the run can be restarted: finished compounds are skipped.
"""
import argparse, glob, os, pickle, sys, time
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument('--shard', type=int, default=0); ap.add_argument('--nshards', type=int, default=1)
ap.add_argument('--gpu', type=int, default=0); ap.add_argument('--out', required=True)
ap.add_argument('--limit', type=int, default=0, help='only the first N compounds of the shard (testing)')
ap.add_argument('--only', default='', help='file with compound numbers to run (one per line)')
ap.add_argument('--double', action='store_true')
a = ap.parse_args()
import cupy as cp
cp.cuda.Device(a.gpu).use()
import panda_fast as F, lincs

W = '/data/work'
mm, cid, rid = lincs.open_gctx('/data/geo/GSE92742_Broad_LINCS_Level3_INF_mlr12k_n1319138x12328.gctx')
genes = pickle.load(open(W + '/genes.pkl', 'rb')); comp = pickle.load(open(W + '/compounds.pkl', 'rb'))
keep = genes['keep']; assert list(rid) == genes['entrez_in_table_order']
pos_of = {c: i for i, c in enumerate(cid)}
assert len(pos_of) == len(cid)
col_of_row = np.array([pos_of[c] for c in comp['inst_id']])            # table row -> matrix column holding that profile
assert (cid[col_of_row] == comp['inst_id']).all()                      # every table row points at the column carrying its own id
R0 = cp.asarray(np.load(W + '/RegNet0.npy')); T0 = cp.asarray(np.load(W + '/TFCoop0.npy'))
dtype = cp.float64 if a.double else cp.float32
os.makedirs(a.out, exist_ok=True)

todo = [k for k in range(len(comp['names'])) if k % a.nshards == a.shard]
if a.only:
    want = set(int(x) for x in open(a.only).read().split()); todo = [k for k in todo if k in want]
done = set()
for f in glob.glob(os.path.join(a.out, 'part_*.npz')):
    done.update(np.load(f)['k'].tolist())
todo = [k for k in todo if k not in done]
if a.limit:
    todo = todo[:a.limit]
print('shard %d of %d on GPU %d: %d compounds to do (%d already done)' % (a.shard, a.nshards, a.gpu, len(todo), len(done)), flush=True)


def flush(buf, seq):
    if not buf:
        return
    tmp = os.path.join(a.out, 'tmp_%d_%05d.npz' % (a.shard, seq))
    np.savez(tmp, k=np.array([b[0] for b in buf]), n=np.array([b[1] for b in buf]), steps=np.array([b[2] for b in buf]),
             tf=np.array([b[3] for b in buf]), gene=np.array([b[4] for b in buf]))
    os.replace(tmp, os.path.join(a.out, 'part_%d_%05d.npz' % (a.shard, seq)))


seq = len(glob.glob(os.path.join(a.out, 'part_%d_*.npz' % a.shard))); buf = []; t0 = time.time()
for i, k in enumerate(todo):
    rows = comp['true_rows'][k]
    cols = col_of_row[rows]
    assert (cid[cols] == comp['inst_id'][rows]).all()
    tf, gene, steps = F.targeting(lincs.take(mm, cols)[:, keep], R0, T0, 0.1, dtype)
    tf, gene = cp.asnumpy(tf), cp.asnumpy(gene)
    if not (np.isfinite(tf).all() and np.isfinite(gene).all()):
        print('NOT FINITE: compound %d %r (%d profiles)' % (k, comp['names'][k], len(cols)), flush=True)
    buf.append((k, len(cols), steps, tf, gene))
    if len(buf) == 100:
        flush(buf, seq); seq += 1; buf = []
    if (i + 1) % 200 == 0:
        el = time.time() - t0
        print('%6d / %d   %.2f s each   about %.1f h left' % (i + 1, len(todo), el / (i + 1), el / (i + 1) * (len(todo) - i - 1) / 3600), flush=True)
flush(buf, seq)
print('shard %d finished: %d compounds in %.1f min' % (a.shard, len(todo), (time.time() - t0) / 60), flush=True)
