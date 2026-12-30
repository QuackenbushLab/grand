"""The lung networks of two publications -> the files GRAND serves.

Saha et al., Biology of Sex Differences 2024 (doi 10.1186/s13293-024-00634-y) and Saha et al., npj
Aging 2025 (doi 10.1038/s41514-025-00247-8) built PANDA and LIONESS networks with netZooPy 0.9.10,
separately for men and for women, on healthy lung (GTEx; LGRC, GEO GSE47460) and on lung
adenocarcinoma (TCGA; GEO GSE68465; the East Asian cohort GIS031). Three of the data sets were run
twice: the second run is the one of both publications; the first is the one of the survival
analysis of the second publication, and the only one with the normal tissue next to the tumors.
reproduceLungNetworks.py says how they were run and computes them again. The FIRST GENE of every
one of these networks is not to be used: lionessMatrix.py says why.

What the authors kept, for each data set, run and sex:

    <...>_panda_<sex>.txt        the aggregate PANDA network, one line per edge: tf gene motif force
    lioness.<sample>.txt         one LIONESS network per sample: regulators by genes, numbers only
    a table of targeting scores  genes by samples, the sum of each gene's column in each network

and what this script writes (names by the rule of README.md, "Naming a new file"):

    <stem>_<sample>_network.h5           the network of a sample, as GRAND's other compact networks
    <aggregate stem>_<sex>_network.csv   the aggregate network, regulators by genes
    <aggregate stem>_<sex>_motif.tsv     the edges of the regulation prior of that network, except for
                                         GTEx and TCGA: their prior is a file GRAND already serves
    <data stem>_expression.csv           the expression the networks were computed from, the men first

    python convertLungNetworks.py sets
    python convertLungNetworks.py aggregate  <set> <sex> <panda.txt> <out dir> [GRAND's prior file, for GTEx and TCGA]
    python convertLungNetworks.py expression <set> <the men's table> <the women's table> <out dir>
    python convertLungNetworks.py sample     <set> <sex> <names.json> <targeting table or -> <lioness.<sample>.txt> <out dir>
    python convertLungNetworks.py job        <job.tsv> <work dir> <results.tsv> [processes]

`aggregate` also writes <out dir>/<set>_<sex>_names.json, the regulators and the genes in the
order of the run, which `sample` needs, and stops when the prior in a GTEx or TCGA network is not
that of GRAND's file. `expression` also writes <set>_expression_samples.json, the samples in the
order of the columns of its table. `sample` refuses a network whose targeting scores are not those
of the publication's table. `job` does many samples at once on a machine that holds no
credentials: each line of job.tsv gives a network to fetch and where to send the result, as paths
or as https addresses made for that one file.

Needs numpy, pandas and PyTables (the versions of the site's requirements.txt).
"""
import hashlib
import http.client
import json
import multiprocessing
import os
import re
import shutil
import sys
import urllib.parse
import urllib.request

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lionessMatrix

# The files the runs were given and GRAND already served: the regulation prior by Ensembl id (the
# women's gives the genes of the Y chromosome no edge) and the interactions between regulators.
PRIOR = {'male': 'tissues/motif/MotifPriorGencode_p5.txt',
         'female': 'tissues/motif/MotifPriorGencode_p5_female_PARonX.txt'}
PPI = 'tissues/ppi/ppi_Gencode_p5.txt'

