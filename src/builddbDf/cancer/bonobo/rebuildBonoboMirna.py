#!/usr/bin/env python3
"""Rebuild breast cancer BONOBO miRNA networks of GRAND from their source matrices.

convert_bonobo.py fetched each source matrix with "curl -O" and kept the miRNA rows and the gene columns:
    df = pd.read_csv(source, sep='\\t')
    newdf = df.iloc[19504:, :19504]; newdf.index = df.columns[19504:]; newdf.to_csv(...)
In July 2024 curl saved an S3 error page instead of the matrix for 20 samples (GSM496888 to GSM496899 and
GSM496901 to GSM496908), and each was published as a "network" of one 46-byte line. A 21st file, GSM496887, was
published cut off after 176 of its 384 rows. On 2026-12-18 this script rebuilt these 21 files in
s3://granddb/cancer/breast_cancer/bonobo/networks/. Run on published files that were complete, it gives them
back byte for byte, and what the cut-off file held equals the beginning of its rebuilt file.

A source matrix is 19,888 x 19,888 without row names (19,504 genes, then 384 miRNAs), about 8 GB. Only its header
line and its last 384 lines go into the result, so this reads the first MiB and the end of the object and runs the
same pandas calls on them. Before writing, it checks that the rows it read are the miRNA rows in the order of the
names: their miRNA x miRNA block must be symmetric with a diagonal of 1.

  rebuildBonoboMirna.py test   GSM... [GSM...]   rebuild samples whose published file is good and compare byte for byte
  rebuildBonoboMirna.py build  GSM... [GSM...]   write out/BRCA_mirna_bonobo_<GSM>.csv; nothing goes to S3
  rebuildBonoboMirna.py upload GSM... [GSM...]   build, then replace the published object, only if it is a 46-byte file
  rebuildBonoboMirna.py upload_cut GSM...        build, then replace the published object, only if it is a file that was cut
                                                 off: shorter than the rebuilt file and equal to its beginning, byte for byte
A line of JSON per sample is appended to bonobo_<mode>.jsonl.

pandas 1.2 or later is needed for the byte-for-byte result: its default reader keeps 17 digits of a value, as the
one that wrote the published files did.
"""
import sys, os, io, re, json, time, hashlib
import numpy as np, pandas as pd
import boto3
from boto3.s3.transfer import TransferConfig
from botocore.config import Config

SB, SP = 'jqlabusers', 'esaha/LIGER/BONOBO_2023/networks/GSE19783_bonobo_coexpression/'
GB, GP = 'granddb', 'cancer/breast_cancer/bonobo/networks/'
MIR = 19504                      # mirIndex of convert_bonobo.py: the genes come first
STUB = 46                        # size of the files written from an error page
s3 = boto3.client('s3', region_name='us-east-2', config=Config(retries={'max_attempts': 10, 'mode': 'standard'}))
BARE_INT = re.compile(rb'(?:^|\t)[-+]?\d+(?=\t|$)', re.M)     # a value without decimal point or exponent


def last_lines(key, size, etag, n, guess):
    """The last n complete lines of the object, as bytes."""
    want = guess
    while True:
        want = min(want, size)
        body = s3.get_object(Bucket=SB, Key=key, Range='bytes=%d-%d' % (size - want, size - 1), IfMatch=etag)['Body'].read()
        assert len(body) == want and body.endswith(b'\n'), 'the object does not end with a line break'
        pos = len(body) - 1
        for _ in range(n):
            pos = body.rfind(b'\n', 0, pos)
            if pos < 0:
                break
        if pos >= 0 or want == size:
            assert pos >= 0 or body.count(b'\n') == n, 'fewer than %d lines' % n
            return body[pos + 1:], want
        want = int(want * 1.5)


def build(gsm, outdir):
    key = SP + 'bonobo_%s.txt' % gsm
    h = s3.head_object(Bucket=SB, Key=key)
    size, etag = h['ContentLength'], h['ETag']
    head = s3.get_object(Bucket=SB, Key=key, Range='bytes=0-1048575', IfMatch=etag)['Body'].read()
    hdr = head[:head.index(b'\n') + 1]
    ncol = hdr.count(b'\t') + 1
    nmir = ncol - MIR
    assert nmir > 0 and b'\r' not in hdr and b'"' not in hdr
    second = head[len(hdr):]; second = second[:second.index(b'\n')]
    assert second.count(b'\t') == ncol - 1, 'the rows carry a name column'       # no row names: a row has as many fields as the header
    tail, read = last_lines(key, size, etag, nmir, int(nmir * (size / (ncol + 1.0)) * 1.25))
    lines = tail.split(b'\n')
    assert lines[-1] == b'' and len(lines) == nmir + 1
    assert all(l.count(b'\t') == ncol - 1 for l in lines[:-1]), 'a row with another number of fields'
    assert not BARE_INT.search(tail), 'a value without decimal point: the column type could differ from a full read'
    # ---- the calls of convert_bonobo.py, on the header and the last nmir rows
    df = pd.read_csv(io.BytesIO(hdr + tail), sep='\t')
    assert df.shape == (nmir, ncol) and all(str(t) == 'float64' for t in set(df.dtypes)), (df.shape, set(df.dtypes))
    mirNames = df.columns[MIR:]
    newdf = df.iloc[:, :MIR]            # df.iloc[mirIndex:, :mirIndex] of the whole matrix
    newdf.index = mirNames
    out = os.path.join(outdir, 'BRCA_mirna_bonobo_%s.csv' % gsm)
    newdf.to_csv(out)
    # ---- are these the miRNA rows, in the order of the names? Their miRNA x miRNA block must be symmetric
    blk = df.iloc[:, MIR:].values
    fin = np.isfinite(blk)
    diag = np.diag(blk); dfin = np.isfinite(diag)
    vals = newdf.values
    res = {'sample': gsm, 'source_size': size, 'source_etag': etag, 'source_bytes_read': read + len(head), 'rows': nmir, 'genes': MIR,
           'block_nan_pattern_symmetric': bool((fin == fin.T).all()), 'block_max_asymmetry': float(np.nanmax(np.abs(blk - blk.T))) if fin.any() else None,
           'diag_finite': int(dfin.sum()), 'diag_max_dev_from_1': float(np.abs(diag[dfin] - 1).max()) if dfin.any() else None,
           'empty_rows': int((~np.isfinite(vals)).all(1).sum()), 'empty_cols': int((~np.isfinite(vals)).all(0).sum()),
           'empty_cells': int((~np.isfinite(vals)).sum()), 'abs_max': float(np.nanmax(np.abs(vals))) if np.isfinite(vals).any() else None,
           'header_sha256': hashlib.sha256(open(out, 'rb').readline()).hexdigest(), 'out': out, 'out_size': os.path.getsize(out)}
    hsh = hashlib.sha256()
    with open(out, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 22), b''):
            hsh.update(chunk)
    res['out_sha256'] = hsh.hexdigest()
    assert res['block_nan_pattern_symmetric'] and (res['block_max_asymmetry'] is None or res['block_max_asymmetry'] < 1e-9), 'the last rows are not the miRNA rows'
    assert res['diag_max_dev_from_1'] is None or res['diag_max_dev_from_1'] < 1e-6, 'the diagonal of the miRNA block is not 1'
    return res


