"""CLUEreg's null tables (data/resDf*.csv of the site), for the database finish_cluereg.py wrote.

   resDfGene.csv / resDfTF.csv       : 10,000 random queries; every drug's cosine with each of them, each drug's row sorted
                                       genes: sizes randint(50, 500) for up and down, drawn together (no overlap) from hgnc ensembl_gene_id
                                       TFs  : sizes randint(30, 300), up and down drawn separately from hgnc symbol
   resDfGeneTau.csv / resDfTFTau.csv : every drug's own up and down sets as the query; each drug's row sorted
   sparse_randomqueries.npz / sparse_randomqueriestf.npz
                                     : the 10,000 random queries themselves (genes / TFs), one row each over the names of the
                                       database, +1 up and -1 down. The site scores a visitor's own compound against them
                                       (src/cluereg/data/ of the site), so that it is tested with the lists the drugs were.

   python nulls.py <dir with sparse_cmapreg.npz, sparse_cmapregtf.npz, drugNamesAug.csv, geneNames.csv, tfNames.csv> <hgnc_complete_set.txt> [queries]

The files are written into the same directory; with "queries" as the last word, only the two files of random queries. These
are the definitions of the first tables (2021); the random queries are drawn with a seeded generator, so a run gives the same
files again.
"""
import sys, time, numpy as np, pandas as pd, scipy.sparse as sp

SEED = 1619


def load(folder, kind):
    n = 12282 if kind == 'gene' else 644
    M = sp.load_npz('%s/sparse_cmapreg%s.npz' % (folder, '' if kind == 'gene' else 'tf')).tocsr()
    assert M.shape[0] == 2 * n
    C = np.asarray((M[:n] + M[n:]).todense(), dtype=np.float32)                # genes x drugs, entries -1 / 0 / +1
    names = pd.read_csv('%s/%s' % (folder, 'geneNames.csv' if kind == 'gene' else 'tfNames.csv'), header=None)[0].astype(str).values
    drugs = pd.read_csv('%s/drugNamesAug.csv' % folder, header=0, index_col=0).iloc[:, 0]
    assert C.shape == (len(names), len(drugs)), (C.shape, len(names), len(drugs))
    assert len(set(names)) == len(names)                                        # so that np.in1d(names, set) marks one row per name
    return C, names, drugs


def cosine(Q, C):
    """cosine_similarity(Q, C.T): rows of Q against columns of C; a zero vector gives 0. Dot products are small integers, exact in single."""
    Qg = np.asarray(Q, dtype=np.float32); Cg = np.asarray(C, dtype=np.float32)
    D = (Qg @ Cg).astype(np.float64)
    nq = np.sqrt((Qg.astype(np.float64) ** 2).sum(axis=1)); nc = np.sqrt((Cg.astype(np.float64) ** 2).sum(axis=0))
    nq[nq == 0] = 1.0; nc[nc == 0] = 1.0
    return D / nq[:, None] / nc[None, :]


def tau_table(C, names):
    """Row j: drug j's cosine with every drug's own signature, sorted."""
    K = cosine(C.T, C)                                                          # [i, j] = cos(query i, drug j)
    K = np.ascontiguousarray(K.T)                                               # resDf.iloc[:, i] = cosDist of query i
    K.sort(axis=1)
    return K


def random_queries(names, universe, low, high, ntrials, rng, together):
    """The random queries, trials x names: +1 where a query lists the name as up, -1 as down."""
    a = rng.integers(low, high, size=2 * ntrials)                               # np.random.randint(low, high): high excluded
    Q = np.zeros((ntrials, len(names)), dtype=np.int8)
    uni = np.asarray(universe, dtype=object); pos = {nm: i for i, nm in enumerate(names)}
    for t in range(ntrials):
        up_n, down_n = int(a[t]), int(a[t + 1])
        if together:
            pick = uni[rng.choice(len(uni), size=up_n + down_n, replace=False)]
            down, up = pick[:down_n], pick[down_n:down_n + up_n]
        else:
            up = uni[rng.choice(len(uni), size=up_n, replace=False)]; down = uni[rng.choice(len(uni), size=down_n, replace=False)]
        Q[t, [pos[x] for x in up if x in pos]] = 1                             # intersectUp - intersectDown
        Q[t, [pos[x] for x in down if x in pos]] -= 1
    return Q


def random_table(C, Q):
    """Row j: drug j's cosine with every random query, sorted."""
    K = np.ascontiguousarray(cosine(Q, C).T)                                    # drugs x trials
    K.sort(axis=1)
    return K


def write_queries(Q, path):
    sp.save_npz(path, sp.csr_matrix(Q))
    print('   wrote %s: %d queries x %d names, %d entries' % (path, Q.shape[0], Q.shape[1], int((Q != 0).sum())), flush=True)


def write(K, drugs, path):
    t = time.time()
    pd.DataFrame(K, index=pd.Index(drugs.values, name=drugs.name)).to_csv(path)
    print('   wrote %s: %d rows x %d values (%.0f s)' % (path, K.shape[0], K.shape[1], time.time() - t), flush=True)


if __name__ == '__main__':
    folder = sys.argv[1]
    hg = pd.read_csv(sys.argv[2], sep='\t', low_memory=False)
    uni = {'gene': hg['ensembl_gene_id'].values, 'tf': hg['symbol'].values}
    print('hgnc table: %d rows; with an Ensembl id %d; symbols %d' % (len(hg), hg['ensembl_gene_id'].notna().sum(), hg['symbol'].notna().sum()), flush=True)
    spec = {'gene': (50, 500, True, 'resDfGene'), 'tf': (30, 300, False, 'resDfTF')}
    only_queries = sys.argv[3:] == ['queries']
    for kind in ('tf', 'gene'):
        C, names, drugs = load(folder, kind); low, high, together, stem = spec[kind]
        print('%s: %d names, %d drugs; drugs with an empty signature: %d' % (kind, len(names), C.shape[1], int((np.abs(C).sum(0) == 0).sum())), flush=True)
        Q = random_queries(names, uni[kind], low, high, 10000, np.random.default_rng(SEED), together)
        write_queries(Q, '%s/sparse_randomqueries%s.npz' % (folder, '' if kind == 'gene' else 'tf'))
        if only_queries:
            continue
        K = tau_table(C, names); write(K, drugs, '%s/%sTau.csv' % (folder, stem)); del K
        Kr = random_table(C, Q); write(Kr, drugs, '%s/%s.csv' % (folder, stem)); del Kr
