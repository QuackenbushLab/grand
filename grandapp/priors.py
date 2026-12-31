"""The motif priors and the PPI networks that the networks were built from: the source of each, what it holds, and its version.

A prior is a file of the bucket that many networks share, so what it is is said once, here: for the page that lists them
(/priors/), for the pop-ups of the landing pages and for the API.  A new prior gets a record, also when no network uses it yet.

A file of the bucket is never written over.  A prior that is made again is a new file, with a record of its own that has the
next version and names the file it is a version of.  `manage.py check_versions` compares the records with the bucket.

STRING keeps the sites of its versions.  In December 2026 the interactions of 24 regulators of each PPI file were compared
with STRING 10, 10.5, 11, 11.5 and 12: they are those of the version given here and of no other.  The motifs and the miRNA
targets are of the version that the publications of the networks name.  The numbers of regulators and genes were counted in
the files.
"""
import datetime
import functools
import typing


class Source(typing.NamedTuple):
    database: str
    version: str
    address: str


STRING_10   = Source('STRING', 'version 10.0', 'https://version-10.string-db.org/')
STRING_11   = Source('STRING', 'version 11.0', 'https://version-11-0.string-db.org/')
STRING_11_5 = Source('STRING', 'version 11.5', 'https://version-11-5.string-db.org/')
CISBP       = 'https://cisbp.ccbr.utoronto.ca/'
CISBP_2015  = Source('CIS-BP', 'downloaded on July 7, 2015', CISBP)
CISBP_1_94D = Source('CIS-BP', 'build 1.94d', CISBP)
CISBP_2     = Source('CIS-BP', 'build 2.00', CISBP)
CISBP_BUILD_NOT_NAMED = Source('CIS-BP', '', CISBP)
TARGETSCAN  = Source('TargetScan', 'release 7.1', 'https://www.targetscan.org/vert_71/')
# Its site, microRNA.org, is gone: this is the publication of the site.
MIRANDA     = Source('miRanda', 'release of August 2010', 'https://doi.org/10.1093/nar/gkm995')

DISCRETE, CONTINUOUS, PVALUES, QVALUES = 'Discrete', 'Continuous', 'P-values', 'Q-values'


class Prior(typing.NamedTuple):
    source: Source
    files: tuple            # its place in the bucket; more than one where the same file has several names
    added: datetime.date    # the day the bucket has for it
    etag: str               # what the bucket knows its content by
    regulators: int         # TFs, or miRNAs
    genes: int = 0          # none for a PPI network
    weights: str = CONTINUOUS
    ids: str = ''           # what its genes are named by
    note: str = ''
    version: int = 1
    of: str = ''            # for a later version: the file that is version 1


def day(text):
    return datetime.date.fromisoformat(text)


ENSEMBL, SYMBOLS = 'Ensembl IDs', 'symbols'
LUNG = 'cancer/lung_cancer/lung_adenocarcinoma_'
NOTEBOOK = 'netbooks/netZooPy/Building_a_regulation_prior_network/'
BEST  = 'Best motif of each TF (%d TFs changed)'
WOMEN = 'For women, 0 for the Y chromosome'
OTTER = '599 TFs with a motif. CIS-BP build not named in the publication'

