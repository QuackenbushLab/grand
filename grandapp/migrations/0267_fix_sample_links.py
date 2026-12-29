# Data fix: links that did not lead to their file, found by checking every link the site
# serves against the objects in the granddb bucket (2026-12-26).
#
# 1. Colon cancer, GEO samples: 1,192 of the 1,193 sample rows linked to the network of one
#    sample (GSM358343). Each sample's own network is on S3 as Colon_cancer_sample_<sample>.csv,
#    and each row now links to it.
# 2. Cell lines: the link of the LCL PANDA network of the Yoruba data set began with
#    "hhttps://", and the IPSC-CM PANDA row had no reference link (its two sister rows have it).
# 3. GTEx samples of the nine tissues and cell lines that have no single-sample networks:
#    every row carried the link of a file that was never made, and the size "369 MB". The pages
#    do not show these as buttons, but the links were in the data embedded in the page.
from django.db import migrations

GEO_FOLDER = 'https://granddb.s3.amazonaws.com/cancer/colon_cancer/networks/lioness/'
GEO_OLD_SHARED = GEO_FOLDER + 'Colon_cancer_sample_GSM358343.csv'   # what 1,192 rows held
GEO_OLD_OWN = ('GSM358341', 'GSM358343')                            # the two rows that were right

LCL_NETWORK = 'https://granddb.s3.us-east-2.amazonaws.com/cells/networks/LCL/PANDA_LCL_Yoruba.csv'
CM_NETWORK = 'https://granddb.s3.us-east-2.amazonaws.com/cells/networks/CM/PANDA_CM_Yoruba.csv'
YORUBA_REFERENCE = 'https://genome.cshlp.org/content/32/3/524.short'

SAMPLE_FOLDER = 'https://granddb.s3.amazonaws.com/tissues/networks/lioness/singleSample/'
# grdid of the sample rows: the name the never-made file was given in the link
NO_SAMPLE_NETWORKS = {
    'Lymphoblastoid_cell_line_tissue': 'Lymphoblastoid_cell_line_tissue',
    'Fibroblast_cell_line_tissue': 'Fibroblast_cell_line_tissue',
    'Kidney_cortex_tissue': 'Kidney_tissue',
    'Minor_salivary_gland_tissue': 'Minor_salivary_gland_tissue',
    'Ovary_tissue': 'Ovary_tissue',
    'Prostate_tissue': 'Prostate_tissue',
    'Testis_tissue': 'Testis_tissue',
    'Uterus_tissue': 'Uterus_tissue',
    'Vagina_tissue': 'Vagina_tissue',
}
OLD_SAMPLE_SIZE = '369 MB'


def forwards(apps, schema_editor):
    Geosample = apps.get_model('grandapp', 'Geosample')
    for row in Geosample.objects.exclude(sample='All'):
        link = GEO_FOLDER + 'Colon_cancer_sample_' + row.sample + '.csv'
        if row.link != link:
            row.link = link
            row.save(update_fields=['link'])

    Celllanding = apps.get_model('grandapp', 'Celllanding')
    Celllanding.objects.filter(network='h' + LCL_NETWORK).update(network=LCL_NETWORK)
    Celllanding.objects.filter(network=CM_NETWORK, refs='').update(refs=YORUBA_REFERENCE)

    Tissuesample = apps.get_model('grandapp', 'Tissuesample')
    Tissuesample.objects.filter(grdid__in=list(NO_SAMPLE_NETWORKS)).exclude(sampleid='All').update(link='', size='')


def backwards(apps, schema_editor):
    Geosample = apps.get_model('grandapp', 'Geosample')
    Geosample.objects.exclude(sample='All').exclude(sample__in=GEO_OLD_OWN).update(link=GEO_OLD_SHARED)

    Celllanding = apps.get_model('grandapp', 'Celllanding')
    Celllanding.objects.filter(network=LCL_NETWORK).update(network='h' + LCL_NETWORK)
    Celllanding.objects.filter(network=CM_NETWORK, refs=YORUBA_REFERENCE).update(refs='')

    Tissuesample = apps.get_model('grandapp', 'Tissuesample')
    for grdid, name in NO_SAMPLE_NETWORKS.items():
        for row in Tissuesample.objects.filter(grdid=grdid).exclude(sampleid='All'):
            row.link = SAMPLE_FOLDER + name + '_sample_' + row.sampleid + '.csv'
            row.size = OLD_SAMPLE_SIZE
            row.save(update_fields=['link', 'size'])


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0266_remove_result_druglink'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
