# The table that held the lists of the "send to" buttons is not used any more.  It had one set of
# lists for the whole site, so a visitor who pressed "TFs" or "CLUEreg" on a targeting page could
# be handed the lists of whoever computed scores last.  The lists now travel in the page that shows
# the scores (views._sendto).
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0271_uploaded_networks'),
    ]

    operations = [
        migrations.DeleteModel(
            name='Sendto',
        ),
    ]