# One entry per data set and run. `page` is the page of the site that lists it; `run` tells apart
# the two runs of a data set (the month the run was started) and is empty where there is one.
# `prior`: PRIOR where the run was given these files. The other runs were given a version of them with
# gene symbols that the authors did not keep: what a network used of it is in its aggregate network.
# `table`: how the publication's table of targeting scores was made, see `expected`.
SETS = {
    'gtex_2023_08':     {'page': 'tissues/Lung_tissue', 'subject': 'lung', 'source': 'gtex', 'run': '2023_08',
                         'folder': 'tissues/networks/lung_gtex_panda_lioness_2023_08/',
                         'prior': PRIOR, 'table': 'all'},
    'gtex_2023_02':     {'page': 'tissues/Lung_tissue', 'subject': 'lung', 'source': 'gtex', 'run': '2023_02',
                         'folder': 'tissues/networks/lung_gtex_panda_lioness_2023_02/',
                         'prior': PRIOR, 'table': 'without the first'},
    'lgrc':             {'page': 'tissues/Lung_tissue', 'subject': 'lung', 'source': 'lgrc', 'run': '',
                         'folder': 'tissues/networks/lung_lgrc_panda_lioness/',
                         'prior': None, 'table': 'without the first'},
    'tcga_2023_08':     {'page': 'cancers/LUAD_cancer', 'subject': 'lung_adenocarcinoma', 'source': 'tcga', 'run': '2023_08',
                         'folder': 'cancer/lung_cancer/lung_adenocarcinoma_tcga_panda_lioness_2023_08/',
                         'prior': PRIOR, 'table': 'all'},
    'tcga_2023_02':     {'page': 'cancers/LUAD_cancer', 'subject': 'lung_adenocarcinoma', 'source': 'tcga', 'run': '2023_02',
                         'folder': 'cancer/lung_cancer/lung_adenocarcinoma_tcga_panda_lioness_2023_02/',
                         'prior': PRIOR, 'table': 'without the first'},
    'gse68465_2023_08': {'page': 'cancers/LUAD_cancer', 'subject': 'lung_adenocarcinoma', 'source': 'gse68465', 'run': '2023_08',
                         'folder': 'cancer/lung_cancer/lung_adenocarcinoma_gse68465_panda_lioness_2023_08/',
                         'prior': None, 'table': 'by place'},
    'gse68465_2023_01': {'page': 'cancers/LUAD_cancer', 'subject': 'lung_adenocarcinoma', 'source': 'gse68465', 'run': '2023_01',
                         'folder': 'cancer/lung_cancer/lung_adenocarcinoma_gse68465_panda_lioness_2023_01/',
                         'prior': None, 'table': 'without the first'},
    'gis031':           {'page': 'cancers/LUAD_cancer', 'subject': 'lung_adenocarcinoma', 'source': 'gis031', 'run': '',
                         'folder': 'cancer/lung_cancer/lung_adenocarcinoma_gis031_panda_lioness/',
                         'prior': None, 'table': 'without the first'},
}
SEXES = ('male', 'female')
SAMPLE_FILE = re.compile(r'lioness\.(.+)\.txt$')


def stem(name, tool):
    """lung_gtex_panda_lioness_2023_08: what the files of a set are about, their source, the tool,
    and the run where a data set has two."""
    entry = SETS[name]
    return '_'.join(part for part in (entry['subject'], entry['source'], tool, entry['run']) if part)


def sampleFile(name, sample):
    return '%s_%s_network.h5' % (stem(name, 'panda_lioness'), sample)


def aggregateFile(name, sex, holds, ending):
    return '%s_%s_%s.%s' % (stem(name, 'panda'), sex, holds, ending)


def expressionFile(name):
    return '%s_expression.csv' % stem(name, '')


def sampleNames(written):
    """What GRAND calls each sample of a set, from the names the run wrote ({written: served}).

    recount3 ends the name of a GTEx sample with the number of its sequencing run (GTEX-...-5GICA.1).
    The publications' tables leave that number out, and so do the names here, except for a sample
    sequenced twice, whose two networks could not be told apart without it."""
    bare = {name: re.sub(r'\.\d+$', '', name) for name in written}
    times = {}
    for name in bare.values():
        times[name] = times.get(name, 0) + 1
    return {name: (short if times[short] == 1 else name) for name, short in bare.items()}


def expected(name, table, written, genes):
    """What the publication's table (lionessMatrix.read_table) gives for a sample, for
    lionessMatrix.convert: an array of scores in the order of the genes of the run for each column
    with its name, and how many regulators and genes the table leaves out at the start.

    The tables name a GTEx sample as its file or without the number of its sequencing run. They were
    made in three ways:
        all                 the sum over every regulator, for every gene;
        without the first   the first regulator and the first gene left out;
        by place            every regulator and every gene, but the names of 23 genes are in the
                            order R sorts them (C1orf105 before C1QA) and the scores in the order of
                            the networks (C1QA first): the scores are taken by their place."""
    samples, listed, numbers = table
    how = SETS[name]['table']
    left_out = 1 if how == 'without the first' else 0
    wanted = genes[left_out:]
    if len(listed) != len(wanted) or set(listed) != set(wanted):
        raise ValueError('the table of %s has %d genes, %d of them in the networks, for %d genes'
                         % (name, len(listed), len(set(listed) & set(wanted)), len(wanted)))
    places = np.arange(len(listed))
    if how != 'by place':
        at = {gene: place for place, gene in enumerate(listed)}
        places = np.array([at[gene] for gene in wanted])
    columns = [column for column, sample in enumerate(samples) if sample in (written, written.split('.')[0])]
    return [numbers[places, column] for column in columns], left_out


