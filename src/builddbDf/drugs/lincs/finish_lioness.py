"""The per-sample run (173,013 drug samples) -> everything the site derives from it.

    python finish_lioness.py assemble    -> OUT/tf_targeting.npy (samples x 652 TFs), gene_targeting.npy (samples x 12,328 genes), dist.npy
    python finish_lioness.py tables      -> Drugs_sampleDist.csv, drug_vars_update.csv (per-sample fields of the site's table), drugslanding_update.csv
    python finish_lioness.py csv         -> Drugs_TF_Targeting_AllSamples.csv, Drugs_Gene_Targeting_AllSamples.csv, Drugs_Gene_Expression_AllSamples.csv

Reads the part files of build_lioness.py (SRC; copy every worker's files there first), the signatures and priors in /data/work,
and two exports of the site's database (DB): drugsample_fields.csv, the Drugsample table with at least the columns sig_id,
cleannames and pert_iname, in the order of the table; druglanding_fields.csv, the Druglanding table with at least the column drug.

Definitions, as the site's files were made:
  generatecluereg.m           distMat(i) = norm(LocNet - AgNet); tables written genes/TFs as rows, samples as columns, header "Row,<sample ids>"
  buildDrugDf.m               infl = floor(dist / max(dist) * 1000) / 1000
  the per-sample counts       difftar / difftargenes = number of TFs / genes whose targeting, z-scored across samples (population sd), is beyond +-2
                              diffexp = number of TF genes whose Level 5 value is beyond +-2
                              diffexpgenes = number of genes whose Level 5 value, z-scored across samples, is beyond +-2
                              per drug: avgtftar, avggenetar = mean of difftar, difftargenes over the drug's rows of the table, the "All" row (0) included
"""
import glob, os, shutil, sys, time, numpy as np, pandas as pd
from multiprocessing import Pool

W = '/data/work/'; SRC = '/data/out/lioness'; OUT = '/data/out/drugs'; DB = '/data/in/site_db/'
N, NTF, NG = 173013, 652, 12328
stage = sys.argv[1]
os.makedirs(OUT, exist_ok=True)
ids = np.concatenate([np.load(W + 'level5_ids_GSE92742.npy'), np.load(W + 'level5_ids_GSE70138.npy')]).astype(str)
assert len(ids) == N
tfs = np.load(W + 'p2020_tfs.npy').astype(str); genes = np.load(W + 'p2020_genes.npy').astype(str)


def sample_table():
    d = pd.read_csv(DB + 'drugsample_fields.csv', dtype=str, keep_default_na=False)
    s = d[d['sig_id'] != '-'].reset_index(drop=True)
    assert (s['sig_id'].values == ids).all(), 'the site table is not in the order of the matrices'
    return d, s


def count_beyond(M, lo=0):
    """Per sample, how many columns of M (samples x features) are beyond +-2 after z-scoring every column across samples (population sd)."""
    n = M.shape[0]; s1 = np.zeros(M.shape[1]); s2 = np.zeros(M.shape[1])
    for a in range(0, n, 8192):
        x = np.asarray(M[a:a + 8192], dtype=np.float64); s1 += x.sum(0); s2 += (x * x).sum(0)
    mu = s1 / n; sd = np.sqrt(np.maximum(s2 / n - mu * mu, 0)); out = np.zeros(n, int)
    for a in range(0, n, 8192):
        x = np.asarray(M[a:a + 8192], dtype=np.float64); out[a:a + 8192] = (np.abs((x - mu) / sd) > 2).sum(1)
    return out, mu, sd


def count_raw(M, cols=None):
    out = np.zeros(M.shape[0], int)
    for a in range(0, M.shape[0], 8192):
        x = np.asarray(M[a:a + 8192]); x = x if cols is None else x[:, cols]; out[a:a + 8192] = (np.abs(x) > 2).sum(1)
    return out


def derived(tf, gene, exp, dist):
    tfcols = np.where(np.isin(genes, tfs))[0]
    return dict(infl=np.floor(dist / dist.max() * 1000) / 1000, difftar=count_beyond(tf)[0], difftargenes=count_beyond(gene)[0], diffexp=count_raw(exp, tfcols), diffexpgenes=count_beyond(exp)[0])


