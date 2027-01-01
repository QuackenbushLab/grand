"""All networks of the database in one list, for the search: /search/ and /api/v1/networks/.

The pages show the networks of one tissue, cancer or cell type at a time; the search goes across them.  What is known of
a sample comes from the tables of phenotypic variables (phenotypes.py), where a variable has one name and one spelling
whatever its source.  How a network was made, and its publication, come from its entry on the landing page.  The database
changes only with a new version of the site, so each server process reads it once, at the first search.

Small molecules are not here: their samples have targeting scores and no networks.
"""
import collections
import dataclasses
import functools
import itertools
import json
import os
import re
import urllib.parse

from . import filelabels, lungsets, models, phenotypes, priors
from .phenotypes import NoSuchValue


@dataclasses.dataclass(slots=True)
class Network:
    """A network and what the search knows of it; what its source does not say is None."""
    network: str                # the address of its file
    size_mb: float
    kind: str                   # 'single-sample', 'genotype-specific' or 'aggregate'
    group: str                  # 'tissues', 'cancers' or 'cells', the sections of the site
    type: str                   # which tissue, cancer or cells
    code: str                   # the TCGA code of a cancer
    sample: str                 # the sample of a single-sample network, the person or the cell line of a genotype-specific one
    name: str                   # the name of a cell line, besides its identifier
    samples: int                # the number of samples an aggregate network is the network of
    sex: str                    # 'female' or 'male'; 'both' for an aggregate network of samples of both
    age: object                 # a number of years, or ten years such as '60-69'
    race: str
    stage: str
    vital_status: str
    data: str                   # 'GTEx', 'TCGA', 'GEO' ...
    source: str                 # the same with the version or the series
    tool: str
    software: str
    regulators: str             # 'TF' or 'miRNA'
    version: int                # 1, or the next number for networks that were computed or labeled again
    version_date: str           # the day the files of this version were added to the bucket
    history: list               # all its versions (`versions`), empty where this is the only one; not in the API
    motif: str                  # the regulation prior it was built from, in the words of priors.py, and the file
    motif_file: str
    ppi: str                    # the same for the PPI
    ppi_file: str
    note: str                   # what else tells it from the other networks of the same data, and what to know before using it
    publication: str
    doi: str
    page: str                   # its page on the site
    landing_page: str           # the page of its tissue, cancer or cells

    @property
    def targets(self):
        """Whether its regulation prior is one of miRNA targets."""
        return self.regulators == 'miRNA' and bool(self.motif)


# ------------------------------------------------------------- one word for what the sources write in several ways

RACES = {'white': 'white', 'caucasian': 'white', 'asian': 'asian',
         'black or african american': 'black or african american', 'black': 'black or african american',
         'african': 'black or african american', 'african_american': 'black or african american',
         'american indian or alaska native': 'american indian or alaska native', 'american_indian': 'american indian or alaska native',
         'native hawaiian or other pacific islander': 'native hawaiian or other pacific islander'}
STAGES = {'0': '0', '1': 'I', '2': 'II', '3': 'III', '4': 'IV', 'i': 'I', 'ii': 'II', 'iii': 'III', 'iv': 'IV'}


def race(text):
    return RACES.get(text.lower(), 'other') if text else None


def stage(text):
    """'II' for stage iia, IIB and 2; None for what is not one stage, such as i/ii nos and stage x."""
    found = re.fullmatch(r'(?:stage )?(0|[1-4]|iv|i{1,3})[abc]?', (text or '').lower())
    return found and STAGES[found[1]]


def vital_status(text):
    found = re.match('alive|dead', (text or '').lower())
    return found and found[0]


def years(age):
    """The first and the last year of an age.  GTEx gives the ages of its donors by tens, as 60-69."""
    first, _, last = str(age).partition('-')
    return float(first), float(last or first)


# ------------------------------------------------------------------------------- the entries of the landing pages

CELLS = {'ipsc': 'Induced pluripotent stem cells (iPSC)', 'cm': 'Cardiomyocytes made from iPSC', 'lcl': 'Lymphoblastoid cell lines (LCL)',
         'k562': 'K562', 'gm12878': 'GM12878', 'mirna': 'All cancer cell lines'}