def priorUsed(prior_path, tfs, genes):
    """The regulation prior netZooPy 0.9.10 makes of a file in its intersection mode, regulators by
    genes: what the file says of the genes that are not in the network ends up on the first gene."""
    listed = pd.read_csv(prior_path, sep='\t', header=None, names=['tf', 'gene', 'value'],
                         dtype={'tf': str, 'gene': str}, keep_default_na=False)
    rows = listed['tf'].map({tf: place for place, tf in enumerate(tfs)}).fillna(0).astype(int)
    columns = listed['gene'].map({gene: place for place, gene in enumerate(genes)}).fillna(0).astype(int)
    used = np.zeros((len(tfs), len(genes)))
    used[rows.to_numpy(), columns.to_numpy()] = listed['value'].to_numpy()
    return used


def aggregate(name, sex, panda_path, out, prior_path=None):
    """The aggregate network of one sex of a set: its matrix, its names, and its regulation prior,
    which must be that of `prior_path` for a run that was given a prior file of GRAND. For the others
    the prior is written from the network, the men's first: the women's file names the pairs of the
    men's, with 0 where the women have no edge (the genes and the regulators of the Y chromosome),
    as GRAND's prior file for women does. A run given a file that left them out would not have these
    genes and regulators in its network."""
    if (SETS[name]['prior'] is None) != (prior_path is None):
        raise ValueError('%s: %s' % (name, 'its prior is read from the network' if prior_path else 'needs the prior file of GRAND, ' + SETS[name]['prior'][sex]))
    tfs, genes = lionessMatrix.names_of(panda_path)
    numbers = pd.read_csv(panda_path, sep=' ', header=None, usecols=[2, 3], names=['motif', 'force'],
                          dtype=np.float64, engine='c', float_precision='round_trip')
    # one line per edge, all the regulators of the first gene, then all those of the second
    force = numbers['force'].to_numpy().reshape(len(genes), len(tfs)).T
    motif = numbers['motif'].to_numpy().reshape(len(genes), len(tfs)).T
    if not np.isfinite(force).all():
        raise ValueError('%s holds numbers that are not finite' % panda_path)
    network = os.path.join(out, aggregateFile(name, sex, 'network', 'csv'))
    frame = pd.DataFrame(force, index=pd.Index(tfs, name='tf'), columns=genes)
    frame.to_csv(network)
    back = pd.read_csv(network, index_col=0, float_precision='round_trip')
    if list(back.index) != tfs or list(back.columns) != genes or not np.array_equal(back.to_numpy(), force):
        raise ValueError('%s does not give the network back' % network)
    if prior_path is None:
        # regulator, gene, value
        prior, listed = os.path.join(out, aggregateFile(name, sex, 'motif', 'tsv')), motif != 0
        if sex == 'female':
            men = pd.read_csv(os.path.join(out, aggregateFile(name, 'male', 'motif', 'tsv')), sep='\t', header=None,
                              names=['tf', 'gene', 'value'], dtype={'tf': str, 'gene': str}, keep_default_na=False)
            listed[pd.Index(tfs).get_indexer(men['tf']), pd.Index(genes).get_indexer(men['gene'])] = True
        if not (listed.any(axis=0).all() and listed.any(axis=1).all()):
            raise ValueError('%s: %d genes and %d regulators would be missing from its prior file'
                             % (panda_path, (~listed.any(axis=0)).sum(), (~listed.any(axis=1)).sum()))
        rows, columns = np.nonzero(listed)
        pd.DataFrame({'tf': np.array(tfs)[rows], 'gene': np.array(genes)[columns], 'value': motif[rows, columns]}
                     ).to_csv(prior, sep='\t', header=False, index=False)
    else:
        prior = None
        if not np.array_equal(priorUsed(prior_path, tfs, genes), motif):
            raise ValueError('the prior of %s is not that of %s' % (panda_path, prior_path))
    with open(os.path.join(out, '%s_%s_names.json' % (name, sex)), 'w') as handle:
        json.dump({'tfs': tfs, 'genes': genes}, handle)
    return {'network': network, 'motif': prior, 'regulators': len(tfs), 'genes': len(genes),
            'prior_edges': int((motif != 0).sum()), 'prior_pairs': int(len(rows)) if prior else None,
            'first_gene': genes[0], 'first_gene_prior_edges': int((motif[:, 0] != 0).sum())}