def published(gsm):
    k = GP + 'BRCA_mirna_bonobo_%s.csv' % gsm
    return k, s3.head_object(Bucket=GB, Key=k)


def sha_of_object(bucket, key):
    hsh = hashlib.sha256(); n = 0
    body = s3.get_object(Bucket=bucket, Key=key)['Body']
    for chunk in iter(lambda: body.read(1 << 22), b''):
        hsh.update(chunk); n += len(chunk)
    return hsh.hexdigest(), n


if __name__ == '__main__':
    mode, samples = sys.argv[1], sys.argv[2:]
    assert mode in ('test', 'build', 'upload', 'upload_cut')
    outdir = 'out'; os.makedirs(outdir, exist_ok=True)
    with open('bonobo_%s.jsonl' % mode, 'a') as log:
        for gsm in samples:
            t0 = time.time()
            try:
                k, ph = published(gsm)
                if mode == 'test' and ph['ContentLength'] <= STUB:
                    raise RuntimeError('the published file is one of the empty ones, nothing to compare with')
                if mode == 'upload' and ph['ContentLength'] != STUB:
                    raise RuntimeError('the published file has %d bytes: not replaced' % ph['ContentLength'])
                res = build(gsm, outdir)
                res.update(mode=mode, published_size_before=ph['ContentLength'], published_etag_before=ph['ETag'])
                if mode == 'test':
                    psha, pn = sha_of_object(GB, k)
                    res['published_sha256'] = psha
                    res['identical'] = (psha == res['out_sha256'] and pn == res['out_size'])
                    if not res['identical']:      # where do they part?
                        a = open(res['out'], 'rb').read(); b = s3.get_object(Bucket=GB, Key=k)['Body'].read()
                        i = next((j for j in range(min(len(a), len(b))) if a[j] != b[j]), min(len(a), len(b)))
                        res['first_difference_at'] = i; res['rebuilt_there'] = a[max(0, i - 60):i + 60].decode('latin1'); res['published_there'] = b[max(0, i - 60):i + 60].decode('latin1')
                    os.remove(res['out'])
                if mode == 'upload_cut':
                    psha, pn = sha_of_object(GB, k)
                    hsh = hashlib.sha256()
                    with open(res['out'], 'rb') as f:
                        left = pn
                        while left > 0:
                            chunk = f.read(min(1 << 22, left)); hsh.update(chunk); left -= len(chunk)
                    res['published_sha256_before'] = psha
                    if not (STUB < pn < res['out_size'] and hsh.hexdigest() == psha):
                        raise RuntimeError('the published file (%d bytes) is not the beginning of the rebuilt file: not replaced' % pn)
                    res['published_was_beginning_of_rebuilt'] = True
                if mode in ('upload', 'upload_cut'):
                    s3.upload_file(res['out'], GB, k, ExtraArgs={'ContentType': 'text/csv'},
                                   Config=TransferConfig(multipart_threshold=8 * 1024 * 1024, multipart_chunksize=8 * 1024 * 1024, max_concurrency=4))
                    back, n = sha_of_object(GB, k)
                    res['published_etag_after'] = s3.head_object(Bucket=GB, Key=k)['ETag']
                    res['uploaded_identical'] = (back == res['out_sha256'] and n == res['out_size'])
                    if res['uploaded_identical']:
                        os.remove(res['out'])
                res['seconds'] = round(time.time() - t0, 1); res['status'] = 'ok'
            except Exception as e:
                res = {'sample': gsm, 'mode': mode, 'status': 'error', 'error': '%s: %s' % (type(e).__name__, str(e)[:400])}
            log.write(json.dumps(res) + '\n'); log.flush()
            show = {x: res.get(x) for x in ('status', 'identical', 'uploaded_identical', 'out_size', 'published_size_before', 'empty_rows', 'empty_cols',
                                             'block_max_asymmetry', 'diag_max_dev_from_1', 'source_bytes_read', 'seconds', 'error', 'first_difference_at', 'published_was_beginning_of_rebuilt') if res.get(x) is not None}
            print(gsm, show, flush=True)