SEX = {'K562': 'female', 'GM12878': 'female', 'All cancer cell lines': 'both'}      # their pages have no samples to tell it
DATA = {'GGN': 'GEO', 'Banovich et al.': '1000 Genomes', 'LGRC': 'GEO: GSE47460 (LGRC)', 'GSE68465': 'GEO: GSE68465',
        'GIS031': 'East Asian cohort (GIS031)'}                 # the data under their name in phenotypes.py


class Entry:
    """An entry of a landing page, from whichever of the three tables."""

    def __init__(self, row):
        self.row, self.code, self.network = row, None, row.network
        if isinstance(row, models.Tissuelanding):
            self.group, self.type, self.source, self.publication = 'tissues', row.tissue, row.dataset, row.refs3
            self.landing_page = '/tissues/%s_tissue/' % row.tissue.replace(' ', '_')
            self.page = '/networks/aggregate/%s/' % row.awsname
        elif isinstance(row, models.Cancerlanding):
            self.group, self.type, self.source, self.publication = 'cancers', row.cancer, row.dataset, row.refs2
            self.landing_page, self.code = '/cancers/%s_cancer/' % row.tcgacode, row.tcgacode
            self.page = row.cancerLink
        else:
            self.group, self.source, self.publication = 'cells', row.dataset, row.refs2
            self.type = CELLS.get(row.cancerref) or row.cancer.capitalize() + ' cell lines'
            self.landing_page = '/cell/%s/' % row.cancerref
            self.page = row.vis if row.vis.startswith('/') else '/networks/aggregate/mirnadragon/'
        self.source = DATA.get(self.source, self.source)
        self.tool, self.software, self.regulators = row.tool, filelabels.release(row), filelabels.regulator(row)

    @property
    def aggregate(self):
        """Whether its link is an aggregate network: the others are the list on the page, or a file of all samples of a tissue."""
        return self.network.startswith('https://') and self.tool != 'PANDA-LIONESS'


def entries():
    return [Entry(row) for table in (models.Tissuelanding, models.Cancerlanding, models.Celllanding) for row in table.objects.order_by('id')]


def aggregates():
    return [entry for entry in entries() if entry.aggregate]


def path(address):
    """Where a file is in the bucket."""
    return address.split('.amazonaws.com/', 1)[1]


@functools.lru_cache(maxsize=1)
def aggregateSizes():
    """The size of each aggregate network in MB, as src/builddbDf/aggregateSizes.py found it."""
    with open(os.path.join(os.path.dirname(__file__), 'aggregatesizes.json'), encoding='utf-8') as sizes:
        return json.load(sizes)


# ------------------------------------------------------------------------------------------------ the samples

# The landing page of a sample, for the tables of phenotypes.py with the samples of several pages.
LANDING_PAGES = {'gtex': '/tissues/{tissue}_tissue/', 'tcga': '/cancers/{cancer}_cancer/', '1000genomes': '/cell/{cell}/',
                 'ccle': '/cell/{cancer}/'}

