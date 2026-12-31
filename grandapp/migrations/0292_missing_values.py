"""The results and the samples kept in the database say nothing where CLUE says -666.

CLUE writes -666 in the compound table and in the sample table of LINCS where it has no value, and the
result pages of CLUEreg printed it as it stands: caffeine's PubChem column read -666, where the identifier
is simply not in CLUE's table.  The pages take it for a missing value from now on (grandapp/compounds.py);
this empties the rows that were kept before that.
"""
from django.db import migrations

EMPTIED = (
    ('grandapp_drugresultup', ('altid', 'inchi_key_prefix', 'inchi_key', 'canonical_smiles', 'pubchem_cid')),
    ('grandapp_drugresultdown', ('altid', 'inchi_key_prefix', 'inchi_key', 'canonical_smiles', 'pubchem_cid')),
    ('grandapp_drugsample', ('modification',)),
)


def empty(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        for table, columns in EMPTIED:
            for column in columns:
                cursor.execute('UPDATE "%s" SET "%s" = \'\' WHERE trim("%s") = \'-666\'' % (table, column, column))


class Migration(migrations.Migration):

    dependencies = [('grandapp', '0291_pubchem_ids')]

    # Nothing is lost going back: -666 and an empty cell both say that CLUE has no value.
    operations = [migrations.RunPython(empty, migrations.RunPython.noop)]
