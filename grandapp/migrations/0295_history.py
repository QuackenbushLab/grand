"""The networks of version 2 have their version 1 in their history, which the tables open below the version of an entry.

The days are those the bucket had for the files of version 1.  For the colon cancer and the glioblastoma networks it is the
month in which the site got them, with releases 0.9 and 1.0.
"""
from django.db import migrations, models

# table, the entries, the day of version 1
FIRST = [
    ('Tissuelanding', {'dataset': 'GTEx'}, '2021-01-26'),
    ('Cancerlanding', {'tcgacode': 'COAD'}, '2021-01'),
    ('Cancerlanding', {'tcgacode': 'GBM'}, '2021-02'),
    ('Cancerlanding', {'tcgacode': 'PAAD'}, '2021-03-06'),
    ('Cancerlanding', {'tool': 'BONOBO'}, '2024-07-23'),
    ('Celllanding', {'tool': 'DRAGON'}, '2021-05-07'),
    ('Druglanding', {}, '2021-01-26'),
]


def fill(apps, schema_editor):
    alias = schema_editor.connection.alias
    for table, entries, day in FIRST:
        apps.get_model('grandapp', table).objects.using(alias).filter(version=2, **entries).update(history=[{'version': 1, 'date': day}])


class Migration(migrations.Migration):

    dependencies = [('grandapp', '0294_versions')]

    operations = [migrations.AddField(table, 'history', models.JSONField(blank=True, default=list))
                  for table in ('celllanding', 'druglanding', 'tissuelanding', 'cancerlanding')] + [
                  migrations.RunPython(fill, migrations.RunPython.noop)]
