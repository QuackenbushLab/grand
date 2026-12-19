# Data fix: the pancreatic cancer LIONESS networks were recomputed on 2026-12-18 and the files
# under cancer/pancreas_cancer/networks/lioness/ on S3 were replaced: the 150 sample networks
# and Pancreas_cancer_AllSamples.txt. The PAAD page still showed the sizes of the old files,
# 34.9 MB for every sample and 3 GB for the table of all samples. This sets the size of each
# new file, in the binary units the site uses (the table of all samples is
# 5,806,840,997 bytes).
from django.db import migrations

FOLDER = 'cancer/pancreas_cancer/networks/lioness/'
ALL_SAMPLES = FOLDER + 'Pancreas_cancer_AllSamples.txt'

# sample: size of <sample>.csv
SIZES = {
    'TCGA-2J-AAB1-01A-11R-A41B-07': '36.5 MB',
    'TCGA-2J-AAB4-01A-12R-A41B-07': '36.1 MB',
    'TCGA-2J-AAB6-01A-11R-A41B-07': '36.4 MB',
    'TCGA-2J-AAB8-01A-12R-A41B-07': '36.3 MB',
    'TCGA-2J-AAB9-01A-11R-A41B-07': '36.5 MB',
    'TCGA-2J-AABA-01A-21R-A41B-07': '36.3 MB',
    'TCGA-2J-AABE-01A-12R-A41B-07': '36.4 MB',
    'TCGA-2J-AABF-01A-31R-A41B-07': '35.7 MB',
    'TCGA-2J-AABH-01A-21R-A41B-07': '36.6 MB',
    'TCGA-2J-AABI-01A-12R-A41B-07': '35.8 MB',
    'TCGA-2J-AABK-01A-31R-A41B-07': '37.6 MB',
    'TCGA-2J-AABO-01A-21R-A41B-07': '36.4 MB',
    'TCGA-2J-AABR-01A-11R-A41B-07': '35.8 MB',
    'TCGA-2J-AABT-01A-11R-A41B-07': '37.3 MB',
    'TCGA-2J-AABU-01A-11R-A41B-07': '37.3 MB',
    'TCGA-2J-AABV-01A-12R-A41B-07': '35.6 MB',
    'TCGA-2L-AAQA-01A-21R-A38C-07': '37.4 MB',
    'TCGA-2L-AAQE-01A-11R-A39D-07': '36.5 MB',
    'TCGA-2L-AAQI-01A-12R-A39D-07': '36.3 MB',
    'TCGA-2L-AAQJ-01A-12R-A39D-07': '36.3 MB',
    'TCGA-2L-AAQL-01A-11R-A38C-07': '37.2 MB',
    'TCGA-3A-A9I5-01A-11R-A38C-07': '36.2 MB',
    'TCGA-3A-A9I7-01A-21R-A38C-07': '35.8 MB',
    'TCGA-3A-A9I9-01A-11R-A38C-07': '36.4 MB',
    'TCGA-3A-A9IB-01A-21R-A39D-07': '36.7 MB',
    'TCGA-3A-A9IC-01A-11R-A38C-07': '36.9 MB',
    'TCGA-3A-A9IH-01A-12R-A39D-07': '36.5 MB',
    'TCGA-3A-A9IU-01A-11R-A39D-07': '36.8 MB',
    'TCGA-3A-A9IX-01A-11R-A41B-07': '36.3 MB',
    'TCGA-3A-A9IZ-01A-12R-A41B-07': '37.2 MB',
    'TCGA-3A-A9J0-01A-11R-A41B-07': '37.1 MB',
    'TCGA-3E-AAAY-01A-11R-A38C-07': '35.9 MB',
    'TCGA-3E-AAAZ-01A-11R-A38C-07': '36.6 MB',
    'TCGA-F2-6879-01A-11R-2156-07': '36.9 MB',
    'TCGA-F2-A44G-01A-11R-A26U-07': '37.1 MB',
    'TCGA-F2-A44H-01A-11R-A26U-07': '35.7 MB',
    'TCGA-F2-A7TX-01A-33R-A38C-07': '36.6 MB',
    'TCGA-F2-A8YN-01A-11R-A37L-07': '37.0 MB',
    'TCGA-FB-A4P5-01A-11R-A26U-07': '36.0 MB',
    'TCGA-FB-A4P6-01A-12R-A26U-07': '35.8 MB',
    'TCGA-FB-A545-01A-11R-A26U-07': '37.3 MB',
    'TCGA-FB-A5VM-01A-11R-A32O-07': '36.3 MB',
    'TCGA-FB-A78T-01A-12R-A32O-07': '37.2 MB',
    'TCGA-FB-AAPQ-01A-11R-A41B-07': '36.4 MB',
    'TCGA-FB-AAPS-01A-12R-A39D-07': '37.3 MB',
    'TCGA-FB-AAPU-01A-31R-A41B-07': '35.7 MB',
    'TCGA-FB-AAPY-01A-11R-A41B-07': '36.5 MB',
    'TCGA-FB-AAPZ-01A-11R-A41B-07': '36.2 MB',
    'TCGA-FB-AAQ0-01A-31R-A41B-07': '36.2 MB',
    'TCGA-FB-AAQ1-01A-12R-A41B-07': '36.0 MB',
    'TCGA-FB-AAQ2-01A-31R-A41B-07': '36.4 MB',
    'TCGA-FB-AAQ3-01A-11R-A41B-07': '35.7 MB',
    'TCGA-FB-AAQ6-01A-11R-A41B-07': '36.3 MB',
    'TCGA-H6-8124-01A-11R-2404-07': '37.4 MB',
    'TCGA-H6-A45N-01A-11R-A26U-07': '35.7 MB',
    'TCGA-HV-A5A3-01A-11R-A26U-07': '37.2 MB',
    'TCGA-HV-A5A4-01A-11R-A26U-07': '36.0 MB',
    'TCGA-HV-A5A5-01A-11R-A26U-07': '36.6 MB',
    'TCGA-HV-A5A6-01A-11R-A26U-07': '36.0 MB',
    'TCGA-HV-A7OL-01A-11R-A33R-07': '36.6 MB',
    'TCGA-HV-AA8V-01A-11R-A41B-07': '36.3 MB',
    'TCGA-HV-AA8X-01A-11R-A39D-07': '36.9 MB',
    'TCGA-HZ-7919-01A-11R-2156-07': '35.8 MB',
    'TCGA-HZ-7922-01A-11R-2156-07': '36.4 MB',
    'TCGA-HZ-7925-01A-11R-2156-07': '37.2 MB',
    'TCGA-HZ-7926-01A-11R-2156-07': '35.9 MB',
    'TCGA-HZ-8001-01A-11R-2204-07': '37.5 MB',
    'TCGA-HZ-8002-01A-11R-2204-07': '35.9 MB',
    'TCGA-HZ-8003-01A-21R-2204-07': '36.4 MB',
    'TCGA-HZ-8005-01A-11R-2204-07': '36.0 MB',
    'TCGA-HZ-8315-01A-11R-2404-07': '35.8 MB',
    'TCGA-HZ-8317-01A-11R-2404-07': '36.4 MB',
    'TCGA-HZ-8519-01A-11R-2404-07': '37.1 MB',
    'TCGA-HZ-8636-01A-21R-2404-07': '35.7 MB',
    'TCGA-HZ-8637-01A-11R-2404-07': '37.3 MB',
    'TCGA-HZ-A49G-01A-11R-A26U-07': '36.0 MB',
    'TCGA-HZ-A49H-01A-11R-A26U-07': '37.5 MB',
    'TCGA-HZ-A49I-01A-12R-A26U-07': '36.0 MB',
    'TCGA-HZ-A4BH-01A-11R-A26U-07': '35.7 MB',
    'TCGA-HZ-A4BK-01A-11R-A26U-07': '36.0 MB',
    'TCGA-HZ-A77O-01A-11R-A33R-07': '36.0 MB',
    'TCGA-HZ-A77P-01A-11R-A33R-07': '36.4 MB',
    'TCGA-HZ-A77Q-01A-11R-A36G-07': '36.7 MB',
    'TCGA-HZ-A8P0-01A-11R-A36G-07': '36.1 MB',
    'TCGA-HZ-A8P1-01A-11R-A37L-07': '35.7 MB',
    'TCGA-HZ-A9TJ-01A-11R-A41I-07': '35.9 MB',
    'TCGA-IB-7644-01A-11R-2156-07': '36.3 MB',
    'TCGA-IB-7645-01A-22R-2204-07': '36.9 MB',
    'TCGA-IB-7646-01A-11R-2156-07': '36.6 MB',
    'TCGA-IB-7647-01A-11R-2156-07': '36.4 MB',
    'TCGA-IB-7649-01A-11R-2156-07': '37.2 MB',
    'TCGA-IB-7651-01A-11R-2156-07': '36.5 MB',
    'TCGA-IB-7652-01A-11R-2156-07': '36.2 MB',
    'TCGA-IB-7885-01A-11R-2156-07': '36.6 MB',
    'TCGA-IB-7886-01A-11R-2156-07': '36.5 MB',
    'TCGA-IB-7887-01A-11R-2156-07': '36.9 MB',
    'TCGA-IB-7888-01A-11R-2156-07': '36.3 MB',
    'TCGA-IB-7889-01A-11R-2156-07': '36.4 MB',
    'TCGA-IB-7890-01A-12R-2204-07': '37.4 MB',
    'TCGA-IB-7891-01A-11R-2204-07': '37.6 MB',
    'TCGA-IB-7893-01A-11R-2204-07': '36.6 MB',
    'TCGA-IB-7897-01A-21R-2204-07': '36.2 MB',
    'TCGA-IB-8126-01A-11R-2404-07': '35.7 MB',
    'TCGA-IB-8127-01A-11R-2404-07': '35.8 MB',
    'TCGA-IB-A5SO-01A-11R-A32O-07': '35.9 MB',
    'TCGA-IB-A5SP-01A-11R-A32O-07': '36.6 MB',
    'TCGA-IB-A5SQ-01A-11R-A32O-07': '36.9 MB',
    'TCGA-IB-A5SS-01A-11R-A32O-07': '37.0 MB',
    'TCGA-IB-A5ST-01A-11R-A32O-07': '37.1 MB',
    'TCGA-IB-A6UF-01A-23R-A33R-07': '36.6 MB',
    'TCGA-IB-A6UG-01A-32R-A33R-07': '36.1 MB',
    'TCGA-IB-A7LX-01A-12R-A36G-07': '37.5 MB',
    'TCGA-IB-A7M4-01A-11R-A36G-07': '37.1 MB',
    'TCGA-IB-AAUM-01A-11R-A37L-07': '35.9 MB',
    'TCGA-IB-AAUN-01A-12R-A38C-07': '36.3 MB',
    'TCGA-IB-AAUO-01A-12R-A38C-07': '37.5 MB',
    'TCGA-IB-AAUP-01A-11R-A37L-07': '36.7 MB',
    'TCGA-IB-AAUQ-01A-22R-A41I-07': '35.9 MB',
    'TCGA-IB-AAUR-01A-21R-A38C-07': '37.3 MB',
    'TCGA-IB-AAUS-01A-12R-A38C-07': '37.0 MB',
    'TCGA-IB-AAUT-01A-11R-A37L-07': '36.5 MB',
    'TCGA-IB-AAUU-01A-11R-A37L-07': '36.0 MB',
    'TCGA-LB-A7SX-01A-11R-A33R-07': '37.2 MB',
    'TCGA-LB-A8F3-01A-11R-A36G-07': '35.6 MB',
    'TCGA-LB-A9Q5-01A-11R-A39D-07': '35.7 MB',
    'TCGA-M8-A5N4-01A-11R-A26U-07': '37.0 MB',
    'TCGA-OE-A75W-01A-12R-A32O-07': '37.3 MB',
    'TCGA-PZ-A5RE-01A-11R-A32O-07': '37.0 MB',
    'TCGA-Q3-A5QY-01A-12R-A32O-07': '36.6 MB',
    'TCGA-Q3-AA2A-01A-11R-A37L-07': '36.4 MB',
    'TCGA-RB-A7B8-01A-12R-A33R-07': '36.4 MB',
    'TCGA-RB-AA9M-01A-11R-A39D-07': '35.8 MB',
    'TCGA-S4-A8RM-01A-11R-A37L-07': '37.4 MB',
    'TCGA-S4-A8RO-01A-12R-A37L-07': '36.5 MB',
    'TCGA-S4-A8RP-01A-11R-A36G-07': '35.7 MB',
    'TCGA-US-A774-01A-21R-A32O-07': '36.1 MB',
    'TCGA-US-A776-01A-13R-A33R-07': '35.5 MB',
    'TCGA-US-A779-01A-11R-A32O-07': '37.1 MB',
    'TCGA-US-A77E-01A-11R-A32O-07': '37.0 MB',
    'TCGA-US-A77G-01A-11R-A32O-07': '37.2 MB',
    'TCGA-XD-AAUG-01A-61R-A41B-07': '36.5 MB',
    'TCGA-XD-AAUH-01A-42R-A41B-07': '37.1 MB',
    'TCGA-XD-AAUI-01A-42R-A41B-07': '35.8 MB',
    'TCGA-XD-AAUL-01A-21R-A39D-07': '36.1 MB',
    'TCGA-XN-A8T3-01A-11R-A36G-07': '36.3 MB',
    'TCGA-XN-A8T5-01A-12R-A36G-07': '36.9 MB',
    'TCGA-YB-A89D-01A-12R-A36G-07': '35.7 MB',
    'TCGA-YH-A8SY-01A-11R-A37L-07': '37.4 MB',
    'TCGA-YY-A8LH-01A-11R-A36G-07': '37.2 MB',
    'TCGA-Z5-AAPL-01A-12R-A41B-07': '36.6 MB',
}


def rows(apps, schema_editor):
    Pancreassample = apps.get_model('grandapp', 'Pancreassample')
    return Pancreassample.objects.using(schema_editor.connection.alias)


def set_sizes(apps, schema_editor):
    n = 0
    for sample, size in SIZES.items():
        n += rows(apps, schema_editor).filter(
            sample=sample, link__endswith=FOLDER + sample + '.csv').update(size=size)
    n_all = rows(apps, schema_editor).filter(
        sample='All', link__endswith=ALL_SAMPLES).update(size='5.4 GB')
    print('\n  pancreatic cancer sample networks: %d sizes set; table of all samples: %d'
          % (n, n_all))


def restore_sizes(apps, schema_editor):
    for sample in SIZES:
        rows(apps, schema_editor).filter(
            sample=sample, link__endswith=FOLDER + sample + '.csv').update(size='34.9 MB')
    rows(apps, schema_editor).filter(
        sample='All', link__endswith=ALL_SAMPLES).update(size='3 GB')


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0263_fix_broken_network_links'),
    ]

    operations = [
        migrations.RunPython(set_sizes, restore_sizes),
    ]