# The single-sample networks.  For each table of phenotypes.py with networks: the variable with their address, what the entry
# that describes them has, among those of the landing page, and the name of the page of the network, where `file` is
# the name of its file without the ending.
LIONESS = {'tool': 'PANDA-LIONESS', 'subset': ''}
SINGLE_SAMPLE = {
    'gtex':         [('network', LIONESS, '{sample}')],
    'gtex-thyroid': [('network', {'tool': 'BONOBO-PANDA'}, '{file}')],
    '1000genomes':  [('network', {'tool': 'EGRET'}, '{file}')],
    'ccle':         [('network', {'tool': 'LIONESS'}, '{file}')],
    'tcga':         [('network', LIONESS, '{code}_{file}')],
    'tcga-brca':    [('network', LIONESS, '{code}_{file}')],
    'tcga-lihc':    [('network', LIONESS, '{code}_{file}')],
    'tcga-coad':    [('network', dict(LIONESS, dataset='TCGA', netzoo='netZooM'), 'COAD_1_{sample}'),
                     ('network_2', dict(LIONESS, dataset='TCGA', netzoo='netZooPy'), '{code}_{file}')],
    'tcga-gbm-1':   [('network', dict(LIONESS, dataset='TCGA'), 'GBM_1_{sample}')],
    'tcga-gbm-2':   [('network', dict(LIONESS, dataset='TCGA'), 'GBM_2_{sample}')],
    'tcga-paad':    [('network', dict(LIONESS, netzoo='netZooR'), 'PAAD_1_{sample}'),
                     ('network_2', dict(LIONESS, netzoo='netZooPy'), '{code}_{file}')],
    'geo-brca':     [('network', {'tool': 'BONOBO'}, '{file}')],
    'geo-coad':     [('network', dict(LIONESS, dataset='GEO'), 'COAD_2_{sample}')],
    'geo-gbm':      [('network', dict(LIONESS, dataset='GGN'), 'GBM_3_{sample}')],
}
# The lung networks computed for men and for women apart (lungsets.py): the entry and the pages have the name of the set.
SINGLE_SAMPLE.update({table.name: [('network', {'network': '#card' + table.only['setname']}, lungsets.PREFIX + table.only['setname'] + '_{sample}')]
                      for table in phenotypes.LUNG})


def underscored(text):
    return re.sub(r'\W+', '_', text)


def landingPage(table, sample):
    return re.sub(r'{(\w+)}', lambda variable: underscored(sample[variable[1]]), LANDING_PAGES.get(table.name, table.page))


def data(source):
    """'GTEx' for GTEx v6, and so on."""
    return re.match(r'1000 Genomes|East Asian cohort|\w+', source)[0]


def note(entry, sample=None):
    """What else tells a network from the others of the same data: a sample of normal tissue, which has the type 11 in the
    barcodes of TCGA, a model for each sex, and the run of data that were run twice.  With the gene to leave out, which the
    pages of the lung networks computed by sex name too (lungsets.py)."""
    normal = sample and ((sample.get('sample_type') or '').startswith('Normal') or re.match(r'TCGA-\w\w-\w{4}-11', sample['sample']))
    bysex  = lungsets.BY_KEY.get((getattr(entry.row, 'cardtissue', '') or getattr(entry.row, 'cardref', '')).replace('#card', ''), {})
    said   = ['normal tissue next to the tumor' if normal else '',
              'computed for men and women apart' if getattr(entry.row, 'subset', '') == 'by sex' else '',
              filelabels.runOf(entry.row),
              'estimates of %s are not reliable' % bysex['firstgene'] if bysex else '']
    return ', '.join(filter(None, said)) or None


def genotypeSpecific(entry):
    """Whether its networks are of one genotype each: EGRET gives PANDA the variants of a person or of a cell line."""
    return entry.tool == 'EGRET'


def versions(row, motif, ppi):
    """All versions of the networks of an entry, the last one first: [{'version', 'date', 'motif', 'ppi'}].  `motif` and `ppi` are
    the addresses of the priors of the last one; an earlier one had the same unless the history of the entry says otherwise."""
    last = {'version': row.version, 'date': row.versionDate, 'motif': motif, 'ppi': ppi}
    return [last] + [dict(last, **earlier) for earlier in row.history]


def built(entry, sex=None):
    """The version of the networks of an entry, and the priors they were built from: for networks computed for men and for
    women apart, those of the sex."""
    row  = entry.row
    said = {'version': row.version, 'version_date': row.versionDate and row.versionDate.isoformat()}
    for name, record, address in (('motif', priors.motif(row, sex), row.motif), ('ppi', priors.prior(row.ppi), row.ppi)):
        if record and priors.path(address) not in record.files:         # the prior of the women
            address = priors.address(record.files[0])
        said.update({name: record and priors.words(record), name + '_file': address if record else None})
    said['history'] = versions(row, said['motif_file'], said['ppi_file']) if row.history else []
    return said


