"""Read a GEO LINCS .gctx without loading it: the matrix is stored contiguously as [sample, gene] float32."""
import h5py, numpy as np


def open_gctx(path):
    f = h5py.File(path, 'r')
    d = f['/0/DATA/0/matrix']
    off = d.id.get_offset()
    assert d.chunks is None and off is not None and d.dtype == np.dtype('<f4'), (d.chunks, off, d.dtype)
    mm = np.memmap(path, dtype='<f4', mode='r', offset=off, shape=d.shape)
    cid = np.array([x.decode().strip() for x in f['/0/META/COL/id'][:]])
    rid = np.array([x.decode().strip() for x in f['/0/META/ROW/id'][:]])
    assert mm.shape == (len(cid), len(rid))
    # the memory map must show the same numbers as the HDF5 library does
    probe = [0, len(cid) // 3, len(cid) - 1]
    assert all((np.asarray(mm[i]) == d[i]).all() for i in probe)
    return mm, cid, rid


def take(mm, cols):
    """Samples x genes for the given column numbers, returned in the order asked."""
    cols = np.asarray(cols)
    order = np.argsort(cols, kind='stable')
    out = np.empty((len(cols), mm.shape[1]), dtype=np.float64)
    out[order] = mm[cols[order]]
    return out


def layout(path):
    """(offset, shape) of the matrix, so that worker processes can map the file without reading the ids again."""
    with h5py.File(path, 'r') as f:
        d = f['/0/DATA/0/matrix']
        return d.id.get_offset(), d.shape


def memmap(path, off, shape):
    return np.memmap(path, dtype='<f4', mode='r', offset=off, shape=shape)
