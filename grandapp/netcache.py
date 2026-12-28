"""Copies, on the server, of networks that live in the bucket.

Comparing two aggregate networks downloaded both as text for every request, 170 to 350 MB each.
The first request for such a network now leaves a copy on the server in NumPy's format (tables.py),
and the next ones read that copy, after asking the bucket whether its file is still the one the
copy was made from.  A file that is replaced in the bucket is downloaded again on its next use: the
bucket stays the one place that says what a network is.

Kept this way: the aggregate networks, which are the CSV files directly under tissues/networks/ and
cancer/aggnets/networks/ (74 files in December 2026, about 11 GB as copies once all of them have
been used; the comparison lists name 64 of them), and the edges a motif file supports.
settings.GRAND_NETWORK_CACHE_GB bounds the room the copies take: the ones used longest ago go
first."""
import os
import re
import time

import numpy as np
import pandas as pd
from django.conf import settings

from . import tables

KEPT = re.compile(r'^(tissues/networks|cancer/aggnets/networks)/[^/]+\.csv$')


def keeps(key):
    """Whether the network at this key of the bucket is one the server keeps a copy of."""
    return bool(settings.GRAND_NETWORK_CACHE) and KEPT.match(key) is not None


def version(answer):
    """What tells one state of a file in the bucket from the next, from the bucket's answer to a
    request for the file or for its description."""
    return '%s %s %s' % (answer['ETag'], answer['ContentLength'], answer['LastModified'].isoformat())


def read(key, version):
    """The copy of the network at `key`; None unless there is one made from this version."""
    return _read(key, version, tables.read)


def write(key, version, table):
    """Keep a copy of the network read from `key`.  Tables that are not all numbers are left out."""
    if all(str(kind) == 'float64' for kind in table.dtypes):
        tables.write(_path(key), table, version=version)
        _trim()


def readEdges(key, version):
    """The copy of the edges read from `key` (source, target, value); None unless there is one made
    from this version."""
    def edges(path):
        with np.load(path, allow_pickle=False) as stored:
            return pd.DataFrame({'source': stored['source'].tolist(), 'target': stored['target'].tolist(),
                                 'value': stored['value']})
    return _read(key, version, edges)


def writeEdges(key, version, edges):
    """Keep a copy of edges (source, target, value) read from `key`."""
    tables.store(_path(key), source=tables.names(edges['source']), target=tables.names(edges['target']),
                 value=edges['value'].to_numpy(dtype='float64'), note_version=np.array(version))
    _trim()


def _path(key):
    return os.path.join(settings.GRAND_NETWORK_CACHE, key.replace('/', '__') + '.npz')


def _read(key, version, reader):
    path = _path(key)
    if not settings.GRAND_NETWORK_CACHE or tables.note(path, 'version') != version:
        return None
    try:
        found = reader(path)
        os.utime(path)          # when the copy was last used, for _trim
    except (OSError, ValueError, KeyError):
        return None             # a copy that cannot be read is made again
    return found


def _trim():
    """Remove the copies used longest ago while they take more room together than allowed, and what
    a write that never finished left behind.  Another request may be doing the same at this moment,
    so a file may be gone before its turn comes."""
    room, copies = settings.GRAND_NETWORK_CACHE_GB * 1e9, []
    for entry in os.scandir(settings.GRAND_NETWORK_CACHE):
        try:
            if entry.name.endswith('.npz'):
                copies.append((entry.stat().st_mtime, entry.stat().st_size, entry.path))
            elif entry.name.endswith('.part') and time.time() - entry.stat().st_mtime > 3600:
                os.remove(entry.path)
        except FileNotFoundError:
            pass
    for used, size, path in sorted(copies, reverse=True):       # the one used last comes first
        room -= size
        if settings.GRAND_NETWORK_CACHE_GB and room < 0:
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
