"""Builds grandapp/data/targeting_reference.npz, what the volcano plots of the targeting tabs
compare a network with.

Each set of networks that were built the same way (the GTEx tissues, the TCGA cancers of 2021, the
ten of 2024, the PUMA networks with TargetScan and those with miRanda) gives one reference: for
every gene and every regulator the networks have in common, the sum and the sum of squares of the
standardised targeting over the networks of the set, and the names of the networks themselves.  A
page needs no more than that to say how far one of them sits from the others, leaving itself out of
the comparison (grandapp/targeting.py).

It reads the networks from the bucket, one matrix at a time, so it takes a few hours and about a
gigabyte of memory per worker; the file it writes is around a megabyte.  Run it again when a network
of one of these sets is added or replaced:

    python src/builddbDf/targetingReference.py grandapp/data/targeting_reference.npz

The families and the keys here are the ones grandapp/targeting.py reads, so a change to one belongs
in the other as well.
"""
import collections
import io
import os
import sys
import time

import boto3
import numpy as np
import pandas as pd

BUCKET = 'granddb'
REGION = 'us-east-2'
WORKERS = 4

# Which sets of networks are compared with one another, and where their files are.
FAMILIES = {
    'gtex': lambda key: key.startswith('tissues/networks/') and '/' not in key[len('tissues/networks/'):],
    'tcga_2021': lambda key: key.startswith('cancer/aggnets/networks/panda_') and 'panda_tcga' not in key,
    'tcga_2024': lambda key: key.startswith('cancer/aggnets/networks/panda_tcga'),
    'puma_targetscan': lambda key: key.startswith('tissues/networks/puma/') and 'TargetScan' in key,
    'puma_miranda': lambda key: key.startswith('tissues/networks/puma/') and 'miRanda' in key,
}


def networks(client):
    """The object key of every aggregate network of a family, by family."""
    found = collections.defaultdict(list)
    pages = client.get_paginator('list_objects_v2')
    for page in pages.paginate(Bucket=BUCKET):
        for item in page.get('Contents', []):
            key = item['Key']
            if not key.endswith('.csv'):
                continue
            for family, belongs in FAMILIES.items():
                if belongs(key):
                    found[family].append(key)
    return {family: sorted(keys) for family, keys in found.items()}


def targeting(client, key):
    """The targeting of every gene and every regulator of one network: the sums of its edge weights
    down the columns and across the rows, standardised as the pages standardise them."""
    body = client.get_object(Bucket=BUCKET, Key=key)['Body'].read()
    matrix = pd.read_csv(io.BytesIO(body), index_col=0)
    values = matrix.to_numpy('float64')
    return (np.array(matrix.columns, dtype=str), standardised(values.sum(axis=0)),
            np.array(matrix.index, dtype=str), standardised(values.sum(axis=1)))


def standardised(sums):
    """Targeting as the tabs show it: the sums of the edge weights, centred and scaled."""
    sums = np.asarray(sums, dtype=float)
    spread = sums.std(ddof=0)
    return (sums - sums.mean()) / spread if spread else sums - sums.mean()


def plain(key):
    """An object key without the extension of its file, as the reference holds it."""
    for end in ('.csv', '.txt', '.h5'):
        if key.endswith(end):
            return key[:-len(end)]
    return key


def summed(client, keys, log):
    """The names, the sum and the sum of squares of the standardised targeting over a set of
    networks, for the genes and for the regulators they all have."""
    import concurrent.futures as futures
    held = {}
    started = time.time()
    with futures.ThreadPoolExecutor(WORKERS) as pool:
        for done, (key, found) in enumerate(zip(keys, pool.map(lambda k: targeting(client, k), keys))):
            held[key] = found
            print('%4d/%d  %-60s %5.0fs' % (done + 1, len(keys), key, time.time() - started), file=log)
            log.flush()
    both = {}
    for side, names, scores in (('gene', 0, 1), ('tf', 2, 3)):
        common = sorted(set.intersection(*[set(held[key][names].tolist()) for key in keys]))
        where = {name: i for i, name in enumerate(common)}
        total, squares = np.zeros(len(common)), np.zeros(len(common))
        for key in keys:
            kept = np.array([name in where for name in held[key][names].tolist()])
            at = np.array([where[name] for name in held[key][names][kept].tolist()])
            values = held[key][scores][kept]
            total[at] += values
            squares[at] += values ** 2
        both[side] = (np.array(common), total.astype(np.float32), squares.astype(np.float32))
    return both


def build(where, log=sys.stdout):
    client = boto3.client('s3', region_name=REGION)
    sets = networks(client)
    out = {}
    for family, keys in sorted(sets.items()):
        print('%s: %d networks' % (family, len(keys)), file=log)
        both = summed(client, keys, log)
        for side, (names, total, squares) in both.items():
            out['%s|%s|names' % (family, side)] = names
            out['%s|%s|sum' % (family, side)] = total
            out['%s|%s|square' % (family, side)] = squares
        out['%s|networks' % family] = np.array([plain(key) for key in keys])
    np.savez_compressed(where, **out)
    print('wrote %s (%.1f MB)' % (where, os.path.getsize(where) / 1e6), file=log)


if __name__ == '__main__':
    build(sys.argv[1] if len(sys.argv) > 1 else 'grandapp/data/targeting_reference.npz')
