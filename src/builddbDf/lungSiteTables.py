"""What the site says of the lung networks built separately for men and for women: the table of
their samples and their entries on the Lung tissue page and on the Lung adenocarcinoma page.

Writes the two files grandapp/migrations/0284_lung_networks.py loads:

    0284_lung_samples.csv.gz   one line per network of a sample (the table Lungsample)
    0284_lung_entries.json     per data set and run, the entry of the sample networks and the
                               entries of the aggregate network of the men and of the women

from what convertLungNetworks.py recorded when it wrote the files:

    --results   the results of its `job` (one or more files): the samples, their files and sizes
    --columns   the folder of its `expression` step: <set>_expression_samples.json
    --code      the commit of this repository whose reproduceLungNetworks.py the Code buttons lead
                to: the script as it was checked against the served networks

and from what the sources publish about their samples (--annotations, a folder with these files):

    GTEx_Analysis_v8_Annotations_SubjectPhenotypesDS.txt
        the open-access donor table of GTEx v8 (gtexportal.org, Downloads): sex and age bracket
    tcga.tcga.LUAD.MD.gz
        recount3's table of the TCGA lung adenocarcinoma samples
        (duffel.rail.bio/recount3/human/data_sources/tcga/metadata/AD/LUAD/)
    GSE47460-GPL14550_series_matrix.txt.gz, GSE47460-GPL6480_series_matrix.txt.gz, GSE68465_series_matrix.txt.gz
        the series matrices of GEO (ftp.ncbi.nlm.nih.gov/geo/series/)
    luad_oncosg_2020_clinical_patient.json
        the patients of the East Asian cohort as cBioPortal gives them
        (www.cbioportal.org/api/studies/luad_oncosg_2020/clinical-data?clinicalDataType=PATIENT)

Nothing else goes into the table. GTEx publishes the age of a donor as a bracket and does not
publish smoking; the table has the bracket and no smoking for GTEx. A sample missing from its
source, or filed under the other sex there, stops the script.

    python src/builddbDf/lungSiteTables.py --results results.tsv --columns DIR --annotations DIR
                                           --code COMMIT [--out grandapp/migrations/data]

Needs Python 3.8 or later, nothing else.
"""
import argparse
import csv
import gzip
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from grandapp import lungsets                     # the sets, their folders and the names of their files

RESULT_COLUMNS = ('set', 'sex', 'sample', 'written', 'file', 'bytes', 'md5', 'regulators', 'genes', 'checked', 'worst',
                  'column', 'edge_rounding', 'score_rounding', 'done')
SAMPLE_COLUMNS = ('setname', 'sample', 'subject', 'sex', 'age', 'sampletype', 'smoking', 'stage', 'expcol', 'link',
                  'size', 'cleanname')
NONE = '-'

RELEASES = 'https://github.com/netZoo/netZooPy/releases'
STRING   = 'https://string-db.org/cgi/access?sessionId=byCOpSLj1JSS&footer_active_subpage=archive'
CODE     = 'https://github.com/QuackenbushLab/grand/blob/%s/src/builddbDf/reproduceLungNetworks.py'

# The words of TCGA for the codes of its smoking history.
TCGA_SMOKING = {'1': 'Lifelong non-smoker', '2': 'Current smoker', '3': 'Reformed smoker, more than 15 years',
                '4': 'Reformed smoker, 15 years or less', '5': 'Reformed smoker, duration not specified'}


def said(value):
    value = str(value or '').strip()
    return NONE if value in ('', '--', 'NA', 'Unknown', 'Not Reported', '[Not Available]', '[Unknown]') else value


# ---------------------------------------------------------------------------------------------
# What each source says of a sample: (subject, sex, age, tissue, smoking, stage)

def gtex(folder):
    with open(os.path.join(folder, 'GTEx_Analysis_v8_Annotations_SubjectPhenotypesDS.txt')) as handle:
        donors = {row['SUBJID']: row for row in csv.DictReader(handle, delimiter='\t')}

    def of(sample):
        donor = donors['-'.join(sample.split('-')[:2])]
        return donor['SUBJID'], {'1': 'MALE', '2': 'FEMALE'}[donor['SEX']], donor['AGE'], 'Healthy lung', NONE, NONE
    return of


def tcga(folder):
    with gzip.open(os.path.join(folder, 'tcga.tcga.LUAD.MD.gz'), 'rt') as handle:
        samples = {row['external_id']: row for row in csv.DictReader(handle, delimiter='\t')}

    def of(sample):
        row = samples[sample]
        kind = {'Primary Tumor': 'Lung adenocarcinoma', 'Solid Tissue Normal': 'Normal tissue next to the tumor'}[row['cgc_sample_sample_type']]
        return (row['tcga_barcode'], row['gdc_cases.demographic.gender'].upper(), said(row['cgc_case_age_at_diagnosis']), kind,
                TCGA_SMOKING.get(row['xml_tobacco_smoking_history'], NONE), said(row['cgc_case_pathologic_stage']))
    return of