def singleSample(table, sample, address, size, entry, page):
    file = re.sub(r'\.\w+$', '', address.rsplit('/', 1)[1])
    return Network(
        network=address, size_mb=float(size.split()[0]), kind='genotype-specific' if genotypeSpecific(entry) else 'single-sample',
        group=entry.group, type=entry.type, code=entry.code, sample=sample['sample'], name=sample.get('name'), samples=None,
        sex=sample.get('sex'), age=sample.get('age'), race=race(sample.get('race')),
        stage=stage(sample.get('stage')), vital_status=vital_status(sample.get('vital_status')), data=data(table.source), source=table.source,
        tool=entry.tool, software=entry.software, regulators=entry.regulators, **built(entry, sample.get('sex')),
        note=note(entry, sample), publication=entry.publication, doi=entry.row.refs,
        page='/networks/aggregate/%s/' % underscored(page.format(sample=sample['sample'], file=file, code=entry.code)), landing_page=entry.landing_page)


def aggregate(entry, sexes):
    """The network of all samples of a type, or of its men or its women; `sexes` are those of the samples.  An entry with the
    network of one cell line is here too: it has a file, and no table of samples."""
    genotype = genotypeSpecific(entry)
    sex = getattr(entry.row, 'subset', '')
    if sex not in ('female', 'male'):
        sex = SEX.get(entry.type) or ('both' if len(sexes) > 1 else next(iter(sexes), None))
    return Network(
        network=entry.network, size_mb=aggregateSizes().get(path(entry.network)), kind='genotype-specific' if genotype else 'aggregate',
        group=entry.group, type=entry.type, code=entry.code, sample=entry.type if genotype else None, name=None,
        samples=None if genotype else int(entry.row.samples), sex=sex, age=None, race=None, stage=None, vital_status=None,
        data=data(entry.source), source=entry.source, tool=entry.tool, software=entry.software, regulators=entry.regulators, **built(entry), note=note(entry),
        publication=entry.publication, doi=entry.row.refs, page=entry.page, landing_page=entry.landing_page)


@functools.lru_cache(maxsize=1)
def everything():
    """All networks: tissues, cancers, cells, each by the alphabet, and of each type first the aggregate networks."""
    described, sexes, found = collections.defaultdict(list), collections.defaultdict(set), []
    for entry in entries():
        described[entry.landing_page].append(entry)
    for table in phenotypes.TABLES.values():
        if table.page == '/drugs/':
            continue
        for sample in map(table.sample, table.rows()):
            page = landingPage(table, sample)
            sexes[page, data(table.source)].update({sample.get('sex')} - {None})
            for variable, having, name in SINGLE_SAMPLE.get(table.name, ()):
                if sample[variable]:
                    entry = next((entry for entry in described[page] if all(getattr(entry.row, field) == value for field, value in having.items())), None)
                    if entry is None:
                        raise LookupError('No entry of %s with %s describes the networks of the table %s.' % (page, having, table.name))
                    found.append(singleSample(table, sample, sample[variable], sample[variable + '_size'], entry, name))
    found += [aggregate(entry, sexes[entry.landing_page, data(entry.source)])
              for entry in itertools.chain.from_iterable(described.values()) if entry.aggregate]
    return sorted(found, key=lambda network: (GROUPS.index(network.group), network.type.lower(), network.kind != 'aggregate'))


@functools.lru_cache(maxsize=1)
def pages():
    return {network.page: network for network in everything()}


def ofPage(slug):
    """The network that the page /networks/aggregate/<slug>/ draws; None for a page of no network of the list."""
    return pages().get('/networks/aggregate/%s/' % underscored(slug))


# ------------------------------------------------------------------------------------------------ the filters

GROUPS = ['tissues', 'cancers', 'cells']


class Choice:
    """A filter by a variable with few values.  `words` are the values and what the page calls them, where they are
    always the same; the values of the others are those the database has."""

    def __init__(self, name, title, about, words=None):
        self.name, self.title, self.about, self.words = name, title, about, words or {}

    def of(self, network):
        return getattr(network, self.name) or 'unknown'

    def values(self):
        return list(self.words) or sorted({self.of(network) for network in everything()}, key=str.lower)

    def called(self, value):
        return self.words.get(value, value)

    def read(self, text):
        """The value a request means, capitals or not."""
        known = {value.lower(): value for value in self.values()}
        if text.lower() not in known:
            raise NoSuchValue("'%s' is one of: %s." % (self.name, ', '.join(known.values())))
        return known[text.lower()]

    def test(self, wanted):
        wanted = set(wanted)
        return lambda network: self.of(network) in wanted


