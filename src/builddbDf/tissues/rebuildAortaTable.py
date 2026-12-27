"""Rebuild tissues/networks/lioness/Artery_Aorta_AllSamples.csv in the granddb bucket
from the 247 aorta single-sample LIONESS networks that GRAND serves.

Layout, checked against Artery_Coronary_AllSamples.csv: a header of "" followed by the
sample IDs sorted, all quoted; then one row per "TF::gene", TFs in the order of the
single-sample rows and genes in the order of their columns (the same order as the
coronary files, which is asserted); values copied verbatim from the single-sample files.

Usage:
  rebuildAortaTable.py upload          build and upload; the multipart upload is completed only
                                 if every check passes, otherwise it is aborted
  rebuildAortaTable.py dry N PATH      write the header and the first N TFs to PATH, then start
                                 and abort a test multipart upload (nothing is created)
"""
import base64
import csv
import hashlib
import io
import queue
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

B = 'granddb'
DEST = 'tissues/networks/lioness/Artery_Aorta_AllSamples.csv'
PHENO = 'https://grand.networkmedicine.org/tissues/%s/phenotypes.csv'
NTF, NGENE, NSAMPLE = 644, 30243, 247
PART = 64 * 2 ** 20
STATUS = 'rebuildAortaTable.status'

s3 = boto3.client('s3', config=Config(max_pool_connections=300, read_timeout=300,
                                      retries={'max_attempts': 10, 'mode': 'standard'}))


def log(msg):
    print(time.strftime('%H:%M:%S'), msg, file=sys.stderr, flush=True)


def phenotypes(slug):
    text = urllib.request.urlopen(PHENO % slug, timeout=120).read().decode()
    return {r['SAMPID']: r['NETWORK_URL'].split('.amazonaws.com/')[1]
            for r in csv.DictReader(io.StringIO(text))}


class Reader(threading.Thread):
    """Streams one S3 object line by line into a small queue; resumes after connection errors."""

    def __init__(self, key):
        super().__init__(daemon=True)
        self.key, self.q = key, queue.Queue(maxsize=3)

    def run(self):
        got, pending, tries = 0, b'', 0
        while True:
            try:
                try:
                    body = s3.get_object(Bucket=B, Key=self.key, Range='bytes=%d-' % got)['Body']
                except ClientError as e:
                    if got and e.response['Error']['Code'] == 'InvalidRange':
                        body = io.BytesIO(b'')   # everything was already read
                    else:
                        raise
                while True:
                    chunk = body.read(1 << 20)
                    if not chunk:
                        if pending:
                            self.q.put(pending)
                        self.q.put(None)
                        return
                    got += len(chunk)
                    pending += chunk
                    *lines, pending = pending.split(b'\n')
                    for ln in lines:
                        self.q.put(ln)
            except Exception as e:
                tries += 1
                if tries > 8:
                    self.q.put(RuntimeError('%s: %r' % (self.key, e)))
                    return
                log('reader retry %d for %s at byte %d: %r' % (tries, self.key.rsplit('/', 1)[1], got, e))
                time.sleep(5 * tries)


def take(reader):
    x = reader.q.get()
    if isinstance(x, Exception):
        raise x
    if x is None:
        raise RuntimeError('%s ended early' % reader.key)
    return x.rstrip(b'\r')


class Uploader:
    """Multipart upload with bounded memory and per-part MD5 checks."""

    def __init__(self, key):
        self.key = key
        self.uid = s3.create_multipart_upload(Bucket=B, Key=key, ContentType='binary/octet-stream')['UploadId']
        self.pool = ThreadPoolExecutor(6)
        self.slots = threading.BoundedSemaphore(8)
        self.futs, self.n, self.buf, self.buflen = [], 0, [], 0

    def write(self, data):
        self.buf.append(data)
        self.buflen += len(data)
        if self.buflen >= PART:
            joined = b''.join(self.buf)
            cut = len(joined) - len(joined) % PART
            for a in range(0, cut, PART):
                self._submit(joined[a:a + PART])
            self.buf, self.buflen = [joined[cut:]], len(joined) - cut

    def _submit(self, data):
        self.slots.acquire()
        self.n += 1
        self.futs.append(self.pool.submit(self._put, self.n, data))

    def _put(self, n, data):
        try:
            md5 = base64.b64encode(hashlib.md5(data).digest()).decode()
            for attempt in range(6):
                try:
                    r = s3.upload_part(Bucket=B, Key=self.key, UploadId=self.uid, PartNumber=n,
                                       Body=data, ContentMD5=md5)
                    return {'PartNumber': n, 'ETag': r['ETag']}
                except Exception as e:
                    if attempt == 5:
                        raise
                    log('part %d retry %d: %r' % (n, attempt + 1, e))
                    time.sleep(10 * (attempt + 1))
        finally:
            self.slots.release()

    def complete(self):
        if self.buflen:
            self._submit(b''.join(self.buf))
            self.buf, self.buflen = [], 0
        parts = [f.result() for f in self.futs]
        s3.complete_multipart_upload(Bucket=B, Key=self.key, UploadId=self.uid,
                                     MultipartUpload={'Parts': parts})
        return len(parts)

    def abort(self):
        for f in self.futs:
            try:
                f.result()
            except Exception:
                pass
        s3.abort_multipart_upload(Bucket=B, Key=self.key, UploadId=self.uid)


