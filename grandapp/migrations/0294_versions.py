"""Every entry has the version of its networks, and the day the files of this version were added to the bucket.

The days are those the bucket has for the files.  Version 2 are the networks whose files were corrected in
December 2026, which the notes of release 1.8.5 list; the others are version 1.  Where files that were missing
from a set were added later, the set keeps the day of the others.
"""
import datetime

from django.db import migrations, models

GTEX = {'dataset': 'GTEx', 'subset': ''}

# table, the entries, version, day
VERSIONS = [
    ('Tissuelanding', dict(GTEX, tool__in=['PANDA', 'PUMA']), 2, '2026-12-18'),
    ('Tissuelanding', dict(GTEX, tool='PANDA-LIONESS'), 1, '2021-01-26'),
    ('Tissuelanding', dict(GTEX, tool='PANDA-LIONESS', tissue='Pancreas'), 2, '2026-12-18'),
    ('Tissuelanding', {'tool': 'BONOBO-PANDA'}, 1, '2024-08-08'),
    ('Tissuelanding', {'subset__in': ['male', 'female', 'by sex']}, 1, '2026-12-30'),               # the lung networks by sex
    ('Cancerlanding', {'tool': 'OTTER'}, 1, '2021-01-26'),
    ('Cancerlanding', {'netzoo': 'netZooR', 'netzooRel': '0.9'}, 1, '2021-05-03'),                  # cancer/aggnets/
    ('Cancerlanding', {'netzoo': 'netZooPy', 'netzooRel': '0.9.13', 'tool': 'PANDA'}, 1, '2024-11-19'),
    ('Cancerlanding', {'netzoo': 'netZooPy', 'netzooRel': '0.9.13', 'tool': 'PANDA-LIONESS'}, 1, '2024-11-29'),
    ('Cancerlanding', {'subset__in': ['male', 'female', 'by sex']}, 1, '2026-12-30'),
    ('Cancerlanding', {'tcgacode': 'COAD', 'netzoo': 'netZooM'}, 2, '2026-12-19'),
    ('Cancerlanding', {'tcgacode': 'GBM', 'tool': 'PANDA', 'dataset': 'TCGA'}, 2, '2026-12-19'),
    ('Cancerlanding', {'tcgacode': 'GBM', 'tool': 'PANDA', 'dataset': 'GGN'}, 1, '2021-02-22'),
    ('Cancerlanding', {'tcgacode': 'GBM', 'tool': 'PANDA-LIONESS'}, 2, '2026-12-18'),
    ('Cancerlanding', {'tcgacode': 'PAAD', 'netzoo': 'netZooR'}, 2, '2026-12-18'),
    ('Cancerlanding', {'tool': 'BONOBO'}, 2, '2026-12-19'),
    ('Celllanding', {'tool': 'LIONESS'}, 1, '2021-03-25'),
    ('Celllanding', {'tool': 'DRAGON'}, 2, '2026-12-29'),
    ('Celllanding', {'cancerref__in': ['k562', 'gm12878']}, 1, '2022-02-21'),
    ('Celllanding', {'cancerref__in': ['ipsc', 'cm', 'lcl']}, 1, '2022-03-29'),
    ('Druglanding', {}, 2, '2026-12-19'),
]


def fill(apps, schema_editor):
    alias = schema_editor.connection.alias
    for table, entries, version, day in VERSIONS:
        apps.get_model('grandapp', table).objects.using(alias).filter(**entries).update(
            version=version, versionDate=datetime.date.fromisoformat(day))


class Migration(migrations.Migration):

    dependencies = [('grandapp', '0293_query_names')]

    operations = [operation for table in ('celllanding', 'druglanding', 'tissuelanding', 'cancerlanding') for operation in (
        migrations.AddField(table, 'version', models.IntegerField(default=1)),
        migrations.AddField(table, 'versionDate', models.DateField(blank=True, null=True)))] + [
        migrations.RunPython(fill, migrations.RunPython.noop)]
