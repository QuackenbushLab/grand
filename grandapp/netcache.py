"""Copies, on the server, of networks that live in the bucket.

Drawing a network downloaded it as text for every request, 50 to 470 MB, and comparing two
aggregate networks downloaded both.  The first request for a network now leaves a copy on the
server in NumPy's format (tables.py), and the next ones read that copy, after asking the bucket
whether its file is still the one the copy was made from.  A file that is replaced in the bucket
is downloaded again on its next use: the bucket stays the one place that says what a network is.

Kept this way: the networks the pages draw (fetchNetwork with keep=True in views.py: the network
pages of the database and "Network comparison"), the edges a motif file supports, and the mean
expression of the genes of an expression table.  The database links to some 18,700 network pages,
far more than there is room for: settings.GRAND_NETWORK_CACHE_GB bounds the room the copies take,
and the ones used longest ago go first.  The 64 networks of the comparison lists take about 10 GB
as copies."""
import os
import time

import numpy as np
import pandas as pd
from django.conf import settings

from . import tables


def on():
    """Whether the server keeps copies at all."""
    return bool(settings.GRAND_NETWORK_CACHE)


def version(answer):
    """What tells one state of a file in the bucket from the next, from the bucket's answer to a
    request for the file or for its description."""
    return '%s %s %s' % (answer['ETag'], answer['ContentLength'], answer['LastModified'].isoformat())


def read(key, version):
    """The copy of the network at `key`; None unless there is one made from this version."""
    return _read(key, version, tables.read)


def write(key, version, table):
    """Keep a copy of the network read from `key`.  Left out: a table a copy would not give back as
    it is.  tables.py keeps numbers of double precision, or of single precision when all are, the
    names of rows and columns as text, and the name of the first column."""
    kinds = set(str(kind) for kind in table.dtypes)
    if (on() and kinds in ({'float64'}, {'float32'}) and table.columns.name is None
            and all(isinstance(name, str) for name in table.index) and all(isinstance(name, str) for name in table.columns)):
        tables.write(_path(key), table, version=version)
        _trim()


class Support:
    """The edges a motif supports, kept so that a handful of edges is looked up in no time.

    A motif names millions of edges, and a drawing asks about a hundred of them.  Joining the two as
    tables of names took seconds and more than a gigabyte.  Here each edge of the motif is one whole
    number (the place of its regulator among the regulators, and of its gene among the genes), the
    numbers are sorted, and an edge of the drawing is found by bisection.  Where a motif names an
    edge twice, the first value counts."""

    def __init__(self, sources, targets, pairs, values):
        self.sources, self.targets, self.pairs, self.weights = sources, targets, pairs, values
        self._places = None

    @classmethod
    def of(cls, edges):
        """From a table of edges with the columns source, target and value."""
        sources, source_names = pd.factorize(edges['source'])
        targets, target_names = pd.factorize(edges['target'])
        named   = (sources >= 0) & (targets >= 0)
        pairs   = sources[named].astype('int64') * max(len(target_names), 1) + targets[named]
        values  = edges['value'].to_numpy(dtype='float64')[named]
        order   = np.argsort(pairs, kind='stable')
        pairs, values = pairs[order], values[order]
        first   = np.ones(len(pairs), dtype=bool)
        first[1:] = pairs[1:] != pairs[:-1]
        return cls(tables.names(source_names), tables.names(target_names), pairs[first], values[first])

    def __len__(self):
        return len(self.pairs)

    def values(self, sources, targets):
        """The motif's value for each edge asked for (source i to target i); NaN where it has none."""
        if self._places is None:
            self._places = ({name: place for place, name in enumerate(self.sources.tolist())},
                            {name: place for place, name in enumerate(self.targets.tolist())})
        source = np.array([self._places[0].get(str(name), -1) for name in sources], dtype='int64')
        target = np.array([self._places[1].get(str(name), -1) for name in targets], dtype='int64')
        found  = np.full(len(source), np.nan)
        if len(self.pairs):
            asked = source * max(len(self.targets), 1) + target
            at    = np.minimum(np.searchsorted(self.pairs, asked), len(self.pairs) - 1)
            hit   = (source >= 0) & (target >= 0) & (self.pairs[at] == asked)
            found[hit] = self.weights[at[hit]]
        return found


def readSupport(key, version):
    """The edges the motif file at `key` supports, as writeSupport kept them; None unless they were
    read from this version of the file."""
    def support(path):
        with np.load(path, allow_pickle=False) as stored:
            return Support(stored['sources'], stored['targets'], stored['pairs'], stored['values'])
    return _read(key + '#support', version, support)


def writeSupport(key, version, support):
    """Keep the edges (a Support) read from the motif file at `key`."""
    if on():
        tables.store(_path(key + '#support'), sources=support.sources, targets=support.targets, pairs=support.pairs,
                     values=support.weights, note_version=np.array(version))
        _trim()


def readMeans(key, part, version):
    """The row means of the table at `key` over one part of its columns, and the mean of all those
    values, as writeMeans kept them; None unless they were worked out from this version."""
    def means(path):
        with np.load(path, allow_pickle=False) as stored:
            return pd.Series(stored['values'], index=pd.Index(stored['rows'].tolist())), float(stored['overall'])
    return _read(key + '#means-' + part, version, means)


def writeMeans(key, part, version, rows, overall):
    """Keep the row means (a Series) and the overall mean worked out from the table at `key`."""
    if on():
        tables.store(_path(key + '#means-' + part), rows=tables.names(rows.index), values=rows.to_numpy(dtype='float64'),
                     overall=np.float64(overall), note_version=np.array(version))
        _trim()


def _path(key):
    return os.path.join(settings.GRAND_NETWORK_CACHE, key.replace('/', '__') + '.npz')


def _read(key, version, reader):
    if not on():
        return None
    path = _path(key)
    if tables.note(path, 'version') != version:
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
