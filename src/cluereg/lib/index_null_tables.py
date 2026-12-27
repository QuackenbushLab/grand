"""Line index of CLUEreg's null tables, so that a query reads only the rows it needs.

    python src/cluereg/lib/index_null_tables.py [data directory]        (default: data)

The four null tables (data/resDfGene.csv, resDfGeneTau.csv, resDfTF.csv, resDfTFTau.csv) hold one row
per compound, 3 to 6 GB each, and a query needs about a hundred rows of each.  For every table this writes
<table>.lines.npz next to it: the byte offset at which each line starts (and the end of the file), with the
size and modification time of the table it was made from.  loadPvals in grandapp/views.py reads the rows
it needs through it, and reads the whole table, as before, when the index is missing or the table has
changed since.  Run it again whenever a null table is replaced.
"""
import os
import sys

import numpy as np

TABLES = ('resDfGene', 'resDfGeneTau', 'resDfTF', 'resDfTFTau')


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
        tmp = path + '.lines.tmp.npz'
        np.savez(tmp, offsets=offsets, size=np.int64(after.st_size), mtime_ns=np.int64(after.st_mtime_ns))
        os.replace(tmp, path + '.lines.npz')
        print('%s: %d lines, %d bytes -> %s.lines.npz' % (path, len(offsets) - 1, after.st_size, path))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
