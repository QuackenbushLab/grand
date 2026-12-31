"""The gene targeting tables of the lung networks of men and of women -> the files of the Downloads page.

    python lungTargetingTables.py <set> <sex> <names.json> <the authors' table> <out dir>

A table gives the targeting of each gene in the network of each sample: the sum of the gene's edges
over the regulators ("indegree"). The authors made these from the networks, and convertLungNetworks.py
compares them with every network it writes. The numbers are left as the authors wrote them. Two
things change:

  - the first gene of the networks is left out, as in most of the authors' tables: netZooPy up to
    0.9.10 wrote the data of other genes over it (README.md says how);
  - GSE68465, August 2023: 23 genes had each other's names, because the scores are in the order of the
    networks (C1QA before C1orf105) and the names in the order R sorts them. Each row gets the name
    its gene has in the networks.

In the table of TCGA of February 2023 the sums leave out the first regulator (ALX1); in the three
others they are over all 997.

<names.json> is what `convertLungNetworks.py aggregate` writes: the genes in the order of the networks.
The files that were on the Downloads page before keep their names and their layout (R's write.table);
the others follow the rule of README.md.
"""
import json
import os
import re
import sys

FILES = {
    'gtex_2023_08': 'GTEx_lung_lioness_indegree_%s.txt',
    'tcga_2023_08': 'TCGA_lung_lioness_indegree_%s.txt',
    'tcga_2023_02': 'lung_adenocarcinoma_tcga_panda_lioness_2023_02_%s_gene_targeting.csv',
    'gse68465_2023_08': 'lung_adenocarcinoma_gse68465_panda_lioness_2023_08_%s_gene_targeting.csv',
}
BY_PLACE = ('gse68465_2023_08',)
LINE = re.compile(r'"([^"]*)" (.*)\n')


def table(name, sex, names_path, table_path, out):
    """Writes the table; returns its path, its genes, its samples, and the genes that got another name."""
    with open(names_path) as handle:
        genes = json.load(handle)['genes']
    path, renamed, listed, written = os.path.join(out, FILES[name] % sex), [], [], []
    commas = path.endswith('.csv')
    with open(table_path) as source, open(path, 'w') as target:
        samples = [sample.strip('"') for sample in source.readline().split()]
        target.write(','.join(['gene'] + samples) + '\n' if commas else ' '.join('"%s"' % sample for sample in samples) + '\n')
        for place, line in enumerate(source):
            gene, scores = LINE.fullmatch(line).groups()
            listed.append(gene)
            if scores.count(' ') != len(samples) - 1:
                raise ValueError('%s: line %d does not have %d scores' % (table_path, place + 2, len(samples)))
            if name in BY_PLACE and gene != genes[place]:
                renamed.append((gene, genes[place]))
                gene = genes[place]
            if gene == genes[0]:
                continue
            written.append(gene)
            target.write(','.join([gene] + scores.split(' ')) + '\n' if commas else '"%s" %s\n' % (gene, scores))
    if sorted(listed) not in (sorted(genes), sorted(genes[1:])) or sorted(written) != sorted(genes[1:]):
        raise ValueError('%s does not list the genes of the networks' % table_path)
    return path, len(written), len(samples), renamed


if __name__ == '__main__':
    path, genes, samples, renamed = table(*sys.argv[1:6])
    print('%s: %d genes by %d samples, %d bytes%s'
          % (path, genes, samples, os.path.getsize(path), '; other names: ' + ', '.join('%s was %s' % (new, old) for old, new in renamed) if renamed else ''))
