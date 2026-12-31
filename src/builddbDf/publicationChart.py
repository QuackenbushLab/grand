"""Count the networks GRAND holds, by publication, for the chart of the help page.

The chart (static/js/highAnnoChart.js) reads static/js/publicationNetworks.csv. This script writes
that file from the three tables behind the Tissues, Cancer and Cell lines pages of the site's
database (Tissuelanding, Cancerlanding, Celllanding).

    python3 src/builddbDf/publicationChart.py            write the file
    python3 src/builddbDf/publicationChart.py --check    compare the file with the database, write nothing
    options: --db PATH (default: db.sqlite3 of the checkout), --out PATH

How a network is counted:
  - an entry for an aggregate network (PANDA, PUMA, OTTER, DRAGON, EGRET of a cell line) is one
    network;
  - an entry for sample-specific networks (LIONESS, BONOBO, EGRET per individual) counts for the
    number in its "samples" field.
The small-molecule pages hold targeting scores, not networks, and are not counted.

Each entry goes to the publication its reference names (PUBLICATIONS below). An entry that fits no
publication, or two, stops the script: networks added to the site with a new reference have to be
given a row here before the chart can be written again. Needs Python 3.8 or later, nothing else.
"""
import argparse
import csv
import io
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TABLES = {'tissue': 'grandapp_tissuelanding', 'cancer': 'grandapp_cancerlanding',
          'cell': 'grandapp_celllanding'}
PER_SAMPLE_TOOLS = ('PANDA-LIONESS', 'LIONESS', 'BONOBO', 'BONOBO-PANDA')
COLUMNS = ('date', 'publication', 'networks', 'data', 'url')


def is_cell_line(entry):
    return 'cell line' in (entry['tissue'] or '').lower()


# One row per publication: the day it came out (first online), its label on the chart, its DOI,
# what its networks are, and the entries that are its own: (table, texts one of which the entry's
# reference contains, a further test or None). The second text of a pair is the DOI form, so a
# reference rewritten as a DOI link still finds its publication.
PUBLICATIONS = [
    # The two GTEx cell lines are entries of the tissue table and carry its reference; the study of
    # the cell lines is this one.
    ('2017-09-12', 'Lopes-Ramos et al (Cell lines)', '10.1186/s12864-017-4111-x',
     'GTEx, lymphoblastoid and fibroblast cell lines',
     [('tissue', ('S2211-1247(17)31418-3', 'celrep.2017.10.001'),
       lambda e: e['tool'] == 'PANDA' and is_cell_line(e))]),
    ('2017-10-24', 'Sonawane et al (Tissues)', '10.1016/j.celrep.2017.10.001',
     'GTEx, 36 tissues',
     [('tissue', ('S2211-1247(17)31418-3', 'celrep.2017.10.001'),
       lambda e: e['tool'] == 'PANDA' and not is_cell_line(e))]),
    ('2018-10-01', 'Lopes-Ramos et al (Cancer)', '10.1158/0008-5472.CAN-18-0454',
     'Colon cancer, TCGA and GEO',
     [('cancer', ('78/19/5538', 'CAN-18-0454'), None)]),
    ('2020-06-17', 'Kuijjer et al (Tissues)', '10.1093/bioinformatics/btaa571',
     'GTEx, 38 tissues, two sets of miRNA targets',
     [('tissue', ('btaa571',), None)]),
    ('2020-06-23', 'Lopes-Ramos et al (Tissues)', '10.1016/j.celrep.2020.107795',
     'GTEx, 29 tissues',
     [('tissue', ('S2211-1247(20)30776-2', 'celrep.2020.107795'), None)]),
    ('2021-04-23', 'Weighill et al (Cancer)', '10.3389/fgene.2021.649942',
     'Pancreatic cancer, TCGA',
     [('cancer', ('2101.03985', 'fgene.2021.649942'), None)]),
    ('2021-05-18', 'Weighill et al (Cancer)', '10.1609/aaai.v35i11.17230',
     'Breast, cervix and liver cancer, TCGA',
     [('cancer', ('AAAI/article/view/17230', 'aaai.v35i11.17230'), None)]),
    ('2021-09-07', 'Lopes-Ramos et al (Cancer)', '10.1158/0008-5472.CAN-21-0730',
     'Glioblastoma, three data sets',
     [('cancer', ('81/21/5401', 'CAN-21-0730'), None)]),
    # The aggregate networks of the cancers of TCGA and the miRNA network of the cell lines of CCLE
    # came with the database itself.
    ('2021-09-11', 'Ben Guebila et al (Cancer, Cell lines)', '10.1093/nar/gkab778',
     'TCGA, 22 cancers; CCLE cell lines (miRNA)',
     [('cancer', ('tcga_networks.ipynb', 'gkab778'), None),
      ('cell', ('gkab778',), None)]),
    ('2022-02-22', 'Weighill et al (Cell lines)', '10.1101/gr.275107.120',
     'iPSC, cardiomyocytes and LCL of 119 individuals; K562 and GM12878',
     [('cell', ('32/3/524', 'gr.275107.120'), None)]),
    ('2023-03-09', 'Ben Guebila et al (Cell lines)', '10.1186/s13059-023-02877-1',
     'CCLE cell lines',
     [('cell', ('s13059-023-02877-1',), None)]),
    # The lung networks built separately for men and for women. The two publications share the run of
    # August 2023, whose entries name the first of them; the entries of the first run name the second.
    ('2024-08-06', 'Saha et al (Lung)', '10.1186/s13293-024-00634-y',
     'Lung and lung adenocarcinoma by sex: GTEx, LGRC, TCGA, GSE68465, East Asian cohort',
     [('tissue', ('s13293-024-00634-y',), None),
      ('cancer', ('s13293-024-00634-y',), None)]),
    ('2024-08-12', 'Saha et al (Tissues, Cancer)', '10.1101/gr.279117.124',
     'GTEx thyroid; breast cancer (miRNA)',
     [('tissue', ('34/9/1397', 'gr.279117.124'), None),
      ('cancer', ('PMC10680741', 'gr.279117.124'), None)]),
    ('2025-07-09', 'Saha et al (Lung, aging)', '10.1038/s41514-025-00247-8',
     'Lung and lung adenocarcinoma by sex, first run: GTEx, TCGA with normal tissue, GSE68465',
     [('tissue', ('s41514-025-00247-8',), None),
      ('cancer', ('s41514-025-00247-8',), None)]),
    ('2025-10-20', 'Fanfani et al (Cancer)', '10.1093/gigascience/giaf126',
     'TCGA, 10 cancers',
     [('cancer', ('2024.11.05.622163', 'giaf126'), None)]),
]


