"""The lung networks built separately for men and for women (Saha et al., Biology of Sex Differences
2024 and npj Aging 2025): their samples and their entries on the Lung tissue page and on the Lung
adenocarcinoma page.

The two files of migrations/data are written by src/builddbDf/lungSiteTables.py from what the
conversion of the networks recorded (src/builddbDf/convertLungNetworks.py) and from what the
sources publish about their samples.
"""
import csv
import gzip
import json
import os

from django.db import migrations

DATA = os.path.join(os.path.dirname(__file__), 'data')
SETS = ('gtex_2023_08', 'gtex_2023_02', 'lgrc', 'tcga_2023_08', 'tcga_2023_02', 'gse68465_2023_08',
        'gse68465_2023_01', 'gis031')
CARDS = ['#card' + name for name in SETS]


def add(apps, schema_editor):
    Lungsample = apps.get_model('grandapp', 'Lungsample')
    with gzip.open(os.path.join(DATA, '0284_lung_samples.csv.gz'), 'rt', newline='') as handle:
        samples = [Lungsample(**row) for row in csv.DictReader(handle)]
    remove(apps, schema_editor)
    Lungsample.objects.bulk_create(samples, batch_size=500)
    with open(os.path.join(DATA, '0284_lung_entries.json')) as handle:
        entries = json.load(handle)
    for table, rows in (('Tissuelanding', entries['tissues']), ('Cancerlanding', entries['cancers'])):
        model = apps.get_model('grandapp', table)
        for row in rows:
            model.objects.create(**row)


def remove(apps, schema_editor):
    apps.get_model('grandapp', 'Lungsample').objects.all().delete()
    apps.get_model('grandapp', 'Tissuelanding').objects.filter(cardtissue__in=CARDS).delete()
    apps.get_model('grandapp', 'Cancerlanding').objects.filter(cardref__in=CARDS).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0283_lung_samples'),
    ]

    operations = [
        migrations.RunPython(add, remove),
    ]
