# Data fix: the entry of the pancreatic cancer networks of the gene targeting study (150 TCGA
# samples, Weighill et al.) on the Pancreas cancer page.
#   - The networks were recomputed on 2026-12-18 with netZooR 1.6.1; the entry still gave 0.9.
#   - The entry linked a PPI network and a motif prior that these networks were not built from:
#     the PPI network of the GTEx tissues (644 TFs) and the motif prior of the colon cancer
#     networks (gene symbols). The networks have 661 TFs and 3,214 genes, with Ensembl gene ids.
#     They were built from ppi_GTEx.txt (661 TFs) and motif_prior.txt (661 TFs, 1,000 genes),
#     the two input files of the netbook that the entry names as its script; with the 2,290 genes
#     of the expression file (76 shared) they give the 3,214 genes.
# This sets the release and the two links. The reverse puts the old values back.
from django.db import migrations

NETBOOK = 'https://netzoo.s3.us-east-2.amazonaws.com/netbooks/netZooR/lioness_tcga_targeting_netbook/'

OLD = {
    'netzooRel': '0.9',
    'ppi': 'https://granddb.s3.amazonaws.com/tissues/ppi/tissues_ppi.txt',
    'motif': 'https://granddb.s3.amazonaws.com/cancer/colon_cancer/cancer_colon_motif.txt',
}
NEW = {
    'netzooRel': '1.6.1',
    'ppi': NETBOOK + 'ppi_GTEx.txt',
    'motif': NETBOOK + 'motif_prior.txt',
}


def entry(apps):
    Cancerlanding = apps.get_model('grandapp', 'Cancerlanding')
    return Cancerlanding.objects.filter(
        cancer='Pancreas cancer', tool='PANDA-LIONESS', netzoo='netZooR',
        expression__endswith='/cancer/pancreas_cancer/pdac_expression_sd_log_04.txt')


def forwards(apps, schema_editor):
    n = entry(apps).filter(**OLD).update(**NEW)
    print('\n  pancreatic cancer targeting networks: %d entry updated' % n)


def backwards(apps, schema_editor):
    entry(apps).filter(**NEW).update(**OLD)


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0268_clear_drug_network_links'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