def _expressionTable(table_path):
    """An expression table of the authors, NA where the run was given no value: genes by samples."""
    samples, genes, numbers = lionessMatrix.read_table(table_path)
    if len(set(samples)) != len(samples):
        raise ValueError('%s names a sample twice' % table_path)
    return pd.DataFrame(numbers, index=pd.Index(genes, name='gene'), columns=samples)


def expression(name, male_path, female_path, out):
    """The expression the networks of a set were computed from, as one table with commas: the
    genes by the samples, the men first, each sample under the name its network is served under.
    Every gene of the authors' tables is there, in their order, also those that are not in the
    networks: the first gene of the networks has the expression of the last of these. The runs were
    given no value for the genes of the Y chromosome in women (LGRC, GTEx, TCGA, GSE68465): empty."""
    men, women = _expressionTable(male_path), _expressionTable(female_path)
    if list(men.index) != list(women.index):
        raise ValueError('the tables of the men and of the women of %s do not list the same genes' % name)
    frame = pd.concat([men, women], axis=1)
    written = list(frame.columns)
    if len(set(written)) != len(written):
        raise ValueError('a sample of %s is among the men and among the women' % name)
    served = sampleNames(written)
    frame.columns = [served[sample] for sample in written]
    path = os.path.join(out, expressionFile(name))
    frame.to_csv(path)
    back = pd.read_csv(path, float_precision='round_trip', dtype={'gene': str}, keep_default_na=False,
                       na_values={sample: [''] for sample in frame.columns})
    if (list(back['gene']) != list(frame.index) or list(back.columns[1:]) != list(frame.columns)
            or not np.array_equal(back.iloc[:, 1:].to_numpy(dtype=np.float64), frame.to_numpy(), equal_nan=True)):
        raise ValueError('%s does not give the table back' % path)
    with open(os.path.join(out, '%s_expression_samples.json' % name), 'w') as handle:
        json.dump(list(frame.columns), handle)
    return {'expression': path, 'genes': frame.shape[0], 'men': men.shape[1], 'women': women.shape[1],
            'empty': int(frame.isna().to_numpy().sum()), 'named_twice': int(frame.index.duplicated().sum()),
            'written': written, 'samples': list(frame.columns)}


def sample(name, sex, names, table, matrix_path, out, served=None):
    """One sample network. `names` is what `aggregate` wrote for the set and sex; `table` is the
    publication's table of targeting scores, read by lionessMatrix.read_table, or None."""
    written = SAMPLE_FILE.search(os.path.basename(matrix_path)).group(1)
    served = served or sampleNames([written])[written]
    path = os.path.join(out, sampleFile(name, served))
    scores, left_out = (None, 0) if table is None else expected(name, table, written, names['genes'])
    report = lionessMatrix.convert(matrix_path, names['tfs'], names['genes'], path, expected=scores, left_out=left_out)
    report.update(set=name, sex=sex, written=written, sample=served, file=os.path.basename(path),
                  bytes=os.path.getsize(path))
    return report


# ---------------------------------------------------------------------------------------------
# Many samples, on a machine without credentials

def fetch(source, path):
    """A file from a path or from an https address made for it."""
    if not source.startswith('https://'):
        shutil.copyfile(source, path)
        return
    with urllib.request.urlopen(source, timeout=600) as answer, open(path, 'wb') as handle:
        shutil.copyfileobj(answer, handle, 8 * 1024 * 1024)


def md5(path):
    digest = hashlib.md5()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def send(path, destination):
    """A file to a folder or to an https address made for one upload of it; the store must answer
    with the MD5 of what was sent."""
    if not destination.startswith('https://'):
        os.makedirs(destination, exist_ok=True)
        shutil.copyfile(path, os.path.join(destination, os.path.basename(path)))
        return md5(path)
    address = urllib.parse.urlsplit(destination)
    link = http.client.HTTPSConnection(address.netloc, timeout=600)
    try:
        with open(path, 'rb') as handle:
            link.request('PUT', address.path + '?' + address.query, body=handle,
                         headers={'Content-Type': 'binary/octet-stream', 'Content-Length': str(os.path.getsize(path))})
            answer = link.getresponse()
            answer.read()
    finally:
        link.close()
    sent = md5(path)
    if answer.status != 200 or (answer.getheader('ETag') or '').strip('"') != sent:
        raise IOError('upload of %s answered %s' % (os.path.basename(path), answer.status))
    return sent


