# Data fix: three sets of download links pointed at S3 keys that do not exist. Found by
# checking every S3 URL the site serves (366,221 of them) against the bucket.
#
#   1. All 653 thyroid BONOBO sample networks were linked as THCA_PANDA_BONOBO_*; the
#      objects are named THY_PANDA_BONOBO_*.
#   2. The Cervix cancer OTTER network was linked under cancer/liver_cancer/; the object
#      is in cancer/cervix_cancer/ (the file name already said cervix).
#   3. The skeletal muscle bulk network was linked as Skeletal_Muscle_AllSamples.csv; the
#      object is Muscle_Skeletal_AllSamples.csv. The aggregate link (tissues/networks/
#      Skeletal_Muscle.csv) is correct and is left alone.
#
# Each step rewrites only the part of the URL that is wrong, so a row that was already
# right is untouched and re-running changes nothing.
from django.db import migrations

THY_WRONG, THY_RIGHT = 'THCA_PANDA_BONOBO_', 'THY_PANDA_BONOBO_'
CERVIX_WRONG = 'cancer/liver_cancer/cancer_cervix_otter_network.csv'
CERVIX_RIGHT = 'cancer/cervix_cancer/cancer_cervix_otter_network.csv'
MUSCLE_WRONG = 'lioness/Skeletal_Muscle_AllSamples.csv'
MUSCLE_RIGHT = 'lioness/Muscle_Skeletal_AllSamples.csv'


def swap(apps, alias, model, field, old, new):
    """Replace old with new in one text field, for every row that contains old."""
    Model = apps.get_model('grandapp', model)
    rows = Model.objects.using(alias).filter(**{field + '__contains': old})
    n = 0
    for row in rows:
        setattr(row, field, getattr(row, field).replace(old, new))
        row.save(update_fields=[field])
        n += 1
    return n


def fix(apps, schema_editor):
    alias = schema_editor.connection.alias
    print('\n  thyroid BONOBO links renamed: %d'
          % swap(apps, alias, 'Tissuesamplethy', 'link', THY_WRONG, THY_RIGHT))
    print('  cervix OTTER network path fixed: %d'
          % swap(apps, alias, 'Cancerlanding', 'network', CERVIX_WRONG, CERVIX_RIGHT))
    print('  skeletal muscle bulk link fixed: %d'
          % swap(apps, alias, 'Tissuelanding', 'network', MUSCLE_WRONG, MUSCLE_RIGHT))


def unfix(apps, schema_editor):
    alias = schema_editor.connection.alias
    swap(apps, alias, 'Tissuesamplethy', 'link', THY_RIGHT, THY_WRONG)
    swap(apps, alias, 'Cancerlanding', 'network', CERVIX_RIGHT, CERVIX_WRONG)
    swap(apps, alias, 'Tissuelanding', 'network', MUSCLE_RIGHT, MUSCLE_WRONG)


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0262_artery_aorta_allsamples_size'),
    ]

    operations = [
        migrations.RunPython(fix, unfix),
    ]
