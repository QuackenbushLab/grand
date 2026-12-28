# Room for a real list of genes or of regulators in the forms of the network pages.  Most of these
# fields took 200 characters (25 gene symbols, or 11 Ensembl IDs), and a longer list made the form
# invalid: the comparison page came back without a result, the targeting tabs with an error.
# netmod.geneform was already 1000 in the model without a migration saying so.
from django.db import migrations, models

LONGEST_LIST = 200000


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0272_delete_sendto'),
    ]

    operations = [
        migrations.AlterField(model_name=model, name=field, field=models.CharField(max_length=LONGEST_LIST))
        for model, field in (('netmod', 'geneform'), ('netmod', 'tfform'),
                             ('compmod', 'geneform'), ('compmod', 'tfform'),
                             ('tarmod', 'geneformtar'), ('difftarmod', 'geneformtar'))
    ]
