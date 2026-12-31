"""The lung networks built separately for men and for women, and where the site finds their files.

Saha et al., Biology of Sex Differences 2024 and Saha et al., npj Aging 2025 share one collection of
PANDA and LIONESS networks (netZooPy 0.9.10): healthy lung from GTEx and from the Lung Genomics
Research Consortium, lung adenocarcinoma from TCGA, from GEO GSE68465 and from an East Asian
cohort. GTEx, TCGA and GSE68465 were run twice. Each data set and run is a "set" here, with the
name src/builddbDf/convertLungNetworks.py gives it; that script wrote the files and their names,
and src/builddbDf/lungSiteTables.py wrote what the database holds of them.

Estimates of the first gene of every one of these networks are not reliable (`firstgene`): netZooPy up
to 0.9.10, as it was run here, wrote the data of the genes missing from the regulation prior over the
first gene. The pages say so, with a link to the note of netzoo.github.io on this bug.

The Lung tissue page and the Lung adenocarcinoma page list the sets (lungsets.html); a network
page of a sample or of an aggregate network has an address that starts with `lungnet_`.

The top of this file is read by the scripts of src/builddbDf too: it needs nothing but Python.
"""
BUCKET = 'https://granddb.s3.us-east-2.amazonaws.com/'
PREFIX = 'lungnet_'

SEX_STUDY   = {'name': 'Saha et al. (2024)', 'link': 'https://doi.org/10.1186/s13293-024-00634-y'}
AGING_STUDY = {'name': 'Saha et al. (2025)', 'link': 'https://doi.org/10.1038/s41514-025-00247-8'}

GTEX = 'https://gtexportal.org/home/tissue/Lung'
TCGA = 'https://www.cancer.gov/about-nci/organization/ccg/research/structural-genomics/tcga'
GEO  = 'https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc='

# Files GRAND already served that the runs were given: the regulation prior by Ensembl id, for GTEx
# and TCGA (the other data sets name their genes by symbol: each set has the prior of its networks),
# and the interactions between regulators, for all.
PRIOR = {'male': 'tissues/motif/MotifPriorGencode_p5.txt',
         'female': 'tissues/motif/MotifPriorGencode_p5_female_PARonX.txt'}
PPI   = 'tissues/ppi/ppi_Gencode_p5.txt'

OF     = 'These are the networks of'
SECOND = 'They were computed in August 2023. A first run of the same data is listed further down.'
FIRST  = 'A first run of the same data, of %s, used in the survival analysis of'
OWN    = 'each with the regulation prior of their sex'

