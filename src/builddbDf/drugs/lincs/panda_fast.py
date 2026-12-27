"""Same computation as panda2019.py, with the passes over the gene-by-gene matrix fused into GPU
kernels and every column sum accumulated in double precision."""
import math
import cupy as cp

_sum64 = cp.ReductionKernel('T x', 'float64 y', '(double)x', 'a + b', 'y = a', '0', 'sum64', reduce_type='double')
_sumsq64 = cp.ReductionKernel('T x', 'float64 y', '(double)x * (double)x', 'a + b', 'y = a', '0', 'sumsq64', reduce_type='double')
_sumsqdev64 = cp.ReductionKernel('T x, float64 m', 'float64 y', '((double)x - m) * ((double)x - m)', 'a + b', 'y = a', '0',
                                 'sumsqdev64', reduce_type='double')
_tnorm = cp.ElementwiseKernel('T a, T b, T c', 'T out', 'out = a / sqrt(b + c - (a < 0 ? -a : a))', 'tnorm')
_mix = cp.ElementwiseKernel('T x, T y, T ca, T cb', 'T z', 'z = ca * x + cb * y', 'mix')
_coex = cp.ElementwiseKernel('float64 c, float64 di, float64 dj', 'float64 out',
                             'double v = c / di / dj; if (v > 1.0) v = 1.0; if (v < -1.0) v = -1.0; if (v != v) v = 0.0; out = v', 'coex')
_norm2 = cp.ElementwiseKernel('float64 c, float64 mj, float64 sj, float64 mi, float64 si', 'T out',
                              'out = ((c - mj) / sj + (c - mi) / si) * 0.70710678118654752440', 'norm2')


def _tf2(X, Y):
    """Tfunction(X, Y) of the MATLAB code."""
    A = X @ Y
    dt = A.dtype
    _tnorm(A, _sumsq64(Y, axis=0).astype(dt)[None, :], _sumsq64(X, axis=1).astype(dt)[:, None], A)
    return A


def _tf1(X):
    """Tfunction(X)."""
    A = X @ X.T
    c = _sumsq64(X, axis=1).astype(A.dtype)
    _tnorm(A, c[None, :], c[:, None], A)
    return A


def _update_diagonal(M, num, alpha, step):
    idx = cp.arange(num)
    d = M[idx, idx].astype(cp.float64)
    mean = (_sum64(M, axis=0) - d) / (num - 1)
    var = (_sumsqdev64(M, mean[None, :], axis=0) - (d - mean) ** 2) / (num - 1)
    M[idx, idx] = (cp.sqrt(var) * (num * math.exp(2 * alpha * step))).astype(M.dtype)
    return M


def panda(RegNet, G, T, alpha, max_steps=500, resp=0.5, force_steps=None, trace=None):
    """RegNet (TFs x genes), G (genes x genes; overwritten), T (TFs x TFs): all of one dtype."""
    dt = RegNet.dtype.type
    ca, cb = dt(1 - alpha), dt(alpha)
    nTF, nG = RegNet.shape
    step, hamming = 0, 1.0
    while (hamming > 0.001) if force_steps is None else (step < force_steps):
        W = (_tf2(T, RegNet) + _tf2(RegNet, G)) * dt(0.5) if resp == 0.5 else dt(resp) * _tf2(T, RegNet) + dt(1 - resp) * _tf2(RegNet, G)
        hamming = float(cp.abs(RegNet - W).mean())
        if trace is not None: trace.append(hamming)
        RegNet = ca * RegNet + cb * W
        del W
        if (hamming > 0.001) if force_steps is None else (step < force_steps - 1):
            T = ca * T + cb * _update_diagonal(_tf1(RegNet), nTF, alpha, step)
            C2 = _update_diagonal(_tf1(RegNet.T), nG, alpha, step)
            _mix(G, C2, ca, cb, G)
            del C2
        step += 1
        if step >= max_steps:
            raise RuntimeError('PANDA did not converge in %d steps (hamming %g)' % (step, hamming))
    return RegNet, step


def coexpression_normalised(E, dtype):
    """NormalizeNetwork(Coexpression(E)) for E = samples x genes, computed in float64 and returned as `dtype`."""
    E = cp.asarray(E, dtype=cp.float64)
    X = E - E.mean(axis=0, keepdims=True)
    C = X.T @ X
    d = cp.sqrt(cp.diagonal(C)).copy()
    _coex(C, d[:, None], d[None, :], C)
    n = C.shape[0]
    idx = cp.arange(n)
    C[idx, idx] = 1.0
    return normalise_symmetric(C, dtype)


def normalise_symmetric(C, dtype):
    """NormalizeNetwork for a symmetric float64 matrix (row statistics equal column statistics)."""
    n = C.shape[0]
    mu = _sum64(C, axis=0) / n
    sd = cp.sqrt(_sumsqdev64(C, mu[None, :], axis=0) / n)
    sd[sd == 0] = 1.0
    G = cp.empty(C.shape, dtype=dtype)
    _norm2(C, mu[None, :], sd[None, :], mu[:, None], sd[:, None], G)
    return G


def targeting(E, RegNet0, TFCoop0, alpha, dtype):
    G = coexpression_normalised(E, dtype)
    net, steps = panda(RegNet0.astype(dtype, copy=False), G, TFCoop0.astype(dtype, copy=False), alpha)
    del G
    net = net.astype(cp.float64)
    return net.sum(axis=1), net.sum(axis=0), steps