class Type(Choice):
    """The tissue, cancer or cells, under its name; the TCGA code of a cancer means the same."""

    def read(self, text):
        codes = {network.code.lower(): network.type for network in everything() if network.code}
        return codes.get(text.lower()) or super().read(text)


class Years:
    """The first or the last year of the ages that are wanted."""

    def __init__(self, name, title, about):
        self.name, self.title, self.about = name, title, about

    def read(self, text):
        try:
            return float(text)
        except ValueError:
            raise NoSuchValue("'%s' is a number." % self.name)

    def test(self, wanted):
        if self.name == 'age_from':
            return lambda network: network.age is not None and years(network.age)[0] >= min(wanted)
        return lambda network: network.age is not None and years(network.age)[1] <= max(wanted)


class Sample:
    """A part of the identifier of a sample, or of the name of a cell line; MCF-7 is MCF7."""
    name, title = 'sample', 'Sample or cell line'
    about = 'part of the identifier of the sample, or of the name of a cell line; the identifier of a GTEx donor gives all tissues of the donor'

    @staticmethod
    def plain(text):
        return re.sub(r'[\W_]+', '', text or '').lower()

    def read(self, text):
        return text

    def test(self, wanted):
        parts = [self.plain(text) for text in wanted]
        return lambda network: any(part in self.plain(network.sample) or part in self.plain(network.name) for part in parts)


FILTERS = {one.name: one for one in (
    Choice('sex', 'Sex', 'sex of the donor; `both` for an aggregate network of men and women',
           {'female': 'Female', 'male': 'Male', 'both': 'Both (aggregate)', 'unknown': 'Not known'}),
    Choice('group', 'Networks of', 'section of the site: `tissues` (healthy tissues), `cancers` (tumors) or `cells` (cell lines)',
           {'tissues': 'Tissues', 'cancers': 'Cancer', 'cells': 'Cell lines'}),
    Type('type', 'Tissue, cancer or cells', 'name of the tissue, cancer or cell type, as in the answers; for a cancer also its TCGA code'),
    Years('age_from', 'Age from', 'youngest age, in years'),
    Years('age_to', 'Age to', 'oldest age, in years'),
    Sample(),
    Choice('kind', 'Network', '`single-sample` for the network of one sample, `genotype-specific` for the network of one genotype (EGRET), '
           '`aggregate` for the one network of all samples of a type',
           {'single-sample': 'Single sample', 'genotype-specific': 'Genotype-specific', 'aggregate': 'Aggregate, of all samples'}),
    Choice('race', 'Race', 'race of the donor, in the words of TCGA',
           {'white': 'White', 'black or african american': 'Black or African American', 'asian': 'Asian',
            'american indian or alaska native': 'American Indian or Alaska Native',
            'native hawaiian or other pacific islander': 'Native Hawaiian or other Pacific Islander', 'other': 'Other', 'unknown': 'Not known'}),
    Choice('stage', 'Tumor stage', 'stage of the tumor, without its letter: `II` for IIA and IIB',
           dict([(name, 'Stage ' + name) for name in ('0', 'I', 'II', 'III', 'IV')] + [('unknown', 'Not known')])),
    Choice('vital_status', 'Vital status', 'whether the patient was alive at the last follow-up',
           {'alive': 'Alive', 'dead': 'Dead', 'unknown': 'Not known'}),
    Choice('data', 'Data', 'source of the expression data'),
    Choice('tool', 'Method', 'method the network was made with'),
    Choice('regulators', 'Regulators', '`TF` for transcription factors, `miRNA` for microRNAs',
           {'TF': 'Transcription factors', 'miRNA': 'microRNAs'}),
)}


