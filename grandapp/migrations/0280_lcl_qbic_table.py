# The EGRET entry of LCL named the QBiC table of the cell lines GM12878 and K562.  Its networks were
# computed from a table of their own, which the bucket now holds next to those of the two other cell
# types of the study.  The Code button of the six entries of the study leads to the script with its
# notes brought up to date (what was checked); the code of the script is the same.
from django.db import migrations

BLOB = 'https://github.com/QuackenbushLab/grand/blob/%s/src/builddbDf/cells/reproduceEgretBanovich.R'
BEFORE = BLOB % '85218ab6b39d17f43e3a41c35be4bbf745a2b2ff'
AFTER = BLOB % '71d03a3fce4513a6119e3344d8411fdb8646de24'
QBIC = 'https://granddb.s3.us-east-2.amazonaws.com/cells/qbic/%s_allModels_smart1.txt'
CELL_LINES = QBIC % 'qbic_eQTLS_GM12878_K562_finalEGRET_v1_06302020'
LCL = QBIC % 'qbic_banovich_LCL'

# table, entries, field, value before, value after
CHANGES = [
    ('Celllanding', [39], 'qbic', CELL_LINES, LCL),
    ('Celllanding', [35, 36, 37, 38, 39, 40], 'script', BEFORE, AFTER),
]


def change(before, after):
    def run(apps, schema_editor):
        for table, entries, field, *values in CHANGES:
            rows = apps.get_model('grandapp', table).objects.filter(id__in=entries, **{field: values[before]})
            rows.update(**{field: values[after]})
    return run


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0279_reproduce_scripts'),
    ]

    operations = [
        migrations.RunPython(change(0, 1), change(1, 0)),
    ]
