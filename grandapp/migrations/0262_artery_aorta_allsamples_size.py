# Data fix: Artery_Aorta_AllSamples.csv had never been uploaded to S3. It was rebuilt from
# the 247 aorta single-sample networks; the file is 91,828,790,568 bytes, i.e. 86 GB in the
# binary units the site uses for the other bulk files.
from django.db import migrations

LINK = 'https://granddb.s3.amazonaws.com/tissues/networks/lioness/Artery_Aorta_AllSamples.csv'


def set_size(apps, schema_editor):
    Tissuesample = apps.get_model('grandapp', 'Tissuesample')
    Tissuesample.objects.using(schema_editor.connection.alias).filter(
        link=LINK, sampleid='All').update(size='86 GB')


def restore_size(apps, schema_editor):
    Tissuesample = apps.get_model('grandapp', 'Tissuesample')
    Tissuesample.objects.using(schema_editor.connection.alias).filter(
        link=LINK, sampleid='All').update(size='82 GB')


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0261_fix_heart_left_ventricle_link'),
    ]

    operations = [
        migrations.RunPython(set_size, restore_size),
    ]
