# One PubChem identifier for each compound that has a page, where the Drug Repurposing Hub and CLUE
# describe the same molecule (grandapp/compounds.py); none where they describe different ones.  Of the
# 2,858 compounds, 159 change: 60 gain the identifier only CLUE has, among them ABC-294640, whose page
# showed none while the result tables of CLUEreg showed one, and 99 lose the one the hub has because
# CLUE's record is another molecule.  The table is written by src/builddbDf/drugs/pubchemIds.py.
import csv
import os

from django.db import migrations

IDS = os.path.join(os.path.dirname(__file__), 'data', '0291_pubchem_ids.csv')
NONE = 'NaN'            # what the pages show no link for


def rows():
    with open(IDS, newline='') as handle:
        return list(csv.DictReader(handle))


def compounds(apps):
    return apps.get_model('grandapp', 'Drugdesc').objects


def forward(apps, schema_editor):
    for row in rows():
        compounds(apps).filter(pert_iname=row['compound']).update(pubchem_cid=row['pubchem_cid'] or NONE)


def backward(apps, schema_editor):
    for row in rows():
        compounds(apps).filter(pert_iname=row['compound']).update(pubchem_cid=row['hub'] or NONE)


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0290_cluereg_zscore'),
    ]

    operations = [
        migrations.RunPython(forward, backward),
    ]