# In the order the pages list them. `stem` is what the files of a set are about and their source,
# then the run: the names of its files start with them (README of src/builddbDf, "Naming a new
# file"). `studies`: the publications of the set; the first one is the one its entries name.
# `firstgene`: the gene whose estimates are not reliable. `priors`: how the regulation priors were given to the runs.
# `caution`: what else to know before using the networks of a set.
SETS = (
    {'key': 'gtex_2023_08', 'page': 'Lung_tissue', 'category': 'Tissues', 'dataset': 'GTEx', 'run': 'August 2023',
     'folder': 'tissues/networks/lung_gtex_panda_lioness_2023_08/', 'stem': ('lung_gtex', '2023_08'),
     'title': 'GTEx, networks by sex', 'type': 'Healthy lung', 'subject': 'Donor', 'source': GTEX,
     'firstgene': 'TSPAN6 (ENSG00000000003)', 'priors': OWN,
     'studies': (SEX_STUDY, AGING_STUDY), 'lead': OF, 'note': SECOND},
    {'key': 'gtex_2023_02', 'page': 'Lung_tissue', 'category': 'Tissues', 'dataset': 'GTEx', 'run': 'February 2023',
     'folder': 'tissues/networks/lung_gtex_panda_lioness_2023_02/', 'stem': ('lung_gtex', '2023_02'),
     'title': 'GTEx, networks by sex, first run', 'type': 'Healthy lung', 'subject': 'Donor', 'source': GTEX,
     'firstgene': 'TSPAN6 (ENSG00000000003)', 'priors': OWN,
     'studies': (AGING_STUDY,), 'lead': FIRST % 'February 2023',
     'note': 'Three samples were in the run three times, with the same data: their three networks are the same, but for rounding.'},
    {'key': 'lgrc', 'page': 'Lung_tissue', 'category': 'Tissues', 'dataset': 'LGRC', 'run': '',
     'folder': 'tissues/networks/lung_lgrc_panda_lioness/', 'stem': ('lung_lgrc', ''),
     'title': 'LGRC (GEO GSE47460), networks by sex', 'type': 'Healthy lung', 'subject': 'Sample title', 'source': GEO + 'GSE47460',
     'firstgene': 'A1BG-AS1', 'priors': OWN,
     'studies': (SEX_STUDY, AGING_STUDY), 'lead': OF, 'note': ''},
    {'key': 'tcga_2023_08', 'page': 'LUAD_cancer', 'category': 'Cancer', 'dataset': 'TCGA', 'run': 'August 2023',
     'folder': 'cancer/lung_cancer/lung_adenocarcinoma_tcga_panda_lioness_2023_08/', 'stem': ('lung_adenocarcinoma_tcga', '2023_08'),
     'title': 'TCGA, networks by sex', 'type': 'Lung adenocarcinoma', 'subject': 'TCGA barcode', 'source': TCGA,
     'firstgene': 'TSPAN6 (ENSG00000000003)', 'priors': OWN,
     'studies': (SEX_STUDY, AGING_STUDY), 'lead': OF, 'note': SECOND},
    {'key': 'tcga_2023_02', 'page': 'LUAD_cancer', 'category': 'Cancer', 'dataset': 'TCGA', 'run': 'February 2023',
     'folder': 'cancer/lung_cancer/lung_adenocarcinoma_tcga_panda_lioness_2023_02/', 'stem': ('lung_adenocarcinoma_tcga', '2023_02'),
     'title': 'TCGA, networks by sex, first run', 'type': 'Lung adenocarcinoma', 'subject': 'TCGA barcode', 'source': TCGA,
     'firstgene': 'TSPAN6 (ENSG00000000003)', 'priors': OWN,
     'studies': (AGING_STUDY,), 'lead': FIRST % 'February 2023',
     'note': 'It is the one run with the normal tissue next to the tumors.'},
    {'key': 'gse68465_2023_08', 'page': 'LUAD_cancer', 'category': 'Cancer', 'dataset': 'GSE68465', 'run': 'August 2023',
     'folder': 'cancer/lung_cancer/lung_adenocarcinoma_gse68465_panda_lioness_2023_08/', 'stem': ('lung_adenocarcinoma_gse68465', '2023_08'),
     'title': 'GEO GSE68465, networks by sex', 'type': 'Lung adenocarcinoma', 'subject': 'Sample title', 'source': GEO + 'GSE68465',
     'firstgene': 'A1CF', 'priors': OWN,
     'studies': (SEX_STUDY, AGING_STUDY), 'lead': OF, 'note': SECOND},
    {'key': 'gse68465_2023_01', 'page': 'LUAD_cancer', 'category': 'Cancer', 'dataset': 'GSE68465', 'run': 'January 2023',
     'folder': 'cancer/lung_cancer/lung_adenocarcinoma_gse68465_panda_lioness_2023_01/', 'stem': ('lung_adenocarcinoma_gse68465', '2023_01'),
     'title': 'GEO GSE68465, networks by sex, first run', 'type': 'Lung adenocarcinoma', 'subject': 'Sample title', 'source': GEO + 'GSE68465',
     'firstgene': 'A1CF', 'priors': OWN,
     'studies': (AGING_STUDY,), 'lead': FIRST % 'January 2023', 'note': ''},
    {'key': 'gis031', 'page': 'LUAD_cancer', 'category': 'Cancer', 'dataset': 'GIS031', 'run': '',
     'folder': 'cancer/lung_cancer/lung_adenocarcinoma_gis031_panda_lioness/', 'stem': ('lung_adenocarcinoma_gis031', ''),
     'title': 'East Asian cohort (GIS031), networks by sex', 'type': 'Lung adenocarcinoma', 'subject': 'Patient',
     'firstgene': 'A1BG', 'priors': 'both with the regulation prior of the men',
     'caution': 'Nor are those of the genes whose expression is the same in all samples (127 in the men, 151 in the women).',
     'source': 'https://www.cbioportal.org/study/summary?id=luad_oncosg_2020',
     'studies': (SEX_STUDY,), 'lead': 'These are the networks of the East Asian cohort of', 'note': ''},
)
for _entry in SETS:
    # how a sentence that lists the sets names one: 'GTEx, first run'
    _entry['short'] = _entry['title'].replace(', networks by sex', '')
