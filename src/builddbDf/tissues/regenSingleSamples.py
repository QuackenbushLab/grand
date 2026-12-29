"""Regenerate single-sample tissue networks that are missing from S3 by extracting their
columns from the tissue's bulk file (rows "TF::gene", columns samples).

Output format = the existing single-sample files: a header of "" then the genes, one row
per TF ("TF,v1,...,vN"), values copied verbatim from the bulk file, trailing newline.

For each bulk file, one sample whose single-sample file already exists is regenerated as a
control and compared with the original; new files are uploaded only if that comparison
and every structural check pass. Uploads only create keys that do not exist yet.

The table is read as a stream, so this runs where generateSingleSample.py, which loads the whole
table, does not fit in memory. Both write the same bytes under pandas 3 (checked on three
thyroid samples); see the README for the files of 2021.

Usage: regenSingleSamples.py MISSING_TSV BULK_KEY TISSUE_SLUG upload|dry
"""
import csv
import io
import os
import sys
import time
import urllib.request

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

B = 'granddb'
PREFIX = 'tissues/networks/lioness/singleSample/'
NTF, NGENE = 644, 30243
WORK = 'regen'

missing_tsv, bulk_key, slug, mode = sys.argv[1:5]
s3 = boto3.client('s3', config=Config(read_timeout=300, retries={'max_attempts': 10, 'mode': 'standard'}))
tag = slug.replace('_tissue', '')


def log(msg):
    print(time.strftime('%H:%M:%S'), tag, msg, file=sys.stderr, flush=True)


def exists(key):
    try:
        s3.head_object(Bucket=B, Key=key)
        return True
    except ClientError:
        return False


def stream_lines(key):
    got, pending, tries = 0, b'', 0
    while True:
        try:
            body = s3.get_object(Bucket=B, Key=key, Range='bytes=%d-' % got)['Body']
            while True:
                chunk = body.read(8 << 20)
                if not chunk:
                    if pending:
                        yield pending
                    return
                got += len(chunk)
                pending += chunk
                *lines, pending = pending.split(b'\n')
                yield from lines
        except Exception as e:
            tries += 1
            if tries > 8:
                raise
            log('stream retry %d at byte %d: %r' % (tries, got, e))
            time.sleep(5 * tries)


missing = [r[1] for r in csv.reader(open(missing_tsv), delimiter='\t') if r[0] == slug]
pheno = urllib.request.urlopen('https://grand.networkmedicine.org/tissues/%s/phenotypes.csv' % slug, timeout=120).read().decode()
key_of = {r['SAMPID']: r['NETWORK_URL'].split('.amazonaws.com/')[1] for r in csv.DictReader(io.StringIO(pheno))}
for s in missing:
    assert key_of[s] == PREFIX + '%s_sample_%s.csv' % (slug, s), (s, key_of[s])
    assert not exists(key_of[s]), 'already exists: ' + key_of[s]

lines = stream_lines(bulk_key)
samples = next(csv.reader([next(lines).decode()]))[1:]
control = next(s for s in samples if s not in missing and s in key_of)
targets = missing + [control]
col = {s: samples.index(s) + 1 for s in targets}

# the gene header of the control's existing file fixes the column order
first_mb = s3.get_object(Bucket=B, Key=key_of[control], Range='bytes=0-1500000')['Body'].read()
header = first_mb[:first_mb.index(b'\n') + 1]
genes = header.decode().rstrip('\n').split(',')[1:]
assert len(genes) == NGENE, len(genes)
log('%d samples in bulk file; regenerating %d; control %s' % (len(samples), len(missing), control))

os.makedirs(WORK, exist_ok=True)
paths = {s: os.path.join(WORK, '%s_sample_%s.csv' % (slug, s)) for s in targets}
outs = {s: open(paths[s], 'wb') for s in targets}
for o in outs.values():
    o.write(header)
row = {s: [] for s in targets}
cur_tf, ntf, n, t0 = None, 0, 0, time.time()


def flush_row():
    for s in targets:
        outs[s].write(cur_tf + b',' + b','.join(row[s]) + b'\n')
        row[s] = []


for line in lines:
    if not line:
        continue
    f = line.split(b',')
    tf, gene = f[0].strip(b'"').split(b'::')
    if tf != cur_tf:
        if cur_tf is not None:
            assert len(row[control]) == NGENE, (cur_tf, len(row[control]))
            flush_row()
        cur_tf, ntf = tf, ntf + 1
    assert gene.decode() == genes[len(row[control])], (tf, gene)
    for s in targets:
        row[s].append(f[col[s]])
    n += 1
    if n % 2000000 == 0:
        log('%d/%d rows, %.0f min' % (n, NTF * NGENE, (time.time() - t0) / 60))
assert len(row[control]) == NGENE
flush_row()
for o in outs.values():
    o.close()
assert n == NTF * NGENE and ntf == NTF, (n, ntf)
log('wrote %d files of %d TFs x %d genes' % (len(targets), NTF, NGENE))

orig = s3.get_object(Bucket=B, Key=key_of[control])['Body'].read()
mine = open(paths[control], 'rb').read()
if orig == mine:
    log('control %s: byte-identical to the existing file' % control)
else:
    ol, ml = orig.decode().rstrip('\n').split('\n'), mine.decode().rstrip('\n').split('\n')
    assert len(ol) == len(ml) == NTF + 1, (len(ol), len(ml))
    assert ol[0] == ml[0], 'gene header differs'
    worst = 0.0
    for a, b in zip(ol[1:], ml[1:]):
        ta, tb = a.split(','), b.split(',')
        assert ta[0] == tb[0] and len(ta) == len(tb) == NGENE + 1, ta[0]
        for x, y in zip(ta[1:], tb[1:]):
            worst = max(worst, abs(float(x) - float(y)) / max(1.0, abs(float(x))))
    assert worst < 1e-13, worst
    log('control %s: same TFs, genes and order; values equal to 15 significant digits (max relative difference %.1e)'
        % (control, worst))
os.remove(paths[control])

if mode == 'upload':
    for s in missing:
        s3.upload_file(paths[s], B, key_of[s], ExtraArgs={'ContentType': 'binary/octet-stream'})
        size = s3.head_object(Bucket=B, Key=key_of[s])['ContentLength']
        assert size == os.path.getsize(paths[s]), key_of[s]
        os.remove(paths[s])
        log('uploaded %s (%d bytes)' % (key_of[s].rsplit('/', 1)[1], size))
    log('DONE: %d files uploaded' % len(missing))
else:
    log('DRY RUN: %d files left in %s' % (len(missing), WORK))
