"""Write the "reproduce this network" scripts of the bucket, <class>/scripts/*.m.

The Code button of an entry of the Tissues, Cancer and Cell lines pages points at a script. When
the script is a file of the bucket, this writes it: a first function that names the entry (the
netZoo package, the release, the tool, the addresses of the inputs and of the served network) and
calls reproduceGrandNetwork, followed by reproduceGrandNetwork.m, which is the same in every
script. The entries are read from the site's database (Tissuelanding, Cancerlanding, Celllanding).

    python3 src/builddbDf/createReproScript.py               write the scripts into scripts/
    python3 src/builddbDf/createReproScript.py --check DIR   compare with the scripts in DIR, write nothing
    options: --db PATH (default: db.sqlite3 of the checkout), --out DIR (default: scripts)

The scripts are written under the path they have in the bucket (tissues/scripts/..., cancer/
scripts/..., cells/scripts/..., drugs/scripts/...), so that
    aws s3 sync scripts/ s3://granddb/ --exclude '*' --include '*/scripts/*.m' --content-type binary/octet-stream
puts them in place (the bucket keeps no earlier version of a file: copy the scripts it holds aside
first). DIR of --check has the same layout.

A script is written only for a recipe reproduceGrandNetwork.m knows (RECIPES below): an entry whose
script is a file of the bucket and whose package, release and tool are not among them stops the
run. So does one whose Precision is not D: every recipe computes in double precision. Entries that
share a script (the cell lines) must agree on everything the script names.
Needs Python 3.8 or later, nothing else.
"""
import argparse
import os
import re
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TABLES = {'tissue': 'grandapp_tissuelanding', 'cancer': 'grandapp_cancerlanding',
          'cell': 'grandapp_celllanding'}
BUCKET = re.compile(r'^https://granddb\.s3(\.us-east-2)?\.amazonaws\.com/(?P<key>[a-z]+/scripts/(?P<name>\w+)\.m)$')

# (package, release, tool as the site writes it): the recipes of reproduceGrandNetwork.m
RECIPES = {
    ('netZooM', '0.1', 'PANDA'), ('netZooM', '0.1', 'PANDA-LIONESS'), ('netZooM', '0.3', 'PUMA'),
    ('netZooM', '0.5.2', 'OTTER'), ('netZooM', '0.5.3', 'LIONESS'),
}
PER_SAMPLE_TOOLS = ('PANDA-LIONESS', 'LIONESS')

# Sample-specific networks of the cancer page: the table of the samples of each data set, the
# column that names a sample as the expression file does, and the address of the served network of
# one sample, %s standing for that name. Keyed by the name of the expression file.
CANCER_SAMPLES = {
    'cancer_colon_expression_tcga.txt': ('grandapp_tcgasample', 'sample',
        'https://granddb.s3.amazonaws.com/cancer/colon_cancer/networks/lioness/Colon_cancer_sample_%s.csv'),
    'cancer_colon_expression_geo.txt': ('grandapp_geosample', 'sample',
        'https://granddb.s3.amazonaws.com/cancer/colon_cancer/networks/lioness/Colon_cancer_sample_%s.csv'),
    'cancer_glioblastoma_d1_expression.txt': ('grandapp_ggbmd1sample', 'submitter_id',
        'https://granddb.s3.us-east-2.amazonaws.com/cancer/glioblastoma_cancer/networks/lioness/%s.csv'),
    'cancer_glioblastoma_d2_expression.txt': ('grandapp_ggbmd2sample', 'submitter_id',
        'https://granddb.s3.us-east-2.amazonaws.com/cancer/glioblastoma_cancer/networks/lioness/%s.csv'),
    'cancer_glioblastoma_v_expression.txt': ('grandapp_ggnsample', 'sample',
        'https://granddb.s3.us-east-2.amazonaws.com/cancer/glioblastoma_cancer/networks/lioness/%s.csv'),
}
TISSUE_SAMPLE = 'https://granddb.s3.amazonaws.com/tissues/networks/lioness/singleSample/{page}_sample_%s.csv'
# The networks of the GTEx samples were computed in one LIONESS run over the samples of all the
# tissues: one expression table of 9,435 samples, which the tissue page serves cut by tissue, as
# the expression files of its PANDA entries. A script of GTEx sample-specific networks names the
# files of the other tissues as well (README.md, "The scripts behind the Code buttons").
GTEX_RUN = ('netZooM', '0.1', 'PANDA')
GTEX_RUN_FILES = 38
GTEX_RUN_TEXT = (
    'The networks of the GTEx samples were computed in one LIONESS run over the 9,435 samples of the',
    '%d tissues. The expression files of the other tissues are therefore downloaded too (4.9 GB with' % GTEX_RUN_FILES,
    'the one of this tissue; leave 20 GB for the folder, and 0.5 GB more for each sample computed),',
    'and every PANDA run is on all the samples.',
    'In the served networks of female donors the genes of the Y chromosome hold one value for all',
    'regulators, given after the run: the comparison leaves these genes out and says so.')
