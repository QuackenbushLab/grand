# Data fix: the entries of the ten TCGA data sets added in 2024 (PANDA and PANDA-LIONESS networks
# made with tcga-data-nf, netZooPy 0.9.13) all stated 21,315 genes, the number of the prostate
# set, and the two kidney entries stated 512 samples, the number of the lung adenocarcinoma set.
# Each data set has its own gene list. The numbers below were read from the published files:
#   genes    the header of the aggregate network cancer/aggnets/networks/panda_tcga_<code>.csv
#            and the shape of a sample network cancer/<name>_cancer/lioness_tcga_<code>/*.h5
#            (997 TFs by this number of genes; the two agree for every set)
#   samples  the header of the expression file and the number of sample networks of the set
# The reverse puts the old numbers back.
from django.db import migrations

OLD_GENES = 21315
GENES = {
    'BRCA': 21930, 'COAD': 21621, 'KIRC': 21533, 'LIHC': 19729, 'LUAD': 22320,
    'LUSC': 22467, 'PAAD': 21748, 'PRAD': 21315, 'SKCM': 21258, 'STAD': 21896,
}
SAMPLES = {'KIRC': (512, 520)}   # tcgacode: (old, new)


def entries(apps, code):
    Cancerlanding = apps.get_model('grandapp', 'Cancerlanding')
    return Cancerlanding.objects.filter(tcgacode=code, netzoo='netZooPy', netzooRel='0.9.13', tfs=997)


def forwards(apps, schema_editor):
    n = 0
    for code, genes in GENES.items():
        n += entries(apps, code).filter(genes=OLD_GENES).exclude(genes=genes).update(genes=genes)
    for code, (old, new) in SAMPLES.items():
        n += entries(apps, code).filter(samples=old).update(samples=new)
    print('\n  2024 TCGA entries: %d values corrected' % n)


def backwards(apps, schema_editor):
    for code, genes in GENES.items():
        entries(apps, code).filter(genes=genes).update(genes=OLD_GENES)
    for code, (old, new) in SAMPLES.items():
        entries(apps, code).filter(samples=new).update(samples=old)


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0269_pancreas_targeting_networks_entry'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