def series(paths):
    """{GSM: what its series matrix says of it}, from the lines of the samples."""
    samples = {}
    for path in paths:
        lines = {}
        with gzip.open(path, 'rt', errors='replace') as handle:
            for line in handle:
                if line.startswith('!series_matrix_table_begin'):
                    break
                if line.startswith('!Sample_'):
                    cells = next(csv.reader([line.rstrip('\n')], delimiter='\t'))
                    lines.setdefault(cells[0], []).append(cells[1:])
        for column, accession in enumerate(lines['!Sample_geo_accession'][0]):
            sample = {'title': lines['!Sample_title'][0][column]}
            for cells in lines.get('!Sample_characteristics_ch1', []):
                if ': ' in cells[column]:
                    key, value = cells[column].split(': ', 1)
                    sample[key] = value
            samples[accession] = sample
    return samples


def lgrc(folder):
    samples = series([os.path.join(folder, 'GSE47460-%s_series_matrix.txt.gz' % platform) for platform in ('GPL14550', 'GPL6480')])

    def numbered(value):                     # '2-Ever (>100)' -> 'Ever (>100)'
        value = str(value or '')
        return said(value.split('-', 1)[1] if '-' in value[:3] else value)

    def of(sample):
        row = samples[sample]
        if row['disease state'] != 'Control':
            raise ValueError('%s is not a control of GSE47460' % sample)
        return row['title'], numbered(row['Sex']).upper(), said(row.get('age')), 'Healthy lung', numbered(row.get('smoker?')), NONE
    return of


def gse68465(folder):
    samples = series([os.path.join(folder, 'GSE68465_series_matrix.txt.gz')])

    def of(sample):
        row = samples[sample]
        if row['disease_state'] != 'Lung Adenocarcinoma':
            raise ValueError('%s is not a lung adenocarcinoma of GSE68465' % sample)
        return row['title'], row['Sex'].upper(), said(row.get('age')), 'Lung adenocarcinoma', said(row.get('smoking_history')), said(row.get('disease_stage'))
    return of


def gis031(folder):
    patients = {}
    with open(os.path.join(folder, 'luad_oncosg_2020_clinical_patient.json')) as handle:
        for record in json.load(handle):
            patients.setdefault(record['patientId'], {})[record['clinicalAttributeId']] = record['value']

    def of(sample):
        row = patients[sample]
        smoking = {'Yes': 'Smoker', 'No': 'Non-smoker'}.get(row.get('SMOKING_STATUS'), said(row.get('SMOKING_STATUS')))
        return sample, row['SEX'].upper(), said(row.get('AGE')), 'Lung adenocarcinoma', smoking, said(row.get('STAGE'))
    return of


SOURCES = {'GTEx': gtex, 'TCGA': tcga, 'LGRC': lgrc, 'GSE68465': gse68465, 'GIS031': gis031}


# ---------------------------------------------------------------------------------------------

def megabytes(size):
    """'104.2 MB', counted as the other tables of samples count: in units of 1,048,576 bytes."""
    return '%.1f MB' % (int(size) / 2.0 ** 20)


def results(paths):
    """{set: [the lines of its samples]}: every sample once, every line 'ok'."""
    found, seen = {}, set()
    for path in paths:
        with open(path) as handle:
            for line in handle:
                row = dict(zip(RESULT_COLUMNS, line.rstrip('\n').split('\t')))
                if row['done'] != 'ok':
                    continue                             # a failed attempt; the job was run again
                if (row['set'], row['sample']) in seen:
                    raise ValueError('%s of %s is in the results twice' % (row['sample'], row['set']))
                seen.add((row['set'], row['sample']))
                found.setdefault(row['set'], []).append(row)
    return found


def samples(found, columns, annotations):
    lines = []
    for entry in lungsets.SETS:
        rows = sorted(found[entry['key']], key=lambda row: (row['sex'], row['sample']))
        with open(os.path.join(columns, '%s_expression_samples.json' % entry['key'])) as handle:
            order = {name: position for position, name in enumerate(json.load(handle))}
        of = SOURCES[entry['dataset']](annotations)
        for row in rows:
            subject, sex, age, tissue, smoking, stage = of(row['written'])
            if sex != row['sex'].upper():
                raise ValueError('%s of %s: built with the %s, %s in its source' % (row['sample'], entry['key'], row['sex'], sex))
            if row['file'] != os.path.basename(lungsets.sampleKey(entry, row['sample'])):
                raise ValueError('%s of %s: its file is %s' % (row['sample'], entry['key'], row['file']))
            lines.append({'setname': entry['key'], 'sample': row['sample'], 'subject': subject, 'sex': sex, 'age': age,
                          'sampletype': tissue, 'smoking': smoking, 'stage': stage, 'expcol': order[row['sample']],
                          'link': lungsets.BUCKET + lungsets.sampleKey(entry, row['sample']), 'size': megabytes(row['bytes']),
                          'cleanname': lungsets.cleanName(entry, row['sample'])})
    names = [line['cleanname'] for line in lines]
    if len(set(names)) != len(names):
        raise ValueError('two samples would share the address of a network page')
    return lines


