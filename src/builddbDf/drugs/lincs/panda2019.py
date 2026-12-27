"""PANDA exactly as CLUEreg's 2019 pipeline ran it (netZooM / matlab-panda, July 2019),
ported line by line so that it can run on a GPU.

MATLAB sources mirrored here (netZooM commit 6cb47c6, identical to matlab-panda/lib):
  Coexpression.m      corr(X,'type','pearson','rows','pairwise'); NaN -> 0, diagonal -> 1
  NormalizeNetwork.m  (zscore(X,1,1) + zscore(X,1,2)) / sqrt(2)      [population std]
  Tfunction.m, UpdateDiagonal.m, PANDA.m                             [alpha = 0.1, stop at hamming <= 0.001]

`xp` is numpy or cupy; arrays keep whatever dtype they are given.
"""
import math
import numpy as np


def _zscore(X, axis, xp):
    mu = X.mean(axis=axis, keepdims=True)
    sd = X.std(axis=axis, keepdims=True)                 # ddof=0, as zscore(X,1,dim)
    sd = xp.where(sd == 0, xp.ones_like(sd), sd)         # MATLAB zscore: sigma0(sigma0==0) = 1
    return (X - mu) / sd


def normalize_network(X, xp):
    out = _zscore(X, 0, xp)
    out += _zscore(X, 1, xp)
    out /= math.sqrt(2.0)
    return out


def coexpression(E, xp):
    """E: samples x genes. Pearson correlation between genes, with MATLAB's and netZooM's conventions."""
    X = E - E.mean(axis=0, keepdims=True)
    C = X.T @ X
    d = xp.sqrt(xp.diagonal(C)).copy()
    C /= d[None, :]
    C /= d[:, None]                                      # zero-variance genes (and n == 1) give NaN
    xp.clip(C, -1.0, 1.0, out=C)                         # MATLAB limits off-diagonal elements to [-1, 1]; NaN stays NaN
    bad = xp.isnan(C)
    C[bad] = 0.0                                         # netZooM: NaN -> 0 ...
    idx = xp.arange(C.shape[0])
    C[idx, idx] = 1.0                                    # ... and the diagonal is 1 (corr already puts exact ones there)
    return C


def tfunction2(X, Y, xp):
    A = X @ Y
    B = (Y * Y).sum(axis=0, keepdims=True)
    Cv = (X * X).sum(axis=1, keepdims=True)
    den = B + Cv
    den -= xp.abs(A)
    xp.sqrt(den, out=den)
    A /= den
    return A


def tfunction1(X, xp):
    A = X @ X.T
    Cv = (X * X).sum(axis=1)
    den = Cv[None, :] + Cv[:, None]
    den -= xp.abs(A)
    xp.sqrt(den, out=den)
    A /= den
    return A


def update_diagonal(M, num, alpha, step, xp):
    """diagMat(diag) = nanstd(diagMat with NaN diagonal, 1) * num * exp(2*alpha*step), column by column."""
    idx = xp.arange(num)
    d = M[idx, idx].copy()
    mean = (M.sum(axis=0) - d) / (num - 1)
    dev = M - mean[None, :]
    dev *= dev
    var = (dev.sum(axis=0) - (d - mean) ** 2) / (num - 1)
    del dev
    M[idx, idx] = xp.sqrt(var) * (num * math.exp(2 * alpha * step))
    return M


def panda(RegNet, GeneCoReg, TFCoop, alpha, xp, max_steps=500):
    """Returns the final network and the number of steps. Inputs are not modified."""
    nTF, nG = RegNet.shape
    step, hamming = 0, 1.0
    while hamming > 0.001:
        R = tfunction2(TFCoop, RegNet, xp)
        A = tfunction2(RegNet, GeneCoReg, xp)
        W = (R + A) * 0.5
        del R, A
        hamming = float(xp.abs(RegNet - W).mean())
        RegNet = (1 - alpha) * RegNet + alpha * W
        del W
        if hamming > 0.001:
            PPI = update_diagonal(tfunction1(RegNet, xp), nTF, alpha, step, xp)
            TFCoop = (1 - alpha) * TFCoop + alpha * PPI
            del PPI
            CoReg2 = update_diagonal(tfunction1(RegNet.T, xp), nG, alpha, step, xp)
            GeneCoReg = (1 - alpha) * GeneCoReg + alpha * CoReg2
            del CoReg2
        step += 1
        if step >= max_steps:
            raise RuntimeError('PANDA did not converge in %d steps (hamming %g)' % (step, hamming))
    return RegNet, step


def targeting(E, RegNet0, TFCoop0, alpha, xp, dtype):
    """One compound: expression (samples x genes, float64) -> (TF targeting, gene targeting, steps).

    Coexpression and its normalisation are always done in float64; `dtype` is the precision of the
    message-passing iterations."""
    C = normalize_network(coexpression(xp.asarray(E, dtype=xp.float64), xp), xp).astype(dtype, copy=False)
    net, steps = panda(RegNet0.astype(dtype, copy=False), C, TFCoop0.astype(dtype, copy=False), alpha, xp)
    del C
    net = net.astype(xp.float64)
    return net.sum(axis=1), net.sum(axis=0), steps