def networks_of(entry):
    """How many networks an entry of a landing table stands for."""
    per_sample = entry['tool'] in PER_SAMPLE_TOOLS or (
        entry['tool'] == 'EGRET' and (entry['network'] or '').startswith('#'))
    return int(entry['samples']) if per_sample else 1


def owners(table, entry):
    """Indexes of the publications an entry fits; there has to be exactly one."""
    found = []
    for index, (_, _, _, _, selections) in enumerate(PUBLICATIONS):
        for chosen_table, references, test in selections:
            if (chosen_table == table and any(text in (entry['refs'] or '') for text in references)
                    and (test is None or test(entry))):
                found.append(index)
                break
    return found


def count(database):
    """One row per publication: date, label, networks, what they are by tool, link."""
    connection = sqlite3.connect('file:%s?mode=ro' % os.path.abspath(database), uri=True)
    connection.row_factory = sqlite3.Row
    by_tool = [{} for _ in PUBLICATIONS]
    unplaced = []
    for table, name in TABLES.items():
        for entry in connection.execute('select * from %s order by id' % name):
            fits = owners(table, entry)
            if len(fits) != 1:
                unplaced.append('%s entry %s (%s, %s): fits %d publications'
                                % (table, entry['id'], entry['tool'], entry['refs'], len(fits)))
                continue
            tools = by_tool[fits[0]]
            tools[entry['tool']] = tools.get(entry['tool'], 0) + networks_of(entry)
    connection.close()
    if unplaced:
        sys.exit('Entries without one publication in PUBLICATIONS:\n  ' + '\n  '.join(unplaced))
    rows = []
    for (date, label, doi, what, _), tools in zip(PUBLICATIONS, by_tool):
        if not tools:
            sys.exit('No entry of the database belongs to "%s" (%s).' % (label, doi))
        detail = ', '.join('%s %s' % (format(number, ','), tool)
                           for tool, number in sorted(tools.items(), key=lambda item: -item[1]))
        rows.append((date, label, sum(tools.values()), '%s: %s' % (what, detail),
                     'https://doi.org/' + doi))
    if [row[0] for row in rows] != sorted(row[0] for row in rows):
        sys.exit('PUBLICATIONS is not in order of date.')
    return rows


def as_csv(rows):
    text = io.StringIO()
    writer = csv.writer(text, lineterminator='\n')
    writer.writerow(COLUMNS)
    writer.writerows(rows)
    return text.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--db', default=os.path.join(ROOT, 'db.sqlite3'))
    parser.add_argument('--out', default=os.path.join(ROOT, 'static', 'js', 'publicationNetworks.csv'))
    parser.add_argument('--check', action='store_true',
                        help='compare the file with the database and write nothing')
    arguments = parser.parse_args()
    rows = count(arguments.db)
    total = 0
    for date, label, number, _, _ in rows:
        total += number
        print('%s  %-32s %6s  total %6s' % (date, label, format(number, ','), format(total, ',')))
    text = as_csv(rows)
    if arguments.check:
        with open(arguments.out, newline='') as handle:
            same = handle.read() == text
        print('%s %s the database.' % (arguments.out, 'agrees with' if same else 'DIFFERS from'))
        sys.exit(0 if same else 1)
    with open(arguments.out, 'w', newline='') as handle:
        handle.write(text)
    print('Wrote %s' % arguments.out)


if __name__ == '__main__':
    main()
