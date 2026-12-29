# The Code button of an entry leads to what computes its network.  For these entries it led to a
# notebook that does not: the BONOBO notebook is the tutorial on yeast, and the EGRET notebook
# analyses finished networks.  They now lead to scripts of src/builddbDf that compute the networks
# from the inputs the entries name (README.md there, "The scripts behind the Code buttons").  The
# addresses name a commit, so that each keeps the script as it was checked.  The two EGRET entries
# of the cell lines GM12878 and K562 have a script of their own: each reads another genotype file.
# The EGRET entry of iPSC-CM named the expression table of LCL; the PANDA entry of the same cell
# type names the table that both networks were computed from.
from django.db import migrations

CODE = 'https://github.com/QuackenbushLab/grand/blob/85218ab6b39d17f43e3a41c35be4bbf745a2b2ff/src/builddbDf/'
CELL_LINES = 'https://github.com/QuackenbushLab/grand/blob/0050279fc5381a28bbc9f2e38524cad7f0c6522f/src/builddbDf/'
NETBOOKS = 'https://github.com/netZoo/netbooks/blob/main/netbooks/'
BONOBO = NETBOOKS + 'netZooPy/bonobo_netbook.ipynb'
EGRET = NETBOOKS + 'netZooR/egret_banovich_netbook.ipynb'
EXPRESSION = 'https://granddb.s3.us-east-2.amazonaws.com/cells/expression/banovich_%s_expression.csv'

# table, entries, field, value before, value after
CHANGES = [
    ('Tissuelanding', [144], 'script', BONOBO, CODE + 'tissues/reproduceBonoboThyroid.py'),
    ('Cancerlanding', [11], 'script', BONOBO, CODE + 'cancer/bonobo/reproduceBonoboBreast.py'),
    ('Celllanding', [35, 36, 37, 38, 39, 40], 'script', EGRET, CODE + 'cells/reproduceEgretBanovich.R'),
    ('Celllanding', [41, 42], 'script', EGRET, CELL_LINES + 'cells/reproduceEgretCellLines.R'),
    ('Celllanding', [37], 'expression', EXPRESSION % 'LCL', EXPRESSION % 'iPSC-CM'),
]


def change(before, after):
    def run(apps, schema_editor):
        for table, entries, field, *values in CHANGES:
            rows = apps.get_model('grandapp', table).objects.filter(id__in=entries, **{field: values[before]})
            rows.update(**{field: values[after]})
    return run


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0278_dragon_mirna_release'),
    ]

    operations = [
        migrations.RunPython(change(0, 1), change(1, 0)),
    ]
