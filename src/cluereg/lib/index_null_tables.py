"""Line index of CLUEreg's null tables, so that a query reads only the rows it needs.

    python src/cluereg/lib/index_null_tables.py [data directory]        (default: data)

The four null tables (data/resDfGene.csv, resDfGeneTau.csv, resDfTF.csv, resDfTFTau.csv) hold one row
per compound, 3 to 6 GB each, and a query needs about a hundred rows of each.  For every table this writes
<table>.lines.npz next to it: the byte offset at which each line starts (and the end of the file), with the
size and modification time of the table it was made from.  loadPvals in grandapp/views.py reads the rows
it needs through it, and reads the whole table, as before, when the index is missing or the table has
changed since.

For the two p-value tables it also writes <table>.values.npy, the same numbers as a float64 array in the
same row order.  The false discovery rate needs the p-value of every compound, not only of the hundred a
query shows, and reading them out of the array takes milliseconds where parsing the table takes a minute.
The rows are sorted, so allPvals in grandapp/views.py binary-searches them.

Run this again whenever a null table is replaced.
"""
import os
import sys

import numpy as np
import pandas as pd

TABLES = ('resDfGene', 'resDfGeneTau', 'resDfTF', 'resDfTFTau')
# The tables a query needs in full, to correct for multiple testing over every compound.
VALUE_TABLES = ('resDfGene', 'resDfTF')


def line_offsets(path, chunk=1 << 26):
    """Offsets of the starts of all lines of path, followed by the file's size."""
    starts, pos = [np.zeros(1, dtype=np.int64)], 0
    with open(path, 'rb') as f:
        while True:
            block = f.read(chunk)
            if not block:
                break
            newlines = np.flatnonzero(np.frombuffer(block, dtype=np.uint8) == 10)
            starts.append(newlines.astype(np.int64) + pos + 1)
            pos += len(block)
    offsets = np.concatenate(starts)
    if offsets[-1] != pos:                    # the last line has no newline
        offsets = np.append(offsets, pos)
    return offsets


def write_values(path, nrows, chunk=512):
    """path's numbers as a float64 array in <path>.values.npy, in the table's own row order."""
    out, tmp = None, path + '.values.tmp.npy'
    first = True
    for part in pd.read_csv(path, index_col=0, chunksize=chunk):
        if first:
            out = np.lib.format.open_memmap(tmp, mode='w+', dtype=np.float64, shape=(nrows, part.shape[1]))
            at, first = 0, False
        out[at:at + len(part)] = part.values
        at += len(part)
    if out is None or at != nrows:
        sys.exit('%s: read %d rows, expected %d' % (path, 0 if out is None else at, nrows))
    out.flush()
    del out
    os.replace(tmp, path + '.values.npy')
    print('%s: %d x %d values -> %s.values.npy' % (path, nrows, part.shape[1], path))


def main(folder):
    for name in TABLES:
        path = os.path.join(folder, name + '.csv')
        if not os.path.exists(path):
            print('%s: not found, skipped' % path)
            continue
        before = os.stat(path)
        offsets = line_offsets(path)
        after = os.stat(path)
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns) or offsets[-1] != after.st_size:
            sys.exit('%s changed while it was being read; run this again' % path)
        if name in VALUE_TABLES:
            write_values(path, len(offsets) - 2)
        tmp = path + '.lines.tmp.npz'
        np.savez(tmp, offsets=offsets, size=np.int64(after.st_size), mtime_ns=np.int64(after.st_mtime_ns))
        os.replace(tmp, path + '.lines.npz')
        print('%s: %d lines, %d bytes -> %s.lines.npz' % (path, len(offsets) - 1, after.st_size, path))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