MOTIFS = (
    Prior(CISBP_2015, ('tissues/motif/tissues_motif.txt', 'tissues/motif/tissues_lioness_motif.txt'),
          day('2021-01-26'), '8920e53eb04635ed0a9eee19ce3f8b15-55', 644, 30243, DISCRETE, ENSEMBL),
    Prior(CISBP_2015, ('optPANDA/motifs/Hugo_motifCellLine.txt',),
          day('2021-01-26'), '72b2b1996c00207199ef86e9ca65906e-35', 652, 27149, DISCRETE, SYMBOLS),
    Prior(CISBP_2015, ('cancer/colon_cancer/cancer_colon_motif.txt', 'cancer/colon_cancer/cancer_colon_motif_geo.txt'),
          day('2021-01-26'), '829534d2041adf4b59288596483699ae-15', 661, 12817, DISCRETE, SYMBOLS),
    Prior(CISBP_2015, ('cancer/glioblastoma_cancer/cancer_glioblastoma_d1_motif.txt', 'cancer/glioblastoma_cancer/cancer_glioblastoma_d2_motif.txt'),
          day('2021-01-27'), '6470e109b3fea5377f211fffd6582127-6', 650, 10701, DISCRETE, SYMBOLS),
    Prior(CISBP_2015, ('cancer/glioblastoma_cancer/cancer_glioblastoma_v_motif.txt',),
          day('2021-01-27'), '3c336392a85794cf8274c91237fc43ea-6', 650, 10439, DISCRETE, SYMBOLS),
    Prior(CISBP_2015, ('netbooks/netZooR/lioness_tcga_targeting_netbook/motif_prior.txt',),
          day('2026-12-18'), '90fe6ab09102c78cdf7ade215e685d87', 661, 1000, DISCRETE, ENSEMBL),
    Prior(CISBP_1_94D, ('cells/motif/regMatCont2ProcessedEdges.csv',),
          day('2021-03-20'), '8da119ec704525c99d6838b71b59f827-180', 1149, 38723, CONTINUOUS, SYMBOLS, 'Scaled from 0 to 1'),
    Prior(CISBP_1_94D, (NOTEBOOK + 'regMatCont2.csv',),
          day('2026-12-30'), 'd28a63994a510660d2cf941bdaac18fd-92', 1149, 38723, CONTINUOUS, SYMBOLS, BEST % 384 + '. Not scaled',
          2, 'cells/motif/regMatCont2ProcessedEdges.csv'),
    Prior(CISBP_1_94D, ('optPANDA/motifs/regMatPval1e3.csv',),
          day('2021-01-26'), '60f2f3ad1177b92565322f3916ce693a-64', 1149, 38723, PVALUES, SYMBOLS, 'FIMO p-values below 0.001'),
    Prior(CISBP_1_94D, (NOTEBOOK + 'regMatPval1e3.csv',),
          day('2026-12-30'), 'd6c1391daa2a2df92484f1130b7a05cd-58', 1149, 38723, PVALUES, SYMBOLS, BEST % 384,
          2, 'optPANDA/motifs/regMatPval1e3.csv'),
    Prior(CISBP_1_94D, ('optPANDA/motifs/regMatQval005.csv',),
          day('2021-01-26'), 'f16e13e8486258479c783a743e008b9a-23', 1149, 38723, QVALUES, SYMBOLS, 'FIMO q-values below 0.05, 222 TFs with a motif'),
    Prior(CISBP_1_94D, (NOTEBOOK + 'regMatQval005.csv',),
          day('2026-12-30'), '45e7a667169dc4c9f3b0eef983893fd4-23', 1149, 38723, QVALUES, SYMBOLS, BEST % 67 + '. 206 TFs with a motif',
          2, 'optPANDA/motifs/regMatQval005.csv'),
    Prior(CISBP_2, ('tissues/motif/MotifPriorGencode_p5.txt', 'cancer/motif/MotifPriorGencode_p5.txt'),
          day('2024-08-16'), '5d53309efa7c396253734c033ee731df-8', 997, 61485, DISCRETE, ENSEMBL),
    Prior(CISBP_2, ('tissues/motif/MotifPriorGencode_p5_female_PARonX.txt',),
          day('2024-08-16'), 'ecdaa7ce30271ea135c21b0232e4402b-8', 997, 61485, DISCRETE, ENSEMBL, WOMEN),
    Prior(CISBP_2, ('tissues/networks/lung_lgrc_panda_lioness/lung_lgrc_panda_male_motif.tsv',),
          day('2026-12-30'), '50116b25d8b11aea7d0cadf145b36d84', 997, 13576, DISCRETE, SYMBOLS, 'For men'),
    Prior(CISBP_2, ('tissues/networks/lung_lgrc_panda_lioness/lung_lgrc_panda_female_motif.tsv',),
          day('2026-12-30'), 'f1af4855b2c08ad8db68a87bfde07fc9', 997, 13576, DISCRETE, SYMBOLS, WOMEN),
    Prior(CISBP_2, tuple(LUNG + 'gse68465_panda_lioness_%s/lung_adenocarcinoma_gse68465_panda_%s_male_motif.tsv' % (run, run) for run in ('2023_08', '2023_01')),
          day('2026-12-30'), '6f30d521874e15904dd7b251e3d59e6d', 997, 11726, DISCRETE, SYMBOLS, 'For men'),
    Prior(CISBP_2, tuple(LUNG + 'gse68465_panda_lioness_%s/lung_adenocarcinoma_gse68465_panda_%s_female_motif.tsv' % (run, run) for run in ('2023_08', '2023_01')),
          day('2026-12-30'), 'a42c2274a17f34e69548f39c8c4a801b', 997, 11726, DISCRETE, SYMBOLS, WOMEN),
    Prior(CISBP_2, tuple(LUNG + 'gis031_panda_lioness/lung_adenocarcinoma_gis031_panda_%s_motif.tsv' % sex for sex in ('male', 'female')),
          day('2026-12-30'), '12f5e28fd03ab8a68c9711132041ef73', 997, 17857, DISCRETE, SYMBOLS),
    Prior(CISBP_BUILD_NOT_NAMED, ('cells/motif/EGRET_motif_prior.txt',),
          day('2022-03-29'), 'd7355e6ab00a24687e8a6341f1c80b92-74', 687, 57773, DISCRETE, ENSEMBL, 'CIS-BP build not named in the publication'),
    Prior(CISBP_BUILD_NOT_NAMED, ('cancer/breast_cancer/cancer_breast_otter_motif.csv',),
          day('2021-01-26'), '2299b53713657c52a299ff40c5c8f775-13', 1637, 31105, DISCRETE, ENSEMBL, OTTER),
    Prior(CISBP_BUILD_NOT_NAMED, ('cancer/cervix_cancer/cancer_cervix_otter_motif.csv',),
          day('2021-01-26'), 'b657ea23eb723b19a47e7b37940ffa2f-12', 1637, 30119, DISCRETE, ENSEMBL, OTTER),
    Prior(CISBP_BUILD_NOT_NAMED, ('cancer/liver_cancer/cancer_liver_otter_motif.csv',),
          day('2021-01-26'), '4d3f0e7716459babc1c3b70984dc97f5-11', 1637, 27386, DISCRETE, ENSEMBL, OTTER),
)

