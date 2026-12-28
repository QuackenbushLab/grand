# Uploaded networks ("Upload your network"): the record of an upload now says when it arrived, what
# the visitor called the file and how many regulators and genes it holds, and the number in its
# address may be larger than a 32-bit integer.
#
# The uploads already on the server keep their files and their addresses.  Their date is taken from
# the file (its last change, which for an upload is its arrival) and their name from the file's
# name; the numbers of regulators and genes stay 0, which the page shows as unknown.
import datetime
import os

import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


def describe(apps, schema_editor):
    Document = apps.get_model('grandapp', 'Document')
    for record in Document.objects.all():
        stored = str(record.docfile or '')
        path   = os.path.join(settings.MEDIA_ROOT, stored)
        record.name = os.path.basename(stored)[:255]
        if stored and os.path.isfile(path):
            record.uploaded = datetime.datetime.fromtimestamp(os.path.getmtime(path), datetime.timezone.utc)
        record.save(update_fields=['name', 'uploaded'])


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0270_tcga_2024_network_dimensions'),
    ]

    operations = [
        migrations.AlterField(
            model_name='document',
            name='idd',
            field=models.BigIntegerField(db_index=True),
        ),
        migrations.AddField(
            model_name='document',
            name='name',
            field=models.CharField(default='', max_length=255),
        ),
        migrations.AddField(
            model_name='document',
            name='uploaded',
            field=models.DateTimeField(default=django.utils.timezone.now),
        ),
        migrations.AddField(
            model_name='document',
            name='rows',
            field=models.IntegerField(default=0),
        ),
        migrations.AddField(
            model_name='document',
            name='cols',
            field=models.IntegerField(default=0),
        ),
        migrations.RunPython(describe, migrations.RunPython.noop),
    ]
