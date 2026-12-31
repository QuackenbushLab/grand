# The list of cell lines has a third type of network besides aggregate and single-sample: genotype-specific, for the
# networks of EGRET.  K562 and GM12878 have only those, and named their method twice.
from django.db import migrations

BOTH, ONLY = ['LCL', 'IPSC', 'IPSC-Cardiomyocyte'], ['K562', 'GM12878']


def forward(apps, schema_editor):
    rows = apps.get_model('grandapp', 'Cellpage').objects
    rows.filter(tissue__in=BOTH).update(typenet='aggregate, genotype-specific')
    rows.filter(tissue__in=ONLY).update(typenet='genotype-specific', method2='')


def backward(apps, schema_editor):
    rows = apps.get_model('grandapp', 'Cellpage').objects
    rows.filter(tissue__in=BOTH + ONLY).update(typenet='aggregate')
    rows.filter(tissue__in=ONLY).update(method2='EGRET')


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0286_prior_and_method_links'),
    ]

    operations = [
        migrations.RunPython(forward, backward),
    ]