def canonical_order():
    key = phenotypes('Artery_coronary_tissue')['GTEX-1117F-0626-SM-5N9CS']
    lines = s3.get_object(Bucket=B, Key=key)['Body'].read().decode().rstrip('\n').split('\n')
    return lines[0].split(',')[1:], [ln.split(',', 1)[0] for ln in lines[1:]]


def main():
    mode = sys.argv[1]
    genes, tfs = canonical_order()
    assert len(genes) == NGENE and len(tfs) == NTF, (len(genes), len(tfs))
    keys = phenotypes('Artery_aorta_tissue')
    samples = sorted(keys)
    assert len(samples) == NSAMPLE, len(samples)
    log('%d samples, %d TFs x %d genes; starting %d readers' % (len(samples), NTF, NGENE, len(samples)))
    readers = [Reader(keys[s]) for s in samples]
    for r in readers:
        r.start()

    sink = Uploader(DEST) if mode == 'upload' else open(sys.argv[3], 'wb')
    try:
        heads = [take(r).decode().split(',')[1:] for r in readers]
        bad = [s for s, h in zip(samples, heads) if h != genes]
        assert not bad, 'gene columns differ from coronary in %d files, e.g. %s' % (len(bad), bad[:3])
        header = ('"",' + ','.join('"%s"' % s for s in samples) + '\n').encode()
        sink.write(header)
        nbytes, na, t0 = len(header), 0, time.time()
        for i, tf in enumerate(tfs):
            toks = [take(r).decode().split(',') for r in readers]
            off = [s for s, t in zip(samples, toks) if t[0] != tf or len(t) != NGENE + 1]
            assert not off, 'row %d: expected TF %s with %d values; %d files differ, e.g. %s' % (
                i, tf, NGENE, len(off), off[:3])
            cols = []
            for t in toks:
                c = t[1:]
                if '' in c or 'nan' in c or 'NaN' in c:
                    for k, v in enumerate(c):
                        if v in ('', 'nan', 'NaN'):
                            c[k] = 'NA'
                            na += 1
                cols.append(c)
            pre = '"' + tf + '::'
            block = ('\n'.join(pre + g + '",' + ','.join(col) for g, col in zip(genes, zip(*cols))) + '\n').encode()
            sink.write(block)
            nbytes += len(block)
            if mode == 'dry' and i + 1 >= int(sys.argv[2]):
                break
            if (i + 1) % 10 == 0 or i + 1 == NTF:
                el = time.time() - t0
                log('%d/%d TFs, %.1f GB, %.0f min elapsed, about %.0f min left'
                    % (i + 1, NTF, nbytes / 1e9, el / 60, el / (i + 1) * (NTF - i - 1) / 60))
        if mode == 'upload':
            extra = [r.key for r in readers if r.q.get() is not None]
            assert not extra, 'files with more than %d rows: %s' % (NTF, extra[:3])
            nparts = sink.complete()
            msg = 'DONE: %d bytes, %d rows, %d samples, %d parts, %d NA values' % (
                nbytes, NTF * NGENE, NSAMPLE, nparts, na)
        else:
            sink.close()
            test = Uploader('tissues/networks/lioness/.rebuild-test')
            test.write(b'x' * (PART + 10))
            test.abort()
            msg = 'DRY RUN OK: %d bytes for %d TFs, %d NA values; test multipart upload started and aborted' % (
                nbytes, int(sys.argv[2]), na)
        log(msg)
        with open(STATUS, 'w') as f:
            f.write(msg + '\n')
    except BaseException as e:
        if mode == 'upload':
            try:
                sink.abort()
                log('multipart upload aborted; nothing was created')
            except Exception as e2:
                log('abort failed: %r' % e2)
        with open(STATUS, 'w') as f:
            f.write('FAILED: %r\n' % e)
        raise


if __name__ == '__main__':
    main()