CELL_SAMPLE = 'https://granddb.s3.us-east-2.amazonaws.com/cells/networks/ccle/%s.csv'

# An expression table that is served on another scale than the one its networks were computed on,
# by the name of the file: what reproduceGrandNetwork is told (expScale), and what the top of the
# script says (README.md, "The scripts behind the Code buttons").
EXPRESSION_SCALE = {
    'cancer_colon_expression_geo.txt': ('log2(x+1)', (
        'The served expression table is log2(x + 1) of the table these networks were computed from (the',
        'microarray values after the correction of the batches). The script takes the log back before the',
        'run: computed from the served table as it is, the networks differ from the served ones',
        '(correlation 0.99996 for the network of all samples, 0.998 for the network of a sample).')),
}

# What is known of a served network that its recipe does not give back in full, by the address of
# the network: said at the top of its script (README.md, "The scripts behind the Code buttons").
KNOWN = {
    'https://granddb.s3.amazonaws.com/cancer/cervix_cancer/cancer_cervix_otter_network.csv': (
        'Known difference: the served network comes out for 29,732 of its 30,119 genes. For the 384',
        'genes without an edge in the prior (and 3 with a few) and for the 56 TFs without a target, the',
        'served values are 10 to 40 times larger than otter gives (see src/builddbDf/README.md of',
        'github.com/QuackenbushLab/grand).'),
}

# The Code button of the small molecules page pointed at this script until December 2026. The page
# now points at a notebook of this folder that computes the network of a drug sample (DRUG_CODE); the
# script says so to whoever still has it.
DRUG_SCRIPT = 'drugs/scripts/reproducedrug1Network.m'
DRUG_CODE = 'https://github.com/QuackenbushLab/grand/blob/master/src/builddbDf/drugs/reproduceDrugNetwork.ipynb'
DRUG_TEXT = """function reproducedrug1Network()
% GRAND database (https://grand.networkmedicine.org), small molecules.
% The networks of the small molecules are computed in Python. This notebook computes the network of
% one of the 173,013 samples and compares its scores with the served ones:
%   {code}
% There is no MATLAB script for these networks.
    error('reproducedrug1Network:moved', ['The drug networks are computed in Python, by this notebook:\\n' ...
        '{code}']);
end
"""


class Stop(Exception):
    pass


def entries(db):
    """The entries of the three pages, each with the name of its table."""
    con = sqlite3.connect('file:%s?mode=ro' % db, uri=True)
    con.row_factory = sqlite3.Row
    out = []
    for table, name in TABLES.items():
        for row in con.execute('select * from %s order by id' % name):
            entry = dict(row)
            entry['table'] = table
            out.append(entry)
    return out, con


def sample_link(entry, con):
    """Address of the served network of one sample (%s: its name), checked against the site's table of samples."""
    if entry['table'] == 'cell':
        return CELL_SAMPLE
    if entry['table'] == 'tissue':
        # the page of the tissue: the row of its table of all samples names it
        page = con.execute("select grdid from grandapp_tissuesample where sampleid = 'All' and link = ?",
                           (entry['network'],)).fetchall()
        if len(page) != 1:
            raise Stop('the table of all samples of entry %s of the tissue page is in %d rows of the samples'
                       % (entry['id'], len(page)))
        page = page[0][0]
        pattern = TISSUE_SAMPLE.format(page=page)
        rows = con.execute("select sampleid, link from grandapp_tissuesample where grdid = ? and sampleid != 'All'",
                           (page,)).fetchall()
    else:
        name = entry['expression'].rsplit('/', 1)[-1]
        if name not in CANCER_SAMPLES:
            raise Stop('no table of samples is known for %s (entry %s of the cancer page)' % (name, entry['id']))
        table, column, pattern = CANCER_SAMPLES[name]
        rows = con.execute("select %s, link from %s where %s != 'All'" % (column, table, column)).fetchall()
    # a sample of a later data set that shares the table has no network of this entry
    rows = [row for row in rows if (row[1] or '').startswith('https://')]
    if not rows:
        raise Stop('no samples found for entry %s of the %s page' % (entry['id'], entry['table']))
    for sample, link in rows:
        if link != pattern % sample:
            raise Stop('sample %s of entry %s (%s page) is served at %s, not at %s'
                       % (sample, entry['id'], entry['table'], link, pattern % sample))
    return pattern