def one(values, what):
    values = set(values)
    if len(values) != 1:
        raise ValueError('%s: %s' % (what, sorted(values)))
    return values.pop()


def entries(found, commit):
    """The entries of the two pages. Per set: the networks of its samples, then the aggregate
    network of the men and that of the women."""
    if not re.match(r'[0-9a-f]{40}$', commit):
        raise ValueError('the commit of the script is its full name, 40 letters and digits, not %s' % commit)
    pages = {'tissues': [], 'cancers': []}
    for entry in lungsets.SETS:
        key = entry['key']
        rows = found[key]
        regulators = int(one((row['regulators'] for row in rows), 'regulators of ' + key))
        genes = {sex: int(one((row['genes'] for row in rows if row['sex'] == sex), 'genes of the %s of %s' % (sex, key))) for sex in lungsets.SEXES}
        count = {sex: sum(1 for row in rows if row['sex'] == sex) for sex in lungsets.SEXES}
        first, more = entry['studies'][0], entry['studies'][1:]
        card = '#card' + key
        prior = {sex: lungsets.BUCKET + lungsets.motifKey(entry, sex) for sex in lungsets.SEXES}
        tissue = entry['category'] == 'Tissues'
        common = {'netzoo': 'netZooPy', 'netzooLink': RELEASES, 'netzooRel': '0.9.10', 'tfs': regulators,
                  'ppi': lungsets.BUCKET + lungsets.PPI, 'ppiLink': STRING,
                  'expression': lungsets.BUCKET + lungsets.expressionKey(entry), 'expLink': entry['source'],
                  'refs': first['link'], 'script': CODE % commit, 'dataset': entry['dataset'], 'run': entry['run']}
        # the two tables name the publication of an entry and a second one in different fields
        second = more[0]['link'] if more else '#'
        common.update({'tissue': 'Lung', 'tissueLink': entry['source'], 'reg': 'TF', 'refs2': second,
                       'refs3': first['name'], 'cardtissue': card} if tissue else
                      {'cancer': 'Lung adenocarcinoma', 'regulator': 'TF', 'refs2': first['name'], 'refs3': second,
                       'cardref': card, 'tcgacode': 'LUAD'})
        # the networks of the samples: each from the model of its sex, so two priors
        both = dict(common, tool='PANDA-LIONESS', network=card, motif=prior['male'], motifDesc='Motif male',
                    motif2=prior['female'], motifDesc2='Motif female', genes=max(genes.values()),
                    samples=sum(count.values()), subset='by sex')
        both.update({'awsname': lungsets.PREFIX + key} if tissue else {'cancerLink': card})
        listed = [both]
        for sex in lungsets.SEXES:
            page = '/networks/aggregate/%s/' % lungsets.aggregateName(entry, sex)
            single = dict(common, tool='PANDA', network=lungsets.BUCKET + lungsets.aggregateKey(entry, sex), motif=prior[sex],
                          motifDesc='Motif %s' % sex, motif2=NONE, motifDesc2=NONE, genes=genes[sex], samples=count[sex], subset=sex)
            single.update({'awsname': lungsets.aggregateName(entry, sex)} if tissue else {'cancerLink': page})
            listed.append(single)
        pages['tissues' if tissue else 'cancers'].extend(listed)
    return pages


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--results', nargs='+', required=True)
    parser.add_argument('--columns', required=True)
    parser.add_argument('--annotations', required=True)
    parser.add_argument('--code', required=True, help='the commit whose reproduceLungNetworks.py the Code buttons lead to')
    parser.add_argument('--out', default=os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'grandapp', 'migrations', 'data'))
    asked = parser.parse_args()
    found = results(asked.results)
    missing = [entry['key'] for entry in lungsets.SETS if entry['key'] not in found]
    if missing:
        sys.exit('no results for ' + ', '.join(missing))
    lines = samples(found, asked.columns, asked.annotations)
    text = io.StringIO()
    writer = csv.DictWriter(text, SAMPLE_COLUMNS, lineterminator='\n')
    writer.writeheader()
    writer.writerows(lines)
    # mtime 0 and no name inside: the same table gives the same file
    with open(os.path.join(asked.out, '0284_lung_samples.csv.gz'), 'wb') as raw:
        with gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0) as packed:
            packed.write(text.getvalue().encode())
    pages = entries(found, asked.code)
    with open(os.path.join(asked.out, '0284_lung_entries.json'), 'w') as handle:
        json.dump(pages, handle, indent=1, sort_keys=True)
        handle.write('\n')
    print('%d samples, %d entries of tissues, %d entries of cancers' % (len(lines), len(pages['tissues']), len(pages['cancers'])))
    for entry in lungsets.SETS:
        print('  %-18s %4d samples' % (entry['key'], sum(1 for line in lines if line['setname'] == entry['key'])))


if __name__ == '__main__':
    main()
