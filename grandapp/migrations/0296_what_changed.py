"""Every network of version 2 says in one line what changed, which the version history shows.

The motif prior and the PPI network of these networks are those of version 1.  In the sets of sample networks the table of all
samples was right in version 1, so the line says "in the sample files"; for the pancreatic cancer networks it was made again too.
"""
from django.db import migrations, models

SAME, SAMPLES = ' Same motif and PPI.', ' in the sample files'
EDGES = 'Corrected the TF and the gene of each edge weight'
NAMES = 'Corrected %s of the %s gene names'
COLON = {'TCGA': NAMES % ('3,628', '12,817'), 'GEO': NAMES % ('54', '12,817')}

# table, the entries of version 2, what changed
CHANGES = [
    ('Tissuelanding', {'tool': 'PANDA'}, EDGES + '.' + SAME),
    ('Tissuelanding', {'tool': 'PUMA'}, 'Corrected the miRNA and the gene of each edge weight. Same miRNA targets.'),
    ('Tissuelanding', {'tool': 'PANDA-LIONESS'}, EDGES + SAMPLES + '.' + SAME),
    ('Cancerlanding', {'tcgacode': 'GBM', 'tool': 'PANDA-LIONESS'}, EDGES + SAMPLES + '.' + SAME),
    ('Cancerlanding', {'tcgacode': 'GBM', 'tool': 'PANDA'}, NAMES % ('31', '10,701') + '.' + SAME),
    ('Cancerlanding', {'tcgacode': 'PAAD'}, 'Computed again with netZooR 1.6.1, after a correction in LIONESS.' + SAME),
    ('Cancerlanding', {'tool': 'BONOBO'}, 'Completed 21 of the 101 networks, which were empty or cut off.'),
    ('Celllanding', {'tool': 'DRAGON'}, 'Computed again with the correct cell line for each miRNA sample.'),
    ('Druglanding', {}, 'Computed again with the correct expression data for each drug.' + SAME),
] + [('Cancerlanding', {'tcgacode': 'COAD', 'dataset': data, 'tool': tool}, names + where + '.' + SAME)
     for data, names in COLON.items() for tool, where in (('PANDA', ''), ('PANDA-LIONESS', SAMPLES))]


def fill(apps, schema_editor):
    alias = schema_editor.connection.alias
    for table, entries, change in CHANGES:
        apps.get_model('grandapp', table).objects.using(alias).filter(version=2, **entries).update(versionChange=change)


class Migration(migrations.Migration):

    dependencies = [('grandapp', '0295_history')]

    operations = [migrations.AddField(table, 'versionChange', models.CharField(blank=True, default='', max_length=200))
                  for table in ('celllanding', 'druglanding', 'tissuelanding', 'cancerlanding')] + [
                  migrations.RunPython(fill, migrations.RunPython.noop)]
