# The Precision column gets its values from the entries: the precision the tool was run with.  The pages said D, double
# precision, for every tissue, cancer and cell line network, and S for the small molecules.  The networks computed with
# netZooPy were run in single precision too, but for the DRAGON one:
#   - the lung networks of men and of women (release 0.9.10), whose authors ran them on a GPU;
#   - the ten sets of TCGA of 2024 and their aggregate networks (0.9.13), as tcga-data-nf runs PANDA and LIONESS;
#   - the BONOBO networks of breast cancer and of thyroid (0.10.0), whose default it is.  BONOBO applies it to the
#     expression table and computes from it in double precision, so the numbers of these files have more digits.
# The script behind the Code buttons of the lung networks computes in single precision by default since the commit
# their links now name.
from django.db import migrations, models

SINGLE = [('Tissuelanding', {'netzoo': 'netZooPy', 'netzooRel__in': ['0.9.10', '0.10.0']}),
          ('Cancerlanding', {'netzoo': 'netZooPy', 'netzooRel__in': ['0.9.10', '0.9.13', '0.10.0']})]

SCRIPT = 'https://github.com/QuackenbushLab/grand/blob/%s/src/builddbDf/reproduceLungNetworks.py'
BEFORE = SCRIPT % 'e2408c7dbb6b5385b6a5eb69c5324b08b27f256c'
AFTER  = SCRIPT % 'edb83dd48e30bb484f0daa9c5eb7e7e5d80414d9'


def link(apps, before, after):
    for table in ('Tissuelanding', 'Cancerlanding'):
        apps.get_model('grandapp', table).objects.filter(script=before).update(script=after)


def forward(apps, schema_editor):
    for table, which in SINGLE:
        apps.get_model('grandapp', table).objects.filter(**which).update(precision='S')
    link(apps, BEFORE, AFTER)


def backward(apps, schema_editor):
    link(apps, AFTER, BEFORE)


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0284_lung_networks'),
    ]

    operations = [
        *(migrations.AddField(table, 'precision', models.CharField(default=default, max_length=1))
          for table, default in (('tissuelanding', 'D'), ('cancerlanding', 'D'), ('celllanding', 'D'), ('druglanding', 'S'))),
        migrations.RunPython(forward, backward),
    ]