def quote(text):
    return "'" + (text or '').replace("'", "''") + "'"


def header(name, entry, link, pool=()):
    """The first function of a script: what the entry names, then the call.
    pool: the other expression files of the run the sample-specific networks were computed in."""
    per_sample = entry['tool'] in PER_SAMPLE_TOOLS
    network = '' if per_sample else entry['network']
    subject = {'tissue': lambda e: '%s, GTEx' % e['tissue'].strip(),
               'cancer': lambda e: '%s, %s' % (e['cancer'].strip(), e['dataset'].strip()),
               'cell': lambda e: 'Cell lines, %s' % e['dataset'].strip()}[entry['table']](entry)
    lines = [
        'function varargout = %s()' % name,
        '%% GRAND database (https://grand.networkmedicine.org): %s, %s, %s %s.' % (
            subject, entry['tool'], entry['netzoo'], entry['netzooRel']),
        '% Computes this network again from the inputs GRAND serves and compares the result with the',
        '% network GRAND serves. Run it by its name, from the folder it is in:',
        '%%     %s' % name,
        '%% or, to keep the result:  [netRes, repPres, netTFs, netGenes] = %s;' % name,
        '%% Everything is written into the folder %s_files; see reproduceGrandNetwork below for what' % name,
        '% is needed and what the outputs are.',
    ] + ['%% %s' % line for line in KNOWN.get(entry['network'], ())] + [
        "netZoo      = %s;" % quote(entry['netzoo']),
        "netZooVer   = %s;" % quote(entry['netzooRel']),
        "netZooTool  = %s;" % quote(entry['tool']),
        "ppiLink     = %s;" % quote(entry['ppi']),
        "motifLink   = %s;" % quote(entry['motif']),
        "expLink     = %s;" % quote(entry['expression']),
        "networkLink = %s;" % quote(network),
    ]
    if per_sample:
        lines += [
            '% One network per sample. The samples to compute, by their position in the expression file',
            '% (lastSample = -1: to the last one), and where the served network of a sample is:',
            'firstSample = 1;',
            'lastSample  = -1;',
            "sampleLink  = %s;" % quote(link),
        ]
        if pool:
            lines += ['%% %s' % line for line in GTEX_RUN_TEXT]
            lines += ['poolLinks   = { ...'] + ['    %s, ...' % quote(other) for other in pool[:-1]]
            lines += ['    %s};' % quote(pool[-1])]
    else:
        lines += ["firstSample = 1;", "lastSample  = -1;", "sampleLink  = '';"]
    scale, scale_text = EXPRESSION_SCALE.get(entry['expression'].rsplit('/', 1)[-1], ('', ()))
    if scale:
        lines += ['%% %s' % line for line in scale_text] + ["expScale    = %s;" % quote(scale)]
    more = ', poolLinks' if pool else ''
    if scale:
        more = (more or ', {}') + ', expScale'
    lines += [
        "workDir     = fullfile(pwd, '%s_files');" % name,
        '[netRes, repPres, netTFs, netGenes] = reproduceGrandNetwork(netZoo, netZooVer, netZooTool, ...',
        '    ppiLink, motifLink, expLink, networkLink, sampleLink, firstSample, lastSample, workDir%s);' % more,
        'if nargout > 0, varargout = {netRes, repPres, netTFs, netGenes}; end',
        'end',
        '',
        '',
    ]
    return '\n'.join(lines)


