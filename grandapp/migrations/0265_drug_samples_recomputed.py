# Data update: the drug samples were recomputed on 2026-12-19. Their expression signatures
# and their TF and gene targeting scores were replaced on S3 (the three tables of all
# samples and the per-sample files under drugs/drugNetwork/PANDA/TFsig/ and genesig/), and
# the numbers the drug pages derive from them change with them:
#
#   Drugsample   infl, difftar, difftargenes, diffexp, diffexpgenes   173,013 samples
#   Druglanding  avgtftar, avggenetar                                 2,858 drugs
#
# The values, and the ones they replace, are in data/0265_drug_samples.csv.gz (keyed by
# signature id) and data/0265_drugs.csv.gz (keyed by drug name). Rows are matched by those
# keys, so a row the files do not list is left alone; that includes the 'All' row of each
# drug, which carries none of these numbers. Reversing the migration puts the previous
# values back.
import csv
import gzip
import os

from django.db import migrations

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
SAMPLE_FIELDS = ('infl', 'difftar', 'difftargenes', 'diffexp', 'diffexpgenes')
DRUG_FIELDS = ('avgtftar', 'avggenetar')


def table(name, key):
    with gzip.open(os.path.join(DATA, name), 'rt', newline='') as f:
        return {row[key]: row for row in csv.DictReader(f)}


def write(apps, schema_editor, model, key, fields, data, prefix, convert=str):
    """Set fields of the rows of model whose key is listed in data, from the columns of data
    that start with prefix ('' for the new values, 'old_' for the previous ones).

    One UPDATE per row by primary key, sent with executemany: the ORM's bulk_update takes
    minutes for this many rows and would hold the database's write lock that long.
    """
    connection = schema_editor.connection
    Model = apps.get_model('grandapp', model)
    quote = connection.ops.quote_name
    ids = dict(Model.objects.using(connection.alias).values_list(key, 'id'))
    rows = [[convert(new[prefix + field]) for field in fields] + [ids[name]]
            for name, new in table(data, key).items() if name in ids]
    sql = 'UPDATE %s SET %s WHERE %s = %%s' % (
        quote(Model._meta.db_table),
        ', '.join('%s = %%s' % quote(Model._meta.get_field(field).column) for field in fields),
        quote(Model._meta.pk.column))
    with connection.cursor() as cursor:
        cursor.executemany(sql, rows)
    return len(rows)


def write_all(apps, schema_editor, prefix):
    return (write(apps, schema_editor, 'Drugsample', 'sig_id', SAMPLE_FIELDS,
                  '0265_drug_samples.csv.gz', prefix),
            write(apps, schema_editor, 'Druglanding', 'drug', DRUG_FIELDS,
                  '0265_drugs.csv.gz', prefix, convert=float))


def set_recomputed(apps, schema_editor):
    print('\n  drug samples set: %d; drugs set: %d' % write_all(apps, schema_editor, ''))


def set_previous(apps, schema_editor):
    write_all(apps, schema_editor, 'old_')


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0264_pancreas_lioness_sizes'),
    ]

    operations = [
        migrations.RunPython(set_recomputed, set_previous),
    ]
