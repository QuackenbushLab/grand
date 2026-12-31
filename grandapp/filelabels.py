"""What a file of the database is, said the same way wherever the site shows it.

A label has four parts, always in this order: what the file is about, where the data come from, the
tool, and what the file holds, as in "Colon cancer · TCGA · PANDA · network (CSV)".  A part the
site has no word for is left out.  The files keep the names they have in the bucket: the label is
what the pages and the API call them.  The rule for naming a new file has the same four parts in
the same order; it is in src/builddbDf/README.md.

Two entries that would read the same (the two PUMA networks of a tissue, a cancer built with two
releases, data that were run twice) each get, after the tool, what tells them apart:
"PANDA (netZooM 0.1)".
"""
import time

SEPARATOR = ' \u00b7 '

# What the file behind each link of an entry holds.
HOLDS = {
    'network':    'network',
    'ppi':        'PPI prior',
    'expression': 'expression',
    'script':     'code to reproduce the network',
    'genotype':   'genotypes',
    'qbic':       'QBiC predictions',
    'eqtl':       'eQTLs',
    'ppiLink':    'source of the PPI prior',
    'expLink':    'source of the expression data',
}

# DRAGON takes two layers of expression and no PPI: its entry keeps the miRNA layer where the
# others keep the PPI, and the cell line page heads the two columns in these words.
HOLDS_FOR_TOOL = {
    'DRAGON': {'ppi': 'miRNA expression', 'ppiLink': 'source of the miRNA expression',
               'expression': 'gene expression', 'expLink': 'source of the gene expression'},
}

# An entry of single-sample networks links to the table of its samples, further down its page.
SAMPLES = 'single-sample networks, listed on this page'

# The file of all the samples of an entry has one row per edge and one column per sample.
ALL_SAMPLES = {'network': 'networks, one row per edge'}

# How a file is written, from the end of its name.
FORMATS = (
    ('.tar.gz', 'tar.gz'), ('.tgz', 'tar.gz'), ('.csv', 'CSV'), ('.tsv', 'TSV'), ('.txt', 'TXT'),
    ('.gct', 'GCT'), ('.vcf', 'VCF'), ('.h5', 'HDF5'), ('.rdata', 'RData'), ('.mat', 'MAT'),
    ('.ipynb', 'Jupyter notebook'), ('.nf', 'Nextflow workflow'), ('.m', 'MATLAB script'),
    ('.py', 'Python script'), ('.r', 'R script'),
)

NOTHING = ('', '-', 'NA', 'None')


def fileFormat(address):
    """'CSV' for an address that ends in .csv, and so on; '' when the ending says nothing."""
    name = str(address or '').split('#')[0].split('?')[0].lower()
    for ending, written in FORMATS:
        if name.endswith(ending):
            return written
    return ''


def joined(*parts):
    return SEPARATOR.join(part for part in (str(part or '').strip() for part in parts) if part not in NOTHING)


def regulator(entry):
    """'TF' or 'miRNA': the two tables of cancers and of tissues name the field differently."""
    return getattr(entry, 'regulator', None) or getattr(entry, 'reg', None) or ''


def subject(name, entry):
    """'Lung, male' for an entry about the men among the samples of the lung."""
    subset = str(getattr(entry, 'subset', '') or '').strip()
    return '%s, %s' % (name, subset) if subset else name


def entryParts(entry):
    """What an entry of the landing tables is about, where its data come from, and its tool."""
    table = type(entry).__name__
    if table == 'Tissuelanding':
        # Built from GTEx, but for the healthy lungs of the Lung Genomics Research Consortium.
        return subject(entry.tissue, entry), getattr(entry, 'dataset', '') or 'GTEx', entry.tool
    if table == 'Cancerlanding':
        return subject(entry.cancer, entry), entry.dataset, entry.tool
    if table == 'Celllanding':
        return ('All cell lines' if entry.cancer == 'All' else entry.cancer), entry.dataset, entry.tool
    if table == 'Druglanding':
        return entry.drug, 'Connectivity Map', entry.tool
    return '', '', ''


def namedPrior(entry):
    """'miRanda prior' for an entry whose prior the site names; '' where it only says "Motif"."""
    named = str(getattr(entry, 'motifDesc', '') or '').strip()
    return '' if named in NOTHING or named.lower().startswith('motif') else '%s prior' % named


