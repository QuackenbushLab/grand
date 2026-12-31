# The sizes of the network files of the 193 pancreas samples of GTEx, as they are in the bucket: 146 to 148 MB, not the
# 369 MB of the files that were there before.
import csv
import os

from django.db import migrations

SIZES = os.path.join(os.path.dirname(__file__), 'data', '0288_pancreas_sizes.csv')
BEFORE = '369 MB'


def samples(apps):
    return apps.get_model('grandapp', 'Tissuesample').objects.filter(grdid='Pancreas_tissue')


def forward(apps, schema_editor):
    with open(SIZES, newline='') as handle:
        for row in csv.DictReader(handle):
            samples(apps).filter(sampleid=row['sample'], size=BEFORE).update(size=row['MB'] + ' MB')


def backward(apps, schema_editor):
    with open(SIZES, newline='') as handle:
        samples(apps).filter(sampleid__in=[row['sample'] for row in csv.DictReader(handle)]).update(size=BEFORE)


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0287_genotype_specific'),
    ]

    operations = [
        migrations.RunPython(forward, backward),
    ]
