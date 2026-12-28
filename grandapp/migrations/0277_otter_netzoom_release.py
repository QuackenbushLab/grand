# The three OTTER networks (breast, cervix, liver) were said to come from netZooM 0.5.1.  The
# `otter` of that release does not give them; the one of release 0.5.2 gives the liver and the
# breast network on the published inputs (src/builddbDf/README.md has the comparison).
from django.db import migrations


def release(new, old):
    def run(apps, schema_editor):
        entries = apps.get_model('grandapp', 'Cancerlanding').objects
        entries.filter(tool='OTTER', netzoo='netZooM', netzooRel=old).update(netzooRel=new)
    return run


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0276_cluereg_own_compound'),
    ]

    operations = [
        migrations.RunPython(release('0.5.2', '0.5.1'), release('0.5.1', '0.5.2')),
    ]
