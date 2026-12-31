# The link of a PPI prior leads to the version of STRING the prior was made from (grandapp/priors.py says how that was
# checked).  The links before were a session of the STRING website that has ended, for the tissues and the cancers;
# STRING 9.0, whose site is gone and which is not the version of the file, for EGRET and the small molecules; and the
# front page, for the cell lines of CCLE.
# The names of the methods lead to the page of the method on the netZoo website, not to an address that forwards to it
# or, for PANDA, to the page of the whole family.
from django.db import migrations

SESSION = 'https://string-db.org/cgi/access?sessionId=byCOpSLj1JSS&footer_active_subpage=archive'
STRING_9 = 'http://string90.embl.de/'
V10, V11, V11_5 = ('https://version-%s.string-db.org/' % version for version in ('10', '11-0', '11-5'))

# table, link before, what the name of the PPI file contains, link after
PPI = [
    ('Tissuelanding', SESSION, 'tissues_ppi', V10),
    ('Tissuelanding', SESSION, 'ppi_Gencode_p5', V11_5),
    ('Cancerlanding', SESSION, 'ppi_Gencode_p5', V11_5),
    ('Cancerlanding', SESSION, '', V10),                    # the others
    ('Celllanding', STRING_9, 'EGRET_ppi', V10),
    ('Celllanding', 'https://string-db.org/', 'ppi_complete', V11),
    ('Druglanding', STRING_9, 'drugs_ppi', V10),
]

NETZOO = 'https://netzoo.github.io/zooanimals/'
PAGES = {'panda/': 'panda/panda/', 'puma/': 'panda/puma/', 'otter/': 'panda/otter/', 'egret/': 'panda/egret/',
         'lioness/': 'ss/lioness/'}
# table, field, the links it has
METHODS = [
    ('Tissue', 'reftool1', ['panda/']), ('Tissue', 'reftool2', ['puma/']), ('Tissue', 'reftool3', ['lioness/']),
    ('Cancer', 'nnetsref', ['panda/', 'otter/']),
    ('Cellpage', 'methodrefs', ['panda/', 'egret/', 'lioness/']), ('Cellpage', 'methodrefs2', ['panda/', 'puma/']),
    ('Cellpage', 'methodrefs3', ['egret/']),
]


def methods(apps, back=False):
    for table, field, pages in METHODS:
        for page in pages:
            before, after = NETZOO + page, NETZOO + PAGES[page]
            if back:
                before, after = after, before
            apps.get_model('grandapp', table).objects.filter(**{field: before}).update(**{field: after})


def forward(apps, schema_editor):
    for table, before, file, after in PPI:
        apps.get_model('grandapp', table).objects.filter(ppiLink=before, ppi__contains=file).update(ppiLink=after)
    methods(apps)


def backward(apps, schema_editor):
    for table, before, file, after in PPI:
        apps.get_model('grandapp', table).objects.filter(ppiLink=after, ppi__contains=file).update(ppiLink=before)
    methods(apps, back=True)


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0285_precision'),
    ]

    operations = [
        migrations.RunPython(forward, backward),
    ]
