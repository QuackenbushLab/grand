# The table of the cancer page named the tissue of thyroid carcinoma "Thryoid".
from django.db import migrations


def correct(apps, schema_editor):
    apps.get_model('grandapp', 'Cancer').objects.filter(tissue='Thryoid').update(tissue='Thyroid')


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0274_cclemap_gene_search'),
    ]

    operations = [
        migrations.RunPython(correct, migrations.RunPython.noop),
    ]
