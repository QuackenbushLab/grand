# The Reference column leads to the publication of each entry by its DOI, which stays the same when a
# journal moves its pages.  What changes besides the form of the link:
#   - the 22 aggregate networks of TCGA led to the notebook that computes them, as their Code button does,
#     and the miRNA network of the cell lines to the article on EGRET: the article on GRAND describes both;
#   - the networks of ten cancers (2024), the miRNA networks of breast cancer and those of pancreatic cancer
#     led to a preprint: the articles are out;
#   - the article on OTTER is of 2021.
from django.db import migrations

DOI = 'https://doi.org/'

# table, field of the name, entries (their address and name before), DOI and name after
CHANGES = [
    ('Tissuelanding', 'refs3',
     'https://www.cell.com/cell-reports/fulltext/S2211-1247(17)31418-3?_returnURL=https%3A%2F%2Flinkinghub.elsevier.com'
     '%2Fretrieve%2Fpii%2FS2211124717314183%3Fshowall%3Dtrue', 'Sonawane et al. (2017)',
     '10.1016/j.celrep.2017.10.001', 'Sonawane et al. (2017)'),
    ('Tissuelanding', 'refs3',
     'https://www.cell.com/cell-reports/fulltext/S2211-1247(20)30776-2#.XvKB22ciE0k', 'Lopes-Ramos et al. (2020)',
     '10.1016/j.celrep.2020.107795', 'Lopes-Ramos et al. (2020)'),
    ('Tissuelanding', 'refs3',
     'https://academic.oup.com/bioinformatics/article/doi/10.1093/bioinformatics/btaa571/5858977', 'Kuijjer et al. (2020)',
     '10.1093/bioinformatics/btaa571', 'Kuijjer et al. (2020)'),
    ('Tissuelanding', 'refs3',
     'https://genome.cshlp.org/content/34/9/1397', 'Saha et al. (2024)',
     '10.1101/gr.279117.124', 'Saha et al. (2024)'),
    ('Cancerlanding', 'refs2',
     'https://cancerres.aacrjournals.org/content/78/19/5538.short', 'Lopes-Ramos et al. (2018)',
     '10.1158/0008-5472.CAN-18-0454', 'Lopes-Ramos et al. (2018)'),
    ('Cancerlanding', 'refs2',
     'https://aacrjournals.org/cancerres/article/81/21/5401/670514/Regulatory-Network-of-PD1-Signaling-Is-Associated',
     'Lopes-Ramos et al. (2021)', '10.1158/0008-5472.CAN-21-0730', 'Lopes-Ramos et al. (2021)'),
    ('Cancerlanding', 'refs2',
     'https://ojs.aaai.org/index.php/AAAI/article/view/17230', 'Weighill et al. (2020)',
     '10.1609/aaai.v35i11.17230', 'Weighill et al. (2021)'),
    ('Cancerlanding', 'refs2',
     'https://arxiv.org/abs/2101.03985', 'Weighill et al. (2021)',
     '10.3389/fgene.2021.649942', 'Weighill et al. (2021)'),
    ('Cancerlanding', 'refs2',
     'https://www.ncbi.nlm.nih.gov/pmc/articles/PMC10680741/', 'Saha et al. (2024)',
     '10.1101/gr.279117.124', 'Saha et al. (2024)'),
    ('Cancerlanding', 'refs2',
     'https://www.biorxiv.org/content/10.1101/2024.11.05.622163v1', 'Fanfani et al. (2024)',
     '10.1093/gigascience/giaf126', 'Fanfani et al. (2025)'),
    ('Cancerlanding', 'refs2',
     'https://github.com/netZoo/netbooks/blob/main/netbooks/netZooR/tcga_networks.ipynb', '',
     '10.1093/nar/gkab778', 'Ben Guebila et al. (2022)'),
    ('Celllanding', 'refs2',
     'https://genomebiology.biomedcentral.com/articles/10.1186/s13059-023-02877-1', 'Ben Guebila et al. (2023)',
     '10.1186/s13059-023-02877-1', 'Ben Guebila et al. (2023)'),
    ('Celllanding', 'refs2',
     'https://genome.cshlp.org/content/32/3/524.short', 'Weighill et al. (2022)',
     '10.1101/gr.275107.120', 'Weighill et al. (2022)'),
    # the miRNA network of the cell lines, computed with DRAGON
    ('Celllanding', 'refs2',
     'https://genome.cshlp.org/content/32/3/524.short', 'Ben Guebila et al. (2023)',
     '10.1093/nar/gkab778', 'Ben Guebila et al. (2022)'),
]


def change(forward):
    def run(apps, schema_editor):
        for table, name, *before, doi, after in CHANGES:
            before, after = tuple(before), (DOI + doi, after)
            old, new = (before, after) if forward else (after, before)
            values = {'refs': new[0], name: new[1]}
            if table == 'Celllanding':      # its pages show the name from one field or the other
                values['refs3'] = new[1]
            apps.get_model('grandapp', table).objects.filter(**{'refs': old[0], name: old[1]}).update(**values)
    return run


class Migration(migrations.Migration):

    dependencies = [
        ('grandapp', '0280_lcl_qbic_table'),
    ]

    operations = [
        migrations.RunPython(change(True), change(False)),
    ]
