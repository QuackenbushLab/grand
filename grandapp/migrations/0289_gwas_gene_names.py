# Twelve gene names of the GWAS Catalog library had become dates in a spreadsheet: SEPT9 was 9-SEP, MARCH8 was 8-MAR.
# The library lists its genes by the symbols of 2019, so the names of that time come back.  1-MAR can be MARCH1 or
# MARC1, and 2-MAR can be MARCH2 or MARC2: the GWAS Catalog says for each trait which of the two it reports.
import re

from django.db import migrations

A_DATE = re.compile(r'^(\d{1,2})-(MAR|SEP|DEC)$')
FAMILY = {'MAR': 'MARCH', 'SEP': 'SEPT', 'DEC': 'DEC'}
MARC1 = {'HDL cholesterol', 'LDL cholesterol', 'Serum alkaline phosphatase levels', 'Total cholesterol levels'}


def gene(name, trait):
    """The gene a name of the library stands for, in the list of a trait."""
    date = A_DATE.match(name)
    if date is None:
        return name
    if name == '1-MAR' and trait in MARC1:
        return 'MARC1'
    return FAMILY[date.group(2)] + date.group(1)


def forward(apps, schema_editor):
    traits, genes = apps.get_model('grandapp', 'Gwascata'), apps.get_model('grandapp', 'Gwascatabygene')
    renamed = set()
    for trait in traits.objects.order_by('id'):
        before = trait.genelist.split(',')
        after  = [gene(name, trait.term) for name in before]
        if after != before:
            renamed |= set(after) - set(before)
            renamed |= {name for name in after if after.count(name) > 1}    # listed under both names
            trait.genelist = ','.join(dict.fromkeys(after))
            trait.save()
    # The other table is the same library the other way around: for each gene, its traits in the order of the library.
    found = {name: [] for name in renamed}
    for term, genelist in traits.objects.order_by('id').values_list('term', 'genelist'):
        for name in renamed.intersection(genelist.split(',')):
            found[name].append(term)
    for name in sorted(found):
        genes.objects.update_or_create(gene=name, defaults={'termlist': ''.join('\n' + term for term in found[name])})
    for row in genes.objects.all():
        if A_DATE.match(row.gene):
            row.delete()


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0288_pancreas_sizes'),
    ]

    operations = [
        migrations.RunPython(forward, migrations.RunPython.noop),       # going back keeps the names of the genes
    ]
