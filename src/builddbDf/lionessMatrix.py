"""Sample networks that netZooPy wrote as bare matrices -> the compact files GRAND serves.

netZooPy's LIONESS (0.9.10, `save_fmt='txt'`) writes one text file per sample, `lioness.<sample>.txt`:
the regulators as rows and the genes as columns, numbers only. The names are in the aggregate PANDA
network of the same run (`tf gene motif force`, one line per edge, all the regulators of the first
gene, then all those of the second), which netZooPy writes in the same order as the matrix.

`convert` gives such a matrix its names and writes it as GRAND's other compact networks are written
(`cancer/<cancer>_cancer/lioness_tcga_<code>/*.h5`): pandas' fixed HDF5 layout under the key
`lioness`, regulators as rows, genes as columns, 4-byte numbers. `targeting` is the sum of each
column, the "indegree" of the publications, taken from the numbers as the file has them: comparing
it with a publication's table says that the file is that publication's network, of that sample,
with its genes in that order.

netZooPy up to 0.9.10, run with modeProcess='intersection', wrote what it was given for the genes it
left out (those missing from the regulation prior or from the expression) over the FIRST gene of the
network: over its expression and over its edges in the prior. The first gene of such a network says
nothing about that gene. Publications knew it: some of their tables leave out the first gene, and
with it the first regulator.

Used by convertLungNetworks.py. Needs numpy, pandas and PyTables.
"""
import numpy as np
import pandas as pd

KEY = 'lioness'


def names_of(panda_path, chunk=4000000):
    """The regulators and the genes of a run, in the order of its matrices, from its aggregate network.

    The order is read, never sorted: netZooPy keeps the genes as it met them (sorted in its union and
    intersection modes, in the order of the expression file otherwise). Every line is checked: each
    gene must carry the same regulators in the same order."""
    reader = pd.read_csv(panda_path, sep=' ', header=None, usecols=[0, 1], names=['tf', 'gene'],
                         dtype=str, keep_default_na=False, quoting=3, chunksize=chunk, engine='c')
    tfs, genes, lines, last, first_gene, complete = [], [], 0, None, None, False
    for part in reader:
        tf = np.char.strip(part['tf'].to_numpy(dtype=str), '"')
        gene = np.char.strip(part['gene'].to_numpy(dtype=str), '"')
        if first_gene is None:
            first_gene = gene[0]
        if not complete:                       # the regulators are those of the first gene
            own = gene == first_gene
            stop = len(gene) if own.all() else int(np.argmin(own))
            tfs.extend(tf[:stop].tolist())
            complete = stop < len(gene)
            if not complete:
                lines += len(gene)
                last = gene[-1]
                if not genes:
                    genes.append(first_gene)
                continue
        names = np.array(tfs)
        place = (lines + np.arange(len(gene))) % len(names)
        if not np.array_equal(tf, names[place]):
            raise ValueError('%s: the regulators do not repeat in the same order for every gene' % panda_path)
        new = np.empty(len(gene), dtype=bool)
        new[0] = gene[0] != last
        new[1:] = gene[1:] != gene[:-1]
        if (place[new] != 0).any():
            raise ValueError('%s: a gene does not have one line per regulator' % panda_path)
        if not genes and not new[0]:
            genes.append(first_gene)
        genes.extend(gene[new].tolist())
        lines += len(gene)
        last = gene[-1]
    if not genes:
        genes = [first_gene]
    if len(set(tfs)) != len(tfs) or len(set(genes)) != len(genes) or lines != len(tfs) * len(genes):
        raise ValueError('%s: %d lines for %d regulators and %d genes' % (panda_path, lines, len(tfs), len(genes)))
    return tfs, genes


def read_matrix(matrix_path, tfs, genes):
    """A sample's matrix as netZooPy wrote it, every number as written; it must be regulators by genes.
    numpy's reader gives each number back exactly and is the fastest of the exact ones."""
    values = np.loadtxt(matrix_path, dtype=np.float64, ndmin=2)
    if values.shape != (len(tfs), len(genes)):
        raise ValueError('%s holds %d x %d numbers, the run has %d regulators and %d genes'
                         % (matrix_path, values.shape[0], values.shape[1], len(tfs), len(genes)))
    if not np.isfinite(values).all():
        raise ValueError('%s holds numbers that are not finite' % matrix_path)
    return values