TARGETS = (
    Prior(TARGETSCAN, ('tissues/motif/tissue_TargetScan_prior.txt',),
          day('2021-01-26'), '42e8d409d194a005da5eeb19cb6f77c0-26', 643, 16161, DISCRETE, SYMBOLS),
    Prior(MIRANDA, ('tissues/motif/tissue_MiRanda_prior.txt',),
          day('2021-01-26'), '4542d072d73f17112eeb4c7896248f1d-26', 643, 16161, DISCRETE, SYMBOLS),
)

PPIS = (
    Prior(STRING_10, ('tissues/ppi/tissues_ppi.txt', 'cells/ppi/EGRET_ppi.txt'), day('2021-01-26'), '374c4721759b7b9a5d782732f74767b9', 644),
    Prior(STRING_10, ('drugs/drugs_ppi.txt',), day('2021-01-26'), '9860f8d316c85a20b05b8b5927d8eec3', 652),
    Prior(STRING_10, ('cancer/colon_cancer/cancer_colon_ppi.txt', 'cancer/colon_cancer/cancer_colon_ppi_geo.txt',
                      'netbooks/netZooR/lioness_tcga_targeting_netbook/ppi_GTEx.txt'), day('2021-01-26'), '86917f20f5fb8cce92dc4e466a48155c', 661),
    Prior(STRING_10, tuple('cancer/glioblastoma_cancer/cancer_glioblastoma_%s_ppi.txt' % one for one in ('d1', 'd2', 'v')),
          day('2021-01-27'), 'e9b89b22e127db0d5a38b38c5cf1afcb', 650),
    Prior(STRING_10, tuple('cancer/%s_cancer/cancer_%s_otter_ppi.csv' % (one, one) for one in ('breast', 'cervix', 'liver')),
          day('2021-01-26'), 'c69e3fe214f3c3a68e4aa686debf4a90', 1637),
    Prior(STRING_11, ('optPANDA/ppi/ppi_complete.txt',), day('2021-01-26'), '2a699e7d2c5b31e08673da4fe4aab520-7', 1603, note='All STRING links'),
    Prior(STRING_11, ('optPANDA/ppi/1ppi_complete.txt',), day('2021-01-26'), 'f9b5d3ab014fe4f3a3fb9965348d97b2-7', 1603, note='All STRING links and first neighbors'),
    Prior(STRING_11, ('optPANDA/ppi/2ppi_complete.txt',), day('2021-01-26'), 'f475b634a81a22c73602f0dccaa71c93-7', 1603, note='All STRING links and second neighbors'),
    Prior(STRING_11, ('optPANDA/ppi/3ppi_complete.txt', 'optPANDA/ppi/4ppi_complete.txt'), day('2021-01-26'), '25af0ff65c84edffff058900f97b6307-7', 1603,
          note='All STRING links and third or fourth neighbors'),
    Prior(STRING_11, ('optPANDA/ppi/ppi_complete_bind.txt',), day('2021-01-26'), 'af71dc36f71fac0666b1cd5e9e2cc59b-7', 1603, note='Binding links only, 738 TFs with a link'),
    Prior(STRING_11, ('optPANDA/ppi/1ppi_complete_bind.txt',), day('2021-01-26'), '525b998c78d7cca95f71c61f62553a9f-7', 1603, note='Binding links and first neighbors'),
    Prior(STRING_11, ('optPANDA/ppi/2ppi_complete_bind.txt',), day('2021-01-26'), '5925d1343b363e1a2cb1c7bfe3a62ce0-7', 1603, note='Binding links and second neighbors'),
    Prior(STRING_11, ('optPANDA/ppi/3ppi_complete_bind.txt',), day('2021-01-26'), '4e103d25093ea9535e57faa28438a9be-7', 1603, note='Binding links and third neighbors'),
    Prior(STRING_11, ('optPANDA/ppi/4ppi_complete_bind.txt',), day('2021-01-26'), '988c55db401ffa795575af1305dbd730-7', 1603, note='Binding links and fourth neighbors'),
    Prior(STRING_11_5, ('tissues/ppi/ppi_Gencode_p5.txt', 'cancer/ppi/ppi_Gencode_p5.txt'),
          day('2024-08-05'), '44e2740ff16051a2c21f62e6ad9dd8bc', 997),
)