if stage == 'assemble':
    tf = np.lib.format.open_memmap(OUT + '/tf_targeting.npy', mode='w+', dtype=np.float32, shape=(N, NTF))
    gene = np.lib.format.open_memmap(OUT + '/gene_targeting.npy', mode='w+', dtype=np.float32, shape=(N, NG))
    dist = np.full(N, np.nan); steps = np.zeros(N, int); seen = np.zeros(N, int)
    for f in sorted(glob.glob(SRC + '/part_*.npz')):
        z = np.load(f); i = z['i']; o = np.argsort(i)
        tf[i[o]] = z['tf'][o]; gene[i[o]] = z['gene'][o]; dist[i] = z['dist']; steps[i] = z['steps']; seen[i] += 1
    tf.flush(); gene.flush()
    print('samples present: %d of %d (computed twice: %d); PANDA steps: %s; distances finite: %s' % ((seen > 0).sum(), N, (seen > 1).sum(), np.unique(steps[seen > 0]).tolist(), bool(np.isfinite(dist[seen > 0]).all())))
    assert (seen == 1).all()
    ok = all(np.isfinite(np.asarray(tf[a:a + 8192])).all() and np.isfinite(np.asarray(gene[a:a + 8192])).all() for a in range(0, N, 8192)); print('all targeting values finite:', ok); assert ok
    np.save(OUT + '/dist.npy', dist); np.save(OUT + '/steps.npy', steps); np.save(OUT + '/ids.npy', ids)

elif stage == 'tables':
    d, s = sample_table()
    dist = np.load(OUT + '/dist.npy')
    new = derived(np.load(OUT + '/tf_targeting.npy', mmap_mode='r'), np.load(OUT + '/gene_targeting.npy', mmap_mode='r'), np.load(W + 'exp2020.npy', mmap_mode='r'), dist)
    with open(OUT + '/Drugs_sampleDist.csv', 'w') as f:
        f.write('Row,distMat\n'); f.writelines('%s,%.15g\n' % (i, v) for i, v in zip(ids, dist))
    upd = pd.DataFrame({'sig_id': ids, 'cleannames': s['cleannames'].values, 'infl': ['%g' % v for v in new['infl']], 'difftar': new['difftar'], 'difftargenes': new['difftargenes'],
                        'diffexp': new['diffexp'], 'diffexpgenes': new['diffexpgenes']})
    upd.to_csv(OUT + '/drug_vars_update.csv', index=False)
    land = pd.read_csv(DB + 'druglanding_fields.csv', dtype=str, keep_default_na=False)
    g = pd.DataFrame({'drug': s['pert_iname'].values, 'difftar': new['difftar'], 'difftargenes': new['difftargenes']}).groupby('drug')
    cnt = g.size(); rows = []
    for r in land.itertuples():
        n = int(cnt.get(r.drug, 0)); x = g.get_group(r.drug) if n else None
        rows.append((r.drug, n, round(x['difftar'].sum() / (n + 1), 4) if n else 0, round(x['difftargenes'].sum() / (n + 1), 4) if n else 0))
    L = pd.DataFrame(rows, columns=['drug', 'nsamples', 'avgtftar', 'avggenetar'])
    L[['drug', 'nsamples', 'avgtftar', 'avggenetar']].to_csv(OUT + '/drugslanding_update.csv', index=False)
    print('written:', sorted(os.listdir(OUT)))

elif stage == 'csv':
    def write_rows(args):
        path, src, j0, j1, names = args
        M = np.load(src, mmap_mode='r'); block = np.ascontiguousarray(np.asarray(M[:, j0:j1]).T)
        with open(path, 'w') as f:
            for nm, row in zip(names, block):
                f.write(nm + ',' + ','.join(['%.9g' % v for v in row.tolist()]) + '\n')
        return path
    for name, src, rows, step in (('Drugs_TF_Targeting_AllSamples.csv', OUT + '/tf_targeting.npy', tfs, 48), ('Drugs_Gene_Targeting_AllSamples.csv', OUT + '/gene_targeting.npy', genes, 64),
                                  ('Drugs_Gene_Expression_AllSamples.csv', W + 'exp2020.npy', genes, 64)):
        if len(sys.argv) > 2 and sys.argv[2] not in name:
            continue
        t = time.time(); tmp = OUT + '/tmp_csv'; os.makedirs(tmp, exist_ok=True)
        jobs = [('%s/%06d.part' % (tmp, j0), src, j0, min(j0 + step, len(rows)), list(rows[j0:j0 + step])) for j0 in range(0, len(rows), step)]
        with Pool(12) as p:
            parts = p.map(write_rows, jobs, chunksize=1)
        with open(OUT + '/' + name, 'wb') as out:
            out.write(('Row,' + ','.join(ids) + '\n').encode())
            for pth in parts:
                with open(pth, 'rb') as f:
                    shutil.copyfileobj(f, out, 1 << 24)
                os.remove(pth)
        os.rmdir(tmp)
        print('%s: %d rows x %d samples, %.1f GB, %.0f s' % (name, len(rows), N, os.path.getsize(OUT + '/' + name) / 1e9, time.time() - t), flush=True)
