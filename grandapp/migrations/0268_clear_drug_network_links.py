# Data fix: the "network" field of the small-molecule table held one address per compound,
# https://granddb.s3.amazonaws.com/drugs/drugNetwork/PANDA/<compound>.csv, and none of the 2,858
# addresses leads to a file. The field is returned by the drug API and is not shown on any page.
# It is cleared; the reverse rebuilds each address from the compound name.
from django.db import migrations

PREFIX = 'https://granddb.s3.amazonaws.com/drugs/drugNetwork/PANDA/'


def forwards(apps, schema_editor):
    Druglanding = apps.get_model('grandapp', 'Druglanding')
    Druglanding.objects.exclude(network='').update(network='')


def backwards(apps, schema_editor):
    Druglanding = apps.get_model('grandapp', 'Druglanding')
    for row in Druglanding.objects.filter(network=''):
        row.network = PREFIX + row.drug + '.csv'
        row.save(update_fields=['network'])


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0267_fix_sample_links'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
