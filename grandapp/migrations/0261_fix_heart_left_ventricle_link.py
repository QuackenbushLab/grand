# Data fix: the "All samples" download for Heart left ventricle pointed to a misspelled
# S3 key (Ventricule), which returns 403. The file exists as Heart_Left_Ventricle_AllSamples.csv.
from django.db import migrations

PREFIX = 'https://granddb.s3.amazonaws.com/tissues/networks/lioness/'
WRONG = PREFIX + 'Heart_Left_Ventricule_AllSamples.csv'
RIGHT = PREFIX + 'Heart_Left_Ventricle_AllSamples.csv'


def fix_link(apps, schema_editor):
    Tissuesample = apps.get_model('grandapp', 'Tissuesample')
    Tissuesample.objects.using(schema_editor.connection.alias).filter(link=WRONG).update(link=RIGHT)


def restore_link(apps, schema_editor):
    Tissuesample = apps.get_model('grandapp', 'Tissuesample')
    Tissuesample.objects.using(schema_editor.connection.alias).filter(
        grdid='Heart_left_ventricle_tissue', sampleid='All', link=RIGHT).update(link=WRONG)


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0260_usagecounter'),
    ]

    operations = [
        migrations.RunPython(fix_link, restore_link),
    ]