def runOf(entry):
    """'run of August 2023' for networks of data that were run twice."""
    run = str(getattr(entry, 'run', '') or '').strip()
    return '' if run in NOTHING else 'run of %s' % run


def release(entry):
    return ' '.join(part for part in (str(entry.netzoo or '').strip(), str(entry.netzooRel or '').strip()) if part not in NOTHING)


def sampleCount(entry):
    samples = str(entry.samples or '').strip()
    return '' if samples in NOTHING else '%s samples' % samples


# What can tell apart two entries that would read the same, in the order it is tried.
TELLS = (namedPrior, runOf, release, sampleCount)


def distinguish(entries):
    """{pk: words} for the entries that would read the same as another one: the first of TELLS
    that differs for all of them.  Entries that nothing tells apart get no word."""
    alike = {}
    for entry in entries:
        alike.setdefault(entryParts(entry), []).append(entry)
    words = {}
    for group in alike.values():
        if len(group) > 1:
            for tell in TELLS:
                said = [tell(entry) for entry in group]
                if all(said) and len(set(said)) == len(said):
                    words.update((entry.pk, word) for entry, word in zip(group, said))
                    break
    return words


KEEP = 60    # seconds a table's words are kept before the table is read again
_apart = {}


def apart(entry):
    """What tells an entry apart from another entry of its table that would read the same; ''
    for most.  Reads the table of the entry (a few hundred rows at most) once a minute."""
    model = type(entry)
    if model.__name__ not in ('Tissuelanding', 'Cancerlanding', 'Celllanding'):
        return ''
    kept = _apart.get(model)
    if kept is None or time.monotonic() - kept[0] > KEEP:
        kept = _apart[model] = (time.monotonic(), distinguish(model.objects.all()))
    return kept[1].get(entry.pk, '')


def toolPart(tool, apart=''):
    return '%s (%s)' % (tool, apart) if apart else tool


def entryLabel(entry, apart=''):
    """'Colon cancer · TCGA · PANDA': the entry, without naming one of its files."""
    about, source, tool = entryParts(entry)
    return joined(about, source, toolPart(tool, apart))


def priorHeld(entry, link):
    """What the file of a regulation prior holds.  An entry with two of them says which is which."""
    holds = 'miRNA target prior' if regulator(entry) == 'miRNA' else 'motif prior'
    if str(getattr(entry, 'motif2', '') or '').strip() not in NOTHING:
        which = str(getattr(entry, 'motifDesc2' if link == 'motif2' else 'motifDesc', '') or '').strip()
        if which.lower().startswith('motif'):
            which = which[len('motif'):].strip()
        if which:
            holds = '%s, %s' % (holds, which)
    return holds


def fileLabel(entry, link, address=None, apart=''):
    """The label of what one link of an entry leads to.  `link` is the name of the field that holds
    the address; the address is given for a link the entry has no field for.  '' when the entry has
    no such file."""
    address = str((getattr(entry, link, '') if address is None else address) or '').strip()
    if address in NOTHING:
        return ''
    about, source, tool = entryParts(entry)
    if type(entry).__name__ == 'Druglanding':
        # One PPI, one prior, one expression table and one script serve every compound.
        about = 'Small-molecule drugs'
    if address.startswith('#'):
        holds = SAMPLES
    else:
        if link in ('motif', 'motif2'):
            holds = priorHeld(entry, link)
        else:
            holds = HOLDS_FOR_TOOL.get(entry.tool, {}).get(link) or HOLDS.get(link, 'network')
        written = '' if link in ('ppiLink', 'expLink') else fileFormat(address)
        if written:
            holds = '%s (%s)' % (holds, written)
    return joined(about, source, toolPart(tool, apart), holds)


def sampleLabel(sample, address, holds='network'):
    """The label of a file of one sample, as 'GSM358341 · network (CSV)', or, for the sample 'All',
    of the file of all the samples of an entry.  The page the link is on says the rest."""
    address = str(address or '').strip()
    if address in NOTHING or str(sample or '').strip() in NOTHING:
        return ''
    if sample == 'All':
        sample, holds = 'All samples', ALL_SAMPLES.get(holds, holds)
    written = fileFormat(address)
    return joined(sample, '%s (%s)' % (holds, written) if written else holds)