_tables, _names = {}, {}


def _one(line):
    """One line of a job: set, sex, the name the sample is served under, where its matrix is,
    where the result goes, the names file and the table (or -). Never raises: the answer says."""
    name, sex, served, source, destination, names_path, table_path, work = line
    written = None
    try:
        if names_path not in _names:
            with open(names_path) as handle:
                _names[names_path] = json.load(handle)
        if table_path != '-' and table_path not in _tables:
            _tables[table_path] = lionessMatrix.read_table(table_path)
        written = SAMPLE_FILE.search(urllib.parse.urlsplit(source).path if source.startswith('https://') else source).group(1)
        folder = os.path.join(work, '%s_%s_%d' % (name, sex, os.getpid()))
        os.makedirs(folder, exist_ok=True)
        matrix = os.path.join(folder, 'lioness.%s.txt' % urllib.parse.unquote(written))
        fetch(source, matrix)
        report = sample(name, sex, _names[names_path], _tables.get(table_path), matrix, folder, served=served)
        os.remove(matrix)
        made = os.path.join(folder, report['file'])
        report['md5'] = send(made, destination)
        os.remove(made)
        report['done'] = 'ok'
    except Exception as problem:                      # the line of the next sample must still run
        report = {'set': name, 'sex': sex, 'written': written, 'sample': served, 'done': '%s: %s' % (type(problem).__name__, str(problem)[:300])}
    return report


COLUMNS = ('set', 'sex', 'sample', 'written', 'file', 'bytes', 'md5', 'regulators', 'genes', 'checked', 'worst',
           'column', 'edge_rounding', 'score_rounding', 'done')


def job(job_path, work, results_path, processes=4):
    """Every line of a job not yet answered 'ok' in the results. Run it again after a failure: the
    samples already done are skipped."""
    done = set()
    if os.path.exists(results_path):
        with open(results_path) as handle:
            for row in handle:
                cells = row.rstrip('\n').split('\t')
                if cells[-1] == 'ok':
                    done.add((cells[0], cells[2]))
    with open(job_path) as handle:
        lines = [tuple(row.rstrip('\n').split('\t')) + (work,) for row in handle if row.strip()]
    todo = [line for line in lines if (line[0], line[2]) not in done]
    print('%d samples, %d already done' % (len(lines), len(lines) - len(todo)), flush=True)
    failed = 0
    with open(results_path, 'a') as results, multiprocessing.Pool(processes) as pool:
        for count, report in enumerate(pool.imap_unordered(_one, todo), 1):
            results.write('\t'.join(str(report.get(column, '')) for column in COLUMNS) + '\n')
            results.flush()
            failed += report['done'] != 'ok'
            if count % 25 == 0 or count == len(todo):
                print('%d of %d, %d failed' % (count, len(todo), failed), flush=True)
    return failed


if __name__ == '__main__':
    what = sys.argv[1]
    if what == 'sets':
        for key, entry in SETS.items():
            print('%-18s %-20s s3://granddb/%s%s' % (key, entry['page'], entry['folder'], sampleFile(key, '<sample>')))
    elif what == 'aggregate':
        print(aggregate(*sys.argv[2:7]))
    elif what == 'expression':
        made = expression(*sys.argv[2:6])
        print(made['expression'], made['genes'], 'genes', made['men'], 'men', made['women'], 'women', made['empty'], 'values left empty')
    elif what == 'sample':
        with open(sys.argv[4]) as handle:
            names = json.load(handle)
        table = None if sys.argv[5] == '-' else lionessMatrix.read_table(sys.argv[5])
        print(sample(sys.argv[2], sys.argv[3], names, table, sys.argv[6], sys.argv[7]))
    elif what == 'job':
        sys.exit(1 if job(sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5]) if len(sys.argv) > 5 else 4) else 0)
    else:
        sys.exit(__doc__)
