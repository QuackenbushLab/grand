# Repairs in the tables of phenotypic variables of four pages:
#   - K562 and GM12878: the 130 samples of GTEx were listed twice, once with the variables of the sample and once with
#     those of the donor (124 of them).  Now one row for each, with the values of GTEx v7, where the samples are from; the
#     mean coverage, which v7 does not give, is that of v6;
#   - breast cancer, TCGA: 13 samples were listed two or three times, one of them the second time as "(duplicate)"; the
#     row with the network stays;
#   - breast cancer, GEO: two samples without a subtype had their TP53 status in its place;
#   - glioblastoma: the number in the name of the array went up from sample to sample (HG-U133, HG-U134, HG-U135 ...),
#     and the Human Exon 1.0 ST array had a number that is not in its name.
import csv
import os

from django.db import migrations

SAMPLES = os.path.join(os.path.dirname(__file__), 'data', '0282_gtex_v7_lcl.csv')


def repair(apps, schema_editor):
    Sample = apps.get_model('grandapp', 'Tissuesampleegret')
    with open(SAMPLES, newline='') as table:
        samples = [Sample(cleanname=row['sampleid'].replace('-', '_'), tissueid='cells_ebv-transformed_lymphocytes', **row)
                   for row in csv.DictReader(table)]
    Sample.objects.all().delete()
    Sample.objects.bulk_create(samples)

    Breast, seen, doubles = apps.get_model('grandapp', 'Breastsample'), set(), []
    for row in Breast.objects.order_by('-ss', 'id'):
        sample = row.sample.removesuffix(' (duplicate)')
        if sample in seen:
            doubles.append(row.id)
        elif sample != row.sample:
            row.sample = sample
            row.save()
        seen.add(sample)
    Breast.objects.filter(id__in=doubles).delete()

    for sample in apps.get_model('grandapp', 'Gse197sample').objects.filter(mutation__startswith='death status'):
        sample.subtype, sample.mutation = '-', sample.subtype
        sample.save()

    apps.get_model('grandapp', 'Ggbmd1sample').objects.update(platform='Affymetrix HG-U133')
    apps.get_model('grandapp', 'Ggbmd2sample').objects.update(platform='Affymetrix Human Exon 1.0 ST')


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0281_publication_links'),
    ]

    operations = [
        migrations.RunPython(repair, migrations.RunPython.noop),
    ]
