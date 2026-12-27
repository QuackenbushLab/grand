# Read-only check of the uploaded Artery_Aorta_AllSamples.csv against the single-sample
# files it was built from: header, first rows, 40 random rows (4 sample columns each),
# last row, size, and anonymous public access.
import csv
import io
import random
import urllib.request

import boto3

s3 = boto3.client('s3')
B = 'granddb'
KEY = 'tissues/networks/lioness/Artery_Aorta_AllSamples.csv'
text = urllib.request.urlopen('https://grand.networkmedicine.org/tissues/Artery_aorta_tissue/phenotypes.csv',
                              timeout=120).read().decode()
keys = {r['SAMPID']: r['NETWORK_URL'].split('.amazonaws.com/')[1] for r in csv.DictReader(io.StringIO(text))}
samples = sorted(keys)


def rng(a, b):
    return s3.get_object(Bucket=B, Key=KEY, Range='bytes=%d-%d' % (a, b))['Body'].read()


def single(sample):
    lines = s3.get_object(Bucket=B, Key=keys[sample])['Body'].read().decode().rstrip('\n').split('\n')
    genes = lines[0].split(',')[1:]
    rows = {}
    order = []
    for ln in lines[1:]:
        t = ln.split(',')
        order.append(t[0])
        rows[t[0]] = t[1:]
    return genes, order, rows


h = s3.head_object(Bucket=B, Key=KEY)
size = h['ContentLength']
print('object: %d bytes (%.1f GiB), ContentType=%s, parts=%s, last modified %s'
      % (size, size / 2 ** 30, h.get('ContentType'), h.get('ETag', '').split('-')[-1].strip('"'), h['LastModified']))

cols = {0: single(samples[0]), 100: single(samples[100]), 200: single(samples[200]), 246: single(samples[246])}
genes, tfs, _ = cols[0]
G = len(genes)
gidx = {g: i for i, g in enumerate(genes)}
tidx = {t: i for i, t in enumerate(tfs)}

first = rng(0, 8 * 2 ** 20)
nl = first.index(b'\n')
print('header ok:', first[:nl + 1].decode() == '"",' + ','.join('"%s"' % s for s in samples) + '\n')
blines = first[nl + 1:].split(b'\n')[:-1]
bad = 0
for r, bl in enumerate(blines):
    t = bl.decode().split(',')
    tf, g = tfs[r // G], genes[r % G]
    bad += t[0] != '"%s::%s"' % (tf, g) or len(t) != 248 or any(
        t[c + 1] != cols[c][2][tf][r % G] for c in cols)
print('first %d rows: rows with any mismatch %d' % (len(blines), bad))

random.seed(7)
offs = sorted(random.randrange(len(first), size - 2 ** 20) for _ in range(40))
prev, mono, bad = -1, True, 0
for o in offs:
    t = rng(o, o + 2 ** 20 - 1).split(b'\n')[1].decode().split(',')
    tf, g = t[0].strip('"').split('::')
    pos = tidx[tf] * G + gidx[g]
    mono &= pos > prev
    prev = pos
    bad += len(t) != 248 or any(t[c + 1] != cols[c][2][tf][gidx[g]] for c in cols)
print('40 random rows: positions increase: %s; rows with any mismatch in 4 sample columns: %d' % (mono, bad))

tail = rng(size - 2 ** 20, size - 1).split(b'\n')
last = tail[-2].decode().split(',')
print('ends with newline: %s; last row %s (expected "%s::%s"); last row values match: %s'
      % (tail[-1] == b'', last[0], tfs[-1], genes[-1],
         all(last[c + 1] == cols[c][2][tfs[-1]][G - 1] for c in cols)))

req = urllib.request.Request('https://granddb.s3.amazonaws.com/' + KEY, method='HEAD')
with urllib.request.urlopen(req, timeout=60) as r:
    print('anonymous HTTPS HEAD: %d, Content-Length %s' % (r.status, r.headers['Content-Length']))