class Search:
    """The networks with the values of `params`, a QueryDict: any of the values given for a filter, for all filters."""

    def __init__(self, params, strict=False):
        self.wanted = {}
        for name in params:
            texts = [text.strip() for text in params.getlist(name) if text.strip()]
            if name in FILTERS and texts:
                self.wanted[name] = list(dict.fromkeys(FILTERS[name].read(text) for text in texts))
            elif strict and name not in FILTERS:
                raise NoSuchValue("There is no filter '%s'. The filters are: %s." % (name, ', '.join(FILTERS)))
        tests = [(name, FILTERS[name].test(values)) for name, values in self.wanted.items()]
        self.networks, self.others = [], collections.defaultdict(list)
        for network in everything():
            failed = None
            for name, test in tests:
                if not test(network):
                    if failed:
                        break
                    failed = name
            else:                   # no filter leaves it out, or a single one
                (self.others[failed] if failed else self.networks).append(network)

    @property
    def size_mb(self):
        return sum(network.size_mb or 0 for network in self.networks)

    def counts(self, name):
        """The number of networks for each value of a filter, with the other filters as they are."""
        return collections.Counter(map(FILTERS[name].of, itertools.chain(self.networks, self.others[name])))


# ------------------------------------------------------------------------------------------- what the page shows

MORE = ('kind', 'race', 'stage', 'vital_status', 'data', 'tool', 'regulators')      # the filters under "More filters"


def query(wanted):
    """The search as the end of an address: the same for the same search, whatever the order it was asked in."""
    return urllib.parse.urlencode([(name, '%g' % value if isinstance(value, float) else value)
                                   for name in FILTERS for value in wanted.get(name, ())])


def facet(search, name):
    """A filter for the page: its values with the number of networks, and whether they are asked for."""
    one, counts, wanted = FILTERS[name], search.counts(name), search.wanted.get(name, ())
    return {'name': name, 'title': one.title,
            'values': [{'value': value, 'title': one.called(value), 'count': counts[value], 'chosen': value in wanted} for value in one.values()]}


@functools.lru_cache(maxsize=1)
def types():
    """{type: (its group, how the page calls it)}, in the order of the list."""
    return {network.type: (network.group, '%s (%s)' % (network.type, network.code) if network.code else network.type) for network in everything()}


def typeChoices(search):
    """The types asked for, and those that can be added, by group: a type that the other filters leave without networks is not offered."""
    counts, wanted = search.counts('type'), search.wanted.get('type', ())
    groups = [{'title': FILTERS['group'].words[group],
               'values': [{'value': name, 'title': title, 'count': counts[name]} for name, (its, title) in types().items()
                          if its == group and counts[name] and name not in wanted]} for group in GROUPS]
    return {'chosen': [{'value': name, 'title': types()[name][1]} for name in wanted], 'groups': [group for group in groups if group['values']]}


def bars(search, of, address):
    """A chart of the networks by `of` and by sex: rows with their parts and widths, and the search a row leads to."""
    rows = collections.defaultdict(collections.Counter)
    for network in search.networks:
        value = of(network)
        if value is not None:
            rows[value][network.sex if network.sex in ('female', 'male') else 'other'] += 1
    longest = max((sum(row.values()) for row in rows.values()), default=0)
    return [{'value': value, 'total': sum(row.values()), 'width': round(100 * sum(row.values()) / longest, 2), 'female': row['female'], 'male': row['male'],
             'other': row['other'], 'query': query(dict(search.wanted, **address(value)))} for value, row in rows.items()]


def typeBars(search):
    """The networks by type, the largest first."""
    return sorted(bars(search, lambda network: network.type, lambda name: {'type': [name]}), key=lambda bar: (-bar['total'], bar['value']))


def ageBars(search):
    """The networks by age, ten years a row: those with an age."""
    def tens(network):
        return None if network.age is None else int(years(network.age)[0] // 10 * 10)
    found = sorted(bars(search, tens, lambda start: {'age_from': [float(start)], 'age_to': [float(start + 9)]}), key=lambda bar: bar['value'])
    return [dict(bar, value='%d\u2013%d' % (bar['value'], bar['value'] + 9)) for bar in found]


def said(size_mb):
    """A size in words: 367 MB, 24 GB, 1.7 TB."""
    for unit, size in (('TB', size_mb / 1e6), ('GB', size_mb / 1e3)):
        if size >= 1:
            return '%.*f %s' % (size < 10, size, unit)
    return '%.0f MB' % size_mb
