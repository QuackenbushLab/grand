"""The per-sample run (generatecluereg.m, 2020) on the signatures of level5.py: for every one of the 173,013 samples, TF
targeting, gene targeting and norm(LocNet - AgNet). Restartable; --shard k --nshards n splits the samples.
Results: <out>/part_<shard>_<n>.npz"""
import argparse, glob, os, time, numpy as np
ap = argparse.ArgumentParser()
ap.add_argument('--exp', default='/data/work/exp2020.npy'); ap.add_argument('--cache', default='/data/work/agg2020')
ap.add_argument('--out', default='/data/out/lioness'); ap.add_argument('--shard', type=int, default=0); ap.add_argument('--nshards', type=int, default=1)
ap.add_argument('--limit', type=int, default=0); ap.add_argument('--prepare', action='store_true', help='only compute the gene-gene statistics and the aggregate network')
a = ap.parse_args()
import cupy as cp
from lioness2020 import Lioness
W = '/data/work/'
if not os.path.exists(a.exp):                                                  # the signatures of both datasets, genes in the second one's order
    x = np.load(W + 'level5_GSE92742.npy', mmap_mode='r'); y = np.load(W + 'level5_GSE70138.npy', mmap_mode='r')
    rid1 = np.load(W + 'p2020_rid1.npy'); rid2 = np.load(W + 'p2020_rid2.npy')
    assert (np.load(W + 'level5_rid_GSE92742.npy') == rid1).all() and (np.load(W + 'level5_rid_GSE70138.npy') == rid2).all()
    pos = {r: k for k, r in enumerate(rid1)}; perm = np.array([pos[r] for r in rid2]); na = x.shape[0]
    out = np.lib.format.open_memmap(a.exp + '.part.npy', mode='w+', dtype=np.float32, shape=(na + y.shape[0], x.shape[1]))
    for lo in range(0, na, 4096):
        hi = min(lo + 4096, na); out[lo:hi] = np.asarray(x[lo:hi])[:, perm]
    for lo in range(0, y.shape[0], 4096):
        hi = min(lo + 4096, y.shape[0]); out[na + lo:na + hi] = y[lo:hi]
    out.flush(); del out; os.replace(a.exp + '.part.npy', a.exp)
exp = np.load(a.exp, mmap_mode='r')
assert np.isfinite(np.asarray(exp[::997])).all()
t0 = time.time()
L = Lioness(exp, np.load(W + 'p2020_RegNet.npy'), np.load(W + 'p2020_TFCoop.npy'), 'mixed', cache=a.cache)
print('%d samples x %d genes; aggregate network: %d steps (%.0f s to get ready)' % (exp.shape[0], exp.shape[1], L.ag_steps, time.time() - t0), flush=True)
if a.prepare:
    raise SystemExit
os.makedirs(a.out, exist_ok=True)
done = set()
for f in glob.glob(os.path.join(a.out, 'part_*.npz')):
    done.update(np.load(f)['i'].tolist())
todo = [i for i in range(exp.shape[0]) if i % a.nshards == a.shard and i not in done]
if a.limit:
    todo = todo[:a.limit]
print('shard %d of %d: %d samples to do (%d already done here)' % (a.shard, a.nshards, len(todo), len(done)), flush=True)


def flush(buf, seq):
    if buf:
        tmp = os.path.join(a.out, 'tmp_%d_%05d.npz' % (a.shard, seq))
        np.savez(tmp, i=np.array([b[0] for b in buf]), tf=np.array([b[1] for b in buf]), gene=np.array([b[2] for b in buf]),
                 dist=np.array([b[3] for b in buf]), steps=np.array([b[4] for b in buf]))
        os.replace(tmp, os.path.join(a.out, 'part_%d_%05d.npz' % (a.shard, seq)))


seq = len(glob.glob(os.path.join(a.out, 'part_%d_*.npz' % a.shard))); buf = []; t0 = time.time(); odd = 0
for k, i in enumerate(todo):
    tf, gene, dist, steps = L.sample(i)
    if steps != L.ag_steps or not (np.isfinite(tf).all() and np.isfinite(gene).all()):
        odd += 1; print('NOTE sample %d: %d steps (aggregate %d), finite: %s' % (i, steps, L.ag_steps, bool(np.isfinite(tf).all() and np.isfinite(gene).all())), flush=True)
    buf.append((i, tf, gene, dist, steps))
    if len(buf) == 500:
        flush(buf, seq); seq += 1; buf = []
    if (k + 1) % 1000 == 0:
        el = time.time() - t0
        print('%7d / %d   %.2f s each   about %.1f h left' % (k + 1, len(todo), el / (k + 1), el / (k + 1) * (len(todo) - k - 1) / 3600), flush=True)
flush(buf, seq)
print('shard %d finished: %d samples in %.1f h; %d notes' % (a.shard, len(todo), (time.time() - t0) / 3600, odd), flush=True)
