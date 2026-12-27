"""Put the gene names of a network CSV back over the right columns.

Until December 2026, cancer/ColontcgaGEOSamples.py and the first two blocks of cancer/convertgbm.m
wrote each network with the gene names of the header sorted (np.unique in Python, unique in
MATLAB), while the values were in the gene order of the expression file. Values, layout and
regulator names were right, but part of the gene names stood over another gene's column.
On 2026-12-18 the header line of the published files was replaced as this script does it:
  cancer/colon_cancer/networks/panda/Colon_cancer_TCGA.csv
  cancer/colon_cancer/networks/lioness/Colon_cancer_sample_TCGA-*.csv   445 files
      3,628 of 12,817 names were over the wrong column
  cancer/colon_cancer/networks/panda/Colon_cancer_GEO.csv
  cancer/colon_cancer/networks/lioness/Colon_cancer_sample_GSM*.csv     1,193 files
      54 of 12,817 names
  cancer/glioblastoma_cancer/networks/panda/gbm_cancer_TCGA1.csv, gbm_cancer_TCGA2.csv
      31 of 10,701 names
Before a colon file was changed, its values under the renamed columns were compared with the
all-samples table of its data set (Colon_cancer_TCGA_AllSamples.csv, Colon_cancer_GEO_AllSamples.csv):
they had to equal the table's values for the new name. The two glioblastoma files were compared
with the motif and with a per-sample network. gbm_cancer_ggn.csv and the glioblastoma per-sample
files were right and were not changed.

The new header lists the same names in the row order of the expression file. It has the length
of the old one, and every other byte of the file stays as it is. The script refuses a file
whose header is not the sorted list of the expression file's genes, so it cannot be run twice
on the same file.

Usage: python3 fixGeneLabels.py OLD.csv EXPRESSION.txt NEW.csv
  EXPRESSION.txt  the expression file of the data set (tab or comma separated, genes in rows,
                  one header row), for example cancer_colon_expression_tcga.txt
"""
import shutil
import sys


def gene_order(expression):
    """Gene names of an expression file: the first field of every line after the header row."""
    with open(expression, 'rb') as f:
        f.readline()
        return [line.replace(b'\t', b',').split(b',', 1)[0].strip().strip(b'"') for line in f if line.strip()]


def relabel(src, expression, dst):
    order = gene_order(expression)
    if len(set(order)) != len(order):
        raise ValueError('%s lists a gene more than once' % expression)
    with open(src, 'rb') as f:
        header = f.readline()
        eol = b'\r\n' if header.endswith(b'\r\n') else b'\n'
        fields = header[:-len(eol)].split(b',')
        names = fields[1:]
        if names == order:
            raise ValueError('%s is already in the gene order of %s' % (src, expression))
        if names != sorted(order):
            raise ValueError('the header of %s is not the sorted list of the genes of %s' % (src, expression))
        new = fields[0] + b',' + b','.join(order) + eol
        assert len(new) == len(header)
        with open(dst, 'wb') as g:
            g.write(new)
            shutil.copyfileobj(f, g, 1 << 20)
    return len(order), sum(a != b for a, b in zip(names, order))


if __name__ == '__main__':
    ngene, moved = relabel(sys.argv[1], sys.argv[2], sys.argv[3])
    print('%s: %d gene names, %d moved to another column' % (sys.argv[3], ngene, moved))
