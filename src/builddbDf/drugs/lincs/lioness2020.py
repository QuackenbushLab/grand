"""The 2020 per-sample run (generatecluereg.m with netZooM 7edab1b), ported to cupy.

Three ways of doing the arithmetic, same formulas:
  'f32'   everything in single precision, as the 2020 MATLAB run on a V100
  'f64'   everything in double precision (reference)
  'mixed' gene-gene statistics in double, PANDA in single, differences accumulated in double
"""
import math, os, numpy as np, cupy as cp
import panda_fast as F

SQ2 = math.sqrt(2.0)


def normalize_network_2020(X):
    """NormalizeNetwork.m at netZooM 7edab1b (numpy, double): constant rows/columns get the global z-score instead of 0."""
    X = np.asarray(X, dtype=np.float64)

    def z(axis):
        mu = X.mean(axis=axis, keepdims=True); sd = X.std(axis=axis, keepdims=True)
        sd = np.where(sd == 0, 1.0, sd)
        return (X - mu) / sd
    z1, z2 = z(0), z(1)
    out = (z1 + z2) / SQ2
    f2 = (z2 == 0).all(axis=1); f1 = (z1 == 0).all(axis=0)
    Z0 = (X - X.mean()) / X.std(ddof=1)
    with np.errstate(divide='ignore', invalid='ignore'):
        if f1.any():
            out[:, f1] = ((X[:, f1] - X.mean(axis=1, keepdims=True)) / X.std(axis=1, keepdims=True) + Z0[:, f1]) / SQ2
        if f2.any():
            out[f2, :] = ((X[f2, :] - X.mean(axis=0, keepdims=True)) / X.std(axis=0, keepdims=True) + Z0[f2, :]) / SQ2
    if f1.any() and f2.any():                                                  # constant row meets constant column
        out[np.ix_(f2, f1)] = 2 * Z0[np.ix_(f2, f1)] / SQ2
    return out


def gram(exp, dtype, chunk=8192):
    """Column means and centred cross-product of exp (samples x genes, on disk), accumulated in `dtype` on the GPU."""
    n, g = exp.shape
    s = cp.zeros(g, dtype=cp.float64)
    for lo in range(0, n, chunk):
        s += cp.asarray(exp[lo:lo + chunk], dtype=cp.float64).sum(axis=0)
    mean = (s / n).astype(dtype)
    G = cp.zeros((g, g), dtype=dtype); ss = cp.zeros(g, dtype=dtype)
    for lo in range(0, n, chunk):
        x = cp.asarray(exp[lo:lo + chunk], dtype=dtype) - mean[None, :]
        G += x.T @ x
        ss += (x * x).sum(axis=0)
        del x
    return mean, G, ss


_loo32 = cp.ElementwiseKernel('float32 cov, float32 di, float32 dj, float32 si, float32 sj, float32 c1, float32 c2, float32 c3', 'float32 out',
                              'out = (c1 * (cov * c2 - c3 * (di * dj))) / (si * sj)', 'loo32')
_loo64 = cp.ElementwiseKernel('float64 cov, float64 di, float64 dj, float64 si, float64 sj, float64 c1, float64 c2, float64 c3', 'float64 out',
                              'out = (c1 * (cov * c2 - c3 * (di * dj))) / (si * sj)', 'loo64')
_znorm = cp.ElementwiseKernel('T c, T mj, T sj, T mi, T si, T q', 'T out', 'out = ((c - mj) / sj + (c - mi) / si) / q', 'znorm')


