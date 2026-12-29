from django.db import migrations


class Migration(migrations.Migration):
    """Drop DrugResultUp.druglink and DrugResultDown.druglink.

    The CLUEreg view wrote a URL to each compound's page into every result row, but no template or
    script ever read it, and the URL was not one the site serves (a hyphen where the route has an
    underscore, and the display name where the lookup needs the original one).  Druglanding.druglink,
    which the drugs page and its API use, is a different field and stays.
    """

    dependencies = [
        ('grandapp', '0265_drug_samples_recomputed'),
    ]

    operations = [
        migrations.RemoveField(model_name='drugresultup', name='druglink'),
        migrations.RemoveField(model_name='drugresultdown', name='druglink'),
    ]