PRIORS = {file: record for record in MOTIFS + TARGETS + PPIS for file in record.files}


def path(address):
    """Where a file is in its bucket: GRAND's, or for the files of the netbooks the one of netZoo."""
    return str(address or '').partition('.amazonaws.com/')[2]


def address(file):
    return 'https://%s.s3.us-east-2.amazonaws.com/%s' % ('netzoo' if file.startswith('netbooks/') else 'granddb', file)


def prior(address):
    """The record of the prior at an address; None for an address that is not one of the priors."""
    return PRIORS.get(path(address))


@functools.lru_cache(maxsize=None)
def versions(record):
    """All versions of a prior, the first one first."""
    first = record.of or record.files[0]
    return sorted((one for one in set(PRIORS.values()) if first in one.files + (one.of,)), key=lambda one: one.version)


def newer(record):
    """The last version of a prior, where the record is not that one."""
    last = versions(record)[-1]
    return last if last.version > record.version else None


def anchor(record):
    """Its place on the page of priors: the name of its file."""
    name = record.files[0].rsplit('/', 1)[-1].partition('.')[0]
    return name if record.version == 1 else '%s-v%d' % (name, record.version)


def motif(entry, sex=''):
    """The regulation prior of an entry of a landing page; where men and women have one each, `sex` says whose."""
    return (sex == 'female' and prior(getattr(entry, 'motif2', ''))) or prior(entry.motif)


def source(address):
    """What the prior at an address was made from; None for an address that is not one of the priors."""
    record = prior(address)
    return record and record.source


def sourceName(source):
    """'STRING version 10.0', 'CIS-BP, downloaded on July 7, 2015'."""
    return ' '.join(filter(None, source[:2])).replace(' downloaded', ', downloaded')


def name(address):
    """The same for the prior at an address; '' for an address that is not one of the priors."""
    found = source(address)
    return sourceName(found) if found else ''


def words(record):
    """'CIS-BP build 1.94d, continuous, version 1', 'STRING version 11.0'.  The version of the file is named where there
    are several; a prior that an entry does not have is 'none'."""
    if not record:
        return 'none'
    return ', '.join([sourceName(record.source)] + ([record.weights.lower()] if record.genes else [])
                     + (['version %d' % record.version] if len(versions(record)) > 1 else []))


def about(address):
    """What the pop-up says under the name."""
    found = source(address)
    if not found:
        return ''
    if found.database == 'STRING':
        return 'The PPI prior was made from this version of STRING. The link opens the archived site of the version.'
    if found.database != 'CIS-BP':
        return 'The regulation prior was made from the miRNA targets predicted by %s.' % found.database + (
            ' Its site, microRNA.org, is gone: the link opens the publication.' if found is MIRANDA else '')
    return 'The regulation prior was made from the TF motifs of CIS-BP.' + ('' if found.version else ' The publication of the network does not name the build.')