def scripts(db):
    """{key in the bucket: text} for every script the pages point at, and the drug script."""
    with open(os.path.join(HERE, 'reproduceGrandNetwork.m')) as handle:
        body = handle.read()
    rows, con = entries(db)
    out, owner = {}, {}
    gtex = []                             # the expression files of the run of the GTEx sample networks
    for entry in rows:
        if entry['table'] == 'tissue' and (entry['netzoo'], entry['netzooRel'], entry['tool']) == GTEX_RUN \
                and entry['expression'] not in gtex:
            gtex.append(entry['expression'])
    for entry in rows:
        match = BUCKET.match(entry['script'] or '')
        if not match:
            if 'granddb' in (entry['script'] or ''):
                raise Stop('entry %s of the %s page: its script, %s, is in the bucket but not at <class>/scripts/<name>.m'
                           % (entry['id'], entry['table'], entry['script']))
            continue                      # a notebook or a workflow of another repository
        recipe = (entry['netzoo'], entry['netzooRel'], entry['tool'])
        if recipe not in RECIPES:
            raise Stop('entry %s of the %s page: reproduceGrandNetwork.m has no recipe for %s %s %s'
                       % ((entry['id'], entry['table']) + recipe))
        if entry['precision'] != 'D':
            raise Stop('entry %s of the %s page is in precision %s: the recipes of reproduceGrandNetwork.m compute in double'
                       % (entry['id'], entry['table'], entry['precision']))
        if entry['tool'] == 'PUMA' and (entry.get('reg') or entry.get('regulator')) != 'miRNA':
            # the PUMA recipe lists every regulator of the prior as a microRNA
            raise Stop('entry %s of the %s page: the PUMA recipe is for a prior whose regulators are all microRNAs'
                       % (entry['id'], entry['table']))
        for field in ('motif', 'expression'):
            if not (entry[field] or '').startswith('https://'):
                raise Stop('entry %s of the %s page has no address for its %s' % (entry['id'], entry['table'], field))
        link = sample_link(entry, con) if entry['tool'] in PER_SAMPLE_TOOLS else ''
        if entry['tool'] not in PER_SAMPLE_TOOLS and not (entry['network'] or '').startswith('https://'):
            raise Stop('entry %s of the %s page has no address for its network' % (entry['id'], entry['table']))
        pool = []
        if entry['table'] == 'tissue' and entry['tool'] in PER_SAMPLE_TOOLS:
            if len(gtex) != GTEX_RUN_FILES or entry['expression'] not in gtex:
                raise Stop('entry %s of the tissue page: the GTEx sample networks were computed over the %d expression '
                           'files of the PANDA entries; the page names %d of them, the file of this entry %s'
                           % (entry['id'], GTEX_RUN_FILES, len(gtex),
                              'among them' if entry['expression'] in gtex else 'not among them'))
            pool = [other for other in gtex if other != entry['expression']]
        text = header(match.group('name'), entry, link, pool) + body
        key = match.group('key')
        if key in out and out[key] != text:
            raise Stop('entries %s and %s of the %s page share %s and do not name the same files'
                       % (owner[key], entry['id'], entry['table'], key))
        out[key], owner[key] = text, entry['id']
    con.close()
    out[DRUG_SCRIPT] = DRUG_TEXT.format(code=DRUG_CODE)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--db', default=os.path.join(ROOT, 'db.sqlite3'))
    parser.add_argument('--out', default='scripts')
    parser.add_argument('--check', metavar='DIR')
    args = parser.parse_args(argv)
    try:
        texts = scripts(args.db)
    except Stop as stop:
        print('stopped: %s' % stop, file=sys.stderr)
        return 1
    if args.check:
        differ = []
        for key, text in sorted(texts.items()):
            path = os.path.join(args.check, key)
            if not os.path.exists(path):
                differ.append('%s: not there' % key)
            else:
                with open(path) as handle:
                    if handle.read() != text:
                        differ.append('%s: differs' % key)
        print('%d scripts, %d as the database and reproduceGrandNetwork.m give them' % (len(texts), len(texts) - len(differ)))
        for line in differ:
            print('  ' + line)
        return 1 if differ else 0
    for key, text in sorted(texts.items()):
        path = os.path.join(args.out, key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as handle:
            handle.write(text)
    print('%d scripts written into %s' % (len(texts), args.out))
    return 0


if __name__ == '__main__':
    sys.exit(main())
