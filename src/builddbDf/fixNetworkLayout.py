"""Move the values of a network CSV written with byrow = TRUE back into the right cells.

Until December 2026, tissues/buildTissueDf.r, cancer/glioblastoma.r, cancer/pancreas_cancer.r and
tissues/convertLionessRdata.r wrote each network with matrix(d, nrow = nReg, byrow = TRUE), where d
lists the edges with the regulator (TF or miRNA) changing fastest. The labels were right but
the values were in the wrong cells. On 2026-12-18 this script repaired the published files:
  tissues/networks/<Tissue>.csv                          38 PANDA networks
  tissues/networks/puma/<Tissue>_<prior>_PUMA.csv          76 PUMA networks
  tissues/networks/lioness/singleSample/Pancreas_tissue_sample_*.csv
  cancer/glioblastoma_cancer/networks/lioness/{GSM,TCGA}*.csv
  cancer/pancreas_cancer/networks/lioness/TCGA-*.csv
Each repaired file was checked against its prior (each row matches its own motif or miRNA
row) and, where the source was available, against the source values cell by cell.

Reading the file's values row by row gives d back; the right matrix is
    right[r, g] = d[g * nReg + r]
Labels stay as they are and the value text is kept exactly, so the repaired file has the
same values and the same size as the old one. Do not run it twice on the same file.

Usage: python3 fixNetworkLayout.py OLD.csv NEW.csv
"""
import sys
import numpy as np


def relayout(src, dst):
    with open(src, 'rb') as f:
        header = f.readline()
        eol = b'\r\n' if header.endswith(b'\r\n') else b'\n'
        labels, tokens = [], []
        ncol = None
        for line in f:
            line = line.rstrip(b'\r\n')
            if not line:
                continue
            label, rest = line.split(b',', 1)
            vals = rest.split(b',')
            if ncol is None:
                ncol = len(vals)
            elif len(vals) != ncol:
                raise ValueError('row %d has %d values, not %d' % (len(labels) + 1, len(vals), ncol))
            labels.append(label)
            tokens.extend(vals)
    if len(header.rstrip(b'\r\n').split(b',')) != ncol + 1:
        raise ValueError('header does not have %d columns' % (ncol + 1))
    nreg = len(labels)
    width = max(len(t) for t in tokens)
    d = np.array(tokens, dtype='S%d' % width)
    del tokens
    right = d.reshape(ncol, nreg).T  # right[r, g] = d[g * nreg + r]
    with open(dst, 'wb') as f:
        f.write(header)
        for r in range(nreg):
            f.write(labels[r] + b',' + b','.join(right[r].tolist()) + eol)
    return nreg, ncol


if __name__ == '__main__':
    nreg, ncol = relayout(sys.argv[1], sys.argv[2])
    print('%s: %d x %d' % (sys.argv[2], nreg, ncol))
