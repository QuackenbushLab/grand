"""The database that a prior of a network was made from, and its version.

A prior is a file of the bucket that many networks share, so what it was made from is said once, here: for the pop-ups of
the landing pages and for the API.  A new prior gets a line in FILES.

STRING keeps the sites of its versions.  In December 2026 the interactions of 24 regulators of each PPI file were compared
with STRING 10, 10.5, 11, 11.5 and 12: they are those of the version given here and of no other.  The motifs and the miRNA
targets are of the version that the publications of the networks name.
"""
import collections

Source = collections.namedtuple('Source', 'database version address')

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

# The files by their place in the bucket.
FILES = {
    STRING_10: (
        'tissues/ppi/tissues_ppi.txt', 'cells/ppi/EGRET_ppi.txt', 'drugs/drugs_ppi.txt',
        'cancer/colon_cancer/cancer_colon_ppi.txt', 'cancer/colon_cancer/cancer_colon_ppi_geo.txt',
        'cancer/glioblastoma_cancer/cancer_glioblastoma_d1_ppi.txt', 'cancer/glioblastoma_cancer/cancer_glioblastoma_d2_ppi.txt',
        'cancer/glioblastoma_cancer/cancer_glioblastoma_v_ppi.txt', 'cancer/breast_cancer/cancer_breast_otter_ppi.csv',
        'cancer/cervix_cancer/cancer_cervix_otter_ppi.csv', 'cancer/liver_cancer/cancer_liver_otter_ppi.csv',
        'netbooks/netZooR/lioness_tcga_targeting_netbook/ppi_GTEx.txt'),
    STRING_11: ('optPANDA/ppi/ppi_complete.txt',),
    STRING_11_5: ('tissues/ppi/ppi_Gencode_p5.txt', 'cancer/ppi/ppi_Gencode_p5.txt'),
    CISBP_2015: (
        'tissues/motif/tissues_motif.txt', 'tissues/motif/tissues_lioness_motif.txt', 'optPANDA/motifs/Hugo_motifCellLine.txt',
        'cancer/colon_cancer/cancer_colon_motif.txt', 'cancer/colon_cancer/cancer_colon_motif_geo.txt',
        'cancer/glioblastoma_cancer/cancer_glioblastoma_d1_motif.txt', 'cancer/glioblastoma_cancer/cancer_glioblastoma_d2_motif.txt',
        'cancer/glioblastoma_cancer/cancer_glioblastoma_v_motif.txt',
        'netbooks/netZooR/lioness_tcga_targeting_netbook/motif_prior.txt'),
    CISBP_1_94D: ('cells/motif/regMatCont2ProcessedEdges.csv',),
    CISBP_2: (
        'tissues/motif/MotifPriorGencode_p5.txt', 'tissues/motif/MotifPriorGencode_p5_female_PARonX.txt',
        'cancer/motif/MotifPriorGencode_p5.txt',
        'tissues/networks/lung_lgrc_panda_lioness/lung_lgrc_panda_female_motif.tsv',
        'tissues/networks/lung_lgrc_panda_lioness/lung_lgrc_panda_male_motif.tsv',
        *('cancer/lung_cancer/lung_adenocarcinoma_%s_%s_motif.tsv' % (made, sex) for sex in ('female', 'male') for made in (
            'gis031_panda_lioness/lung_adenocarcinoma_gis031_panda',
            'gse68465_panda_lioness_2023_01/lung_adenocarcinoma_gse68465_panda_2023_01',
            'gse68465_panda_lioness_2023_08/lung_adenocarcinoma_gse68465_panda_2023_08'))),
    CISBP_BUILD_NOT_NAMED: (
        'cells/motif/EGRET_motif_prior.txt', 'cancer/breast_cancer/cancer_breast_otter_motif.csv',
        'cancer/cervix_cancer/cancer_cervix_otter_motif.csv', 'cancer/liver_cancer/cancer_liver_otter_motif.csv'),
    TARGETSCAN: ('tissues/motif/tissue_TargetScan_prior.txt',),
    MIRANDA: ('tissues/motif/tissue_MiRanda_prior.txt',),
}
SOURCES = {file: source for source, files in FILES.items() for file in files}


def source(address):
    """What the prior at an address was made from; None for an address that is not one of the priors."""
    return SOURCES.get(str(address or '').partition('.amazonaws.com/')[2])


def name(address):
    """'STRING version 10.0', 'CIS-BP, downloaded on July 7, 2015'; '' for an address that is not one of the priors."""
    found = source(address)
    if not found:
        return ''
    return ' '.join(filter(None, found[:2])).replace(' downloaded', ', downloaded')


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