BY_KEY = {entry['key']: entry for entry in SETS}
SEXES = ('male', 'female')
BACK = {'Lung_tissue': 'tissues/Lung_tissue', 'LUAD_cancer': 'cancers/LUAD_cancer'}


def _named(entry, tool, *rest):
    about, run = entry['stem']
    return entry['folder'] + '_'.join(part for part in (about, tool, run) + rest if part)


def aggregateKey(entry, sex):
    """The aggregate network of one sex of a set, regulators by genes."""
    return _named(entry, 'panda', sex, 'network.csv')


def motifKey(entry, sex):
    """The regulation prior of the networks of one sex of a set."""
    return PRIOR[sex] if entry['dataset'] in ('GTEx', 'TCGA') else _named(entry, 'panda', sex, 'motif.tsv')


def expressionKey(entry):
    """The expression table of a set: its genes by its samples, the men first."""
    return _named(entry, '', 'expression.csv')


def sampleKey(entry, sample):
    return _named(entry, 'panda_lioness', '%s_network.h5' % sample)


def cleanName(entry, sample):
    """The address of the network page of a sample: letters, digits and underscores only."""
    return PREFIX + entry['key'] + '_' + ''.join(letter if letter.isalnum() else '_' for letter in sample)


def aggregateName(entry, sex):
    """The address of the network page of the aggregate network of one sex of a set."""
    return PREFIX + entry['key'] + '_' + sex


# ---------------------------------------------------------------------------------------------
# What follows reads the database.

def shown(page):
    """The sets a landing page lists ('Lung_tissue', 'LUAD_cancer'), each with its samples and with
    what the table of its samples has to say: a column only where a set has something in it."""
    from .models import Lungsample
    sets = []
    for entry in SETS:
        if entry['page'] == page:
            samples = list(Lungsample.objects.filter(setname=entry['key']).order_by('sex', 'sample'))
            sets.append(dict(entry, samples=samples, count=len(samples),
                             subjects=any(sample.subject != sample.sample for sample in samples),
                             types=len(set(sample.sampletype for sample in samples)) > 1,
                             smoking=any(sample.smoking not in ('', '-') for sample in samples),
                             stage=any(sample.stage not in ('', '-') for sample in samples)))
    return sets


def _columns(entry, sex):
    import numpy as np
    from .models import Lungsample
    columns = Lungsample.objects.filter(setname=entry['key'], sex=sex, expcol__gte=0).order_by('expcol')
    return np.array(list(columns.values_list('expcol', flat=True)), dtype='int')


def ofPage(slug):
    """The set of a network page, None for the page of another network."""
    return next((entry for entry in sorted(SETS, key=lambda entry: -len(entry['key']))
                 if slug.startswith(PREFIX + entry['key'] + '_')), None)


def where(slug, modality='network'):
    """What views.mapObjectkey answers for an address that starts with `lungnet_`: the file of the
    network (or of its prior, or of its expression table), what the page says of it, and the
    columns of the men and of the women in the expression table."""
    from django.core.exceptions import ObjectDoesNotExist
    from .models import Lungsample
    rest, entry = slug[len(PREFIX):], ofPage(slug)
    if entry is None:
        raise ObjectDoesNotExist(slug)
    name = rest[len(entry['key']) + 1:]
    if name in SEXES:
        sex, key, kind = name.upper(), aggregateKey(entry, name), 'Aggregate'
        count = Lungsample.objects.filter(setname=entry['key'], sex=sex).count()
        said = (entry['type'], sex, entry['dataset'], count), ('Tissue', 'Donor sex', 'Data set', 'Samples')
    else:
        sample = Lungsample.objects.get(cleanname=slug)
        sex, key, kind = sample.sex, sample.link[len(BUCKET):], 'Single sample'
        said = (sample.sampletype, sex, sample.age, sample.subject), ('Tissue', 'Donor sex', 'Donor age', entry['subject'])
    if modality == 'motif':
        key = motifKey(entry, sex.lower())
    elif modality == 'expression':
        key = expressionKey(entry)
    return (key, kind, entry['category'], 'Transcription factor', BACK[entry['page']]) + said[0] + said[1] + (
        _columns(entry, 'MALE'), _columns(entry, 'FEMALE'))