class Lioness:
    def __init__(self, exp, RegNet, TFCoop, mode, cache=None):
        """exp: samples x genes float32 (numpy memmap); RegNet, TFCoop: raw priors (numpy)."""
        assert mode in ('f32', 'f64', 'mixed')
        self.mode = mode; self.exp = exp; self.n, self.g = exp.shape
        self.pd = cp.float64 if mode == 'f64' else cp.float32                  # PANDA precision
        self.sd = cp.float32 if mode == 'f32' else cp.float64                  # precision of the gene-gene statistics
        self.R0 = cp.asarray(normalize_network_2020(RegNet)).astype(self.pd)
        self.T0 = cp.asarray(normalize_network_2020(TFCoop)).astype(self.pd)
        tag = None if cache is None else '%s_%s' % (cache, 'f32' if mode == 'f32' else 'f64')
        if tag and os.path.exists(tag + '_gram.npy'):
            self.mean = cp.asarray(np.load(tag + '_mean.npy')); G = cp.asarray(np.load(tag + '_gram.npy')); ss = cp.asarray(np.load(tag + '_ss.npy'))
        else:
            self.mean, G, ss = gram(exp, self.sd)
            if tag:
                np.save(tag + '_mean.npy', cp.asnumpy(self.mean)); np.save(tag + '_gram.npy', cp.asnumpy(G)); np.save(tag + '_ss.npy', cp.asnumpy(ss))
        n = self.n
        self.std = cp.sqrt(ss / self.sd(n - 1))                                # std(Exp): its own accumulation, as in MATLAB
        self.cov = G / self.sd(n - 1)                                          # cov(Exp)
        d = cp.sqrt(cp.diagonal(G)).copy()                                     # corr(Exp)
        C = G / d[:, None]; C /= d[None, :]
        cp.clip(C, -1, 1, out=C); C[cp.isnan(C)] = 0
        idx = cp.arange(self.g); C[idx, idx] = 1
        del G
        # NormalizeNetwork(GeneCoReg): population standard deviation
        mu = C.mean(axis=0, dtype=cp.float64); sdv = cp.sqrt(((C.astype(cp.float64) - mu[None, :]) ** 2).mean(axis=0)) if self.g < 3000 else self._colstd(C, mu, 0)
        Gn = cp.empty(C.shape, dtype=self.sd)
        _znorm(C, mu.astype(self.sd)[None, :], sdv.astype(self.sd)[None, :], mu.astype(self.sd)[:, None], sdv.astype(self.sd)[:, None], self.sd(SQ2), Gn)
        del C
        Gn = Gn.astype(self.pd, copy=False)
        # every sample is compared with this one network, magnified n times: keep one copy on disk so that
        # restarts and other machines use exactly the same numbers
        agf = None if cache is None else '%s_%s_Ag.npz' % (cache, mode)
        if agf and os.path.exists(agf):
            z = np.load(agf); self.Ag = cp.asarray(z['Ag']); self.ag_steps = int(z['steps'])
        else:
            self.Ag, self.ag_steps = F.panda(self.R0.copy(), Gn, self.T0.copy(), 0.1)
            if agf:
                np.savez(agf + '.tmp.npz', Ag=cp.asnumpy(self.Ag), steps=self.ag_steps); os.replace(agf + '.tmp.npz', agf)
        del Gn
        cp.get_default_memory_pool().free_all_blocks()

    @staticmethod
    def _colstd(C, mu, ddof):
        return cp.sqrt(F._sumsqdev64(C, mu[None, :], axis=0) / (C.shape[0] - ddof))

    def aggregate_targeting(self):
        A = self.Ag.astype(cp.float64)
        return cp.asnumpy(A.sum(axis=1)), cp.asnumpy(A.sum(axis=0))

    def sample(self, i, want_net=False, loop_ddof=1):
        """LIONESS for sample i: (TF targeting, gene targeting, norm(LocNet - AgNet), PANDA steps)."""
        n, sd = self.n, self.sd
        si = cp.asarray(self.exp[i], dtype=sd)
        newm = sd(1 / (n - 1)) * (self.mean * sd(n) - si)
        newstd = cp.sqrt((self.std ** 2 - sd(1 / n) * (si - newm) ** 2) * sd(n - 1) / sd(n - 2))
        dlt = si - self.mean
        C = cp.empty(self.cov.shape, dtype=sd)
        (_loo32 if sd is cp.float32 else _loo64)(self.cov, dlt[:, None], dlt[None, :], newstd[:, None], newstd[None, :], sd(1 / (n - 2)), sd(n - 1), sd(n / (n - 1)), C)
        idx = cp.arange(self.g); C[idx, idx] = 1
        # tmp = zscore(C); C = (tmp + tmp') / sqrt(2): sample standard deviation
        mu = C.mean(axis=0, dtype=cp.float64); sdv = self._colstd(C, mu, loop_ddof)
        Gn = cp.empty(C.shape, dtype=sd)
        _znorm(C, mu.astype(sd)[None, :], sdv.astype(sd)[None, :], mu.astype(sd)[:, None], sdv.astype(sd)[:, None], sd(SQ2), Gn)
        del C
        Gn = Gn.astype(self.pd, copy=False)
        Loc, steps = F.panda(self.R0.copy(), Gn, self.T0.copy(), 0.1)
        del Gn
        if self.mode == 'f32':
            D = self.Ag - Loc
            Pred = cp.float32(n) * D + Loc                                     # single, as in 2020
            tf = Pred.sum(axis=1).astype(cp.float64); gene = Pred.sum(axis=0).astype(cp.float64)
        else:
            D = (self.Ag - Loc).astype(cp.float64)
            Pred = n * D + Loc.astype(cp.float64)
            tf = Pred.sum(axis=1); gene = Pred.sum(axis=0)
        D = D.astype(cp.float64)
        dist = math.sqrt(float(cp.linalg.eigvalsh(D @ D.T)[-1]))               # norm(): largest singular value
        out = (cp.asnumpy(tf), cp.asnumpy(gene), dist, steps)
        return out + (cp.asnumpy(Pred),) if want_net else out
