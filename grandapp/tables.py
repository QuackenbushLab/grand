"""Tables of numbers with named rows and columns, kept on disk in NumPy's own format.

Reading a network of 600 regulators by 20,000 genes from such a file takes a fraction of a second;
reading the same numbers from text takes several seconds.  A file is written under a temporary name
and renamed when it is complete, so a reader never meets half a file."""
import os
import tempfile

import numpy as np
import pandas as pd


def store(path, **arrays):
    """Write named arrays to `path`, all of them or nothing."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    handle, part = tempfile.mkstemp(dir=folder, suffix='.part')
    try:
        with os.fdopen(handle, 'wb') as out:
            np.savez(out, **arrays)
        os.replace(part, path)
    except BaseException:
        if os.path.exists(part):
            os.remove(part)
        raise


def names(values):
    """Names as an array of text that needs no pickling to be read back."""
    return np.array([str(value) for value in values], dtype=str)


def write(path, table, **notes):
    """Write `table` (a DataFrame of numbers) to `path`; `notes` are short texts kept with it.  A
    table of single-precision numbers stays one; any other is kept in double precision."""
    single = len(table.columns) > 0 and all(str(kind) == 'float32' for kind in table.dtypes)
    store(path,
          values=table.to_numpy(dtype='float32' if single else 'float64'),
          rows=names(table.index),
          columns=names(table.columns),
          rowname=np.array('' if table.index.name is None else str(table.index.name)),
          **{'note_' + key: np.array(str(value)) for key, value in notes.items()})


def note(path, key):
    """The note `key` written with the file at `path`; None when there is no such file or note."""
    try:
        with np.load(path, allow_pickle=False) as stored:
            return str(stored['note_' + key]) if 'note_' + key in stored.files else None
    except (OSError, ValueError):
        return None


def read(path):
    """The table at `path`, as pandas would have read it from a text file with the names in the first
    row and the first column."""
    with np.load(path, allow_pickle=False) as stored:
        table = pd.DataFrame(stored['values'],
                             index=pd.Index(stored['rows'].tolist()),
                             columns=pd.Index(stored['columns'].tolist()))
        table.index.name = str(stored['rowname']) or None
    return table
