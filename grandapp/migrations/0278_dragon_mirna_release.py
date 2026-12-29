# The DRAGON miRNA network of the cell lines was computed again in December 2026 with
# netZooPy 0.11.0 (src/builddbDf/cells/generatemirnadragon.py); it was first made with 0.8.
from django.db import migrations


def release(new, old):
    def run(apps, schema_editor):
        entries = apps.get_model('grandapp', 'Celllanding').objects
        entries.filter(tool='DRAGON', netzoo='netZooPy', netzooRel=old).update(netzooRel=new)
    return run


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0277_otter_netzoom_release'),
    ]

    operations = [
        migrations.RunPython(release('0.11.0', '0.8'), release('0.8', '0.11.0')),
    ]