def targeting(values, left_out=0):
    """Sum over the regulators, one number per gene; without the first `left_out` regulators and genes."""
    return values[left_out:, left_out:].sum(axis=0)


def write_network(values, tfs, genes, out_path):
    """Write the compact file and read it back: what is served is what was converted."""
    frame = pd.DataFrame(values.astype(np.float32), index=tfs, columns=genes)
    frame.to_hdf(out_path, key=KEY, mode='w', format='fixed')
    back = pd.read_hdf(out_path, key=KEY)
    if list(back.index) != list(tfs) or list(back.columns) != list(genes):
        raise ValueError('%s does not give its names back' % out_path)
    if not np.array_equal(back.to_numpy(), frame.to_numpy()):
        raise ValueError('%s does not give its numbers back' % out_path)
    return frame


def convert(matrix_path, tfs, genes, out_path, expected=None, left_out=0, tolerance=1e-6):
    """One sample: matrix -> compact file. `expected` is what the publication's table gives for the
    sample: one array of targeting scores, in the order of the genes, for each column with the
    sample's name; `left_out` is how many regulators and genes the table leaves out at the start
    (0 or 1). The network's scores must be those of one of the columns (of the one column, for a
    sample the table names once), or nothing is written. The tables were made from numbers of seven
    digits or more, so a score may be off by a millionth of the sum of the sizes of its edges.
    Returns what the check found; `worst` is the largest difference of a score."""
    values = read_matrix(matrix_path, tfs, genes)
    report = {'regulators': len(tfs), 'genes': len(genes), 'checked': 0, 'worst': None, 'column': None}
    if expected is not None:
        if not expected:
            raise ValueError('%s: the table has no column for this sample' % matrix_path)
        scores, sizes = targeting(values, left_out), targeting(np.abs(values), left_out)
        gaps = []
        for wanted in expected:
            if len(wanted) != len(scores):
                raise ValueError('%s: %d scores in the table for %d genes' % (matrix_path, len(wanted), len(scores)))
            gaps.append(np.abs(scores - wanted))
        off = [float((gap / sizes).max()) for gap in gaps]
        best = int(np.argmin(off))
        report.update(checked=len(scores), worst=float(gaps[best].max()), column=best)
        if not off[best] <= tolerance:
            raise ValueError('%s: targeting scores differ from the table by up to %.3g (gene %s)'
                             % (matrix_path, report['worst'], genes[left_out + int((gaps[best] / sizes).argmax())]))
        if sum(1 for one in off if one <= tolerance) > 1:
            raise ValueError('%s: two columns of the table fit this network' % matrix_path)
    frame = write_network(values, tfs, genes, out_path)
    # what the 4-byte numbers cost: the largest change of an edge, and of a targeting score
    stored = frame.to_numpy().astype(np.float64)
    report['edge_rounding'] = float(np.abs(stored - values).max())
    report['score_rounding'] = float(np.abs(targeting(stored) - targeting(values)).max())
    return report


def read_table(table_path):
    """A table as R's write.table left it, genes by samples: a first line of sample names, one name
    shorter than the others, then one line per gene, NA where there is no value. Returns the names
    of the columns in order, the genes in order and the numbers. Names stay as they are written: a
    probe without a gene is called None in one of the tables, and pandas would read it as no name.
    A sample can be named twice: a table can name one sequenced twice once for each of its networks."""
    with open(table_path) as handle:
        samples = [name.strip('"') for name in handle.readline().split()]
    frame = pd.read_csv(table_path, sep=r'\s+', skiprows=1, header=None, quoting=0, float_precision='round_trip',
                        dtype={0: str}, keep_default_na=False,
                        na_values={column: ['NA'] for column in range(1, len(samples) + 1)})
    if frame.shape[1] != len(samples) + 1:
        raise ValueError('%s: %d names for %d columns' % (table_path, len(samples), frame.shape[1] - 1))
    return samples, frame[0].tolist(), frame.iloc[:, 1:].to_numpy(dtype=np.float64)
