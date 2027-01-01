"""Tests that need neither the databases nor the data files.

The analysis endpoints of the API: how a request is read, and what a request that cannot be answered
gets back.  The pages that draw a network (the network pages of the database, "Upload your network"
and "Network comparison"): what is made of an uploaded file, how a network is kept on disk, which
edges are drawn, how they are drawn and what the "send to" buttons carry.  The labels of the files: what the
pages and the API call a file, whatever its name.

    python manage.py test grandapp
"""
import contextlib
import csv
import datetime
import glob
import importlib
import importlib.util
import io
import json
import os
import re
import scipy.sparse
import sqlite3
import tempfile
import time
from unittest import mock

import numpy as np
import pandas as pd
from django.conf import settings
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.template import Context, Template, loader
from django.urls import resolve, reverse

from . import api_views, compounds, filelabels, genenames, identifiers, models, netcache, neighbourhood, networks, phenotypes, profiles, results, serializers, signatures, tables, targeting, uploads, views


class RequestParsing(SimpleTestCase):
    def test_names(self):
        self.assertEqual(api_views._names('MYC, MAX;MYOD1\r\nMYC  TP53\n', 'tfs'), ['MYC', 'MAX', 'MYOD1', 'TP53'])
        self.assertEqual(api_views._names(['MYC', 'MAX', 'MYC'], 'tfs'), ['MYC', 'MAX'])
        self.assertEqual(api_views._names(None, 'tfs'), [])
        self.assertEqual(api_views._names(' , ', 'tfs'), [])
        for value in (5, [1, 2], {'a': 'MYC'}, ['G%d' % i for i in range(api_views.MAX_NAMES + 1)]):
            with self.assertRaises(api_views.BadRequest):
                api_views._names(value, 'tfs')

    def test_flags_and_numbers(self):
        self.assertTrue(api_views._flag('true', 'x') and api_views._flag(True, 'x') and api_views._flag('1', 'x'))
        self.assertFalse(api_views._flag(None, 'x') or api_views._flag('false', 'x') or api_views._flag('', 'x'))
        self.assertEqual(api_views._whole(None, 'n', 100, 1, 150), 100)
        self.assertEqual(api_views._whole(' 20 ', 'n', 100, 1, 150), 20)
        self.assertEqual(api_views._whole(150, 'n', 100, 1, 150), 150)
        for value in (0, 151, 10.5, True, 'ten', '-3'):
            with self.assertRaises(api_views.BadRequest):
                api_views._whole(value, 'n', 100, 1, 150)
        with self.assertRaises(api_views.BadRequest):
            api_views._flag('maybe', 'x')

    def test_table_values(self):
        self.assertEqual(api_views._count(3.0), 3)
        self.assertIsInstance(api_views._count(3.0), int)
        self.assertIsNone(api_views._count(float('nan')))
        self.assertIsNone(api_views._text(float('nan')))
        self.assertIsNone(api_views._text('-666'))
        self.assertEqual(api_views._text(702), '702')


class UnanswerableRequests(SimpleTestCase):
    """Each is refused before any data is read."""
    def setUp(self):
        cache.clear()

    def refused(self, response, status, word):
        self.assertEqual(response.status_code, status)
        self.assertIn(word, json.loads(response.content)['detail'])

    def test_cluereg(self):
        url = '/api/v1/cluereg/'
        self.refused(self.client.get(url), 400, 'targeting')
        self.refused(self.client.get(url, {'targeting': 'both', 'up': 'MYC'}), 400, 'targeting')
        self.refused(self.client.get(url, {'targeting': 'tf'}), 400, "'up'")
        self.refused(self.client.get(url, {'targeting': 'tf', 'up': 'MYC', 'n': '0'}), 400, "'n'")
        self.refused(self.client.post(url, json.dumps({'targeting': 'tf', 'up': ['MYC'], 'exclude_brd': 'maybe'}),
                                      content_type='application/json'), 400, 'exclude_brd')
        self.refused(self.client.post(url, '["MYC"]', content_type='application/json'), 400, 'JSON object')
        self.refused(self.client.post(url, '{"targeting": ', content_type='application/json'), 400, 'JSON parse error')
        self.refused(self.client.put(url, '{}', content_type='application/json'), 405, 'PUT')
        self.refused(self.client.post(url, '{"up": "' + 'A' * api_views.MAX_BODY + '"}', content_type='application/json'),
                     413, 'larger')

    def test_tfenrichment(self):
        url = '/api/v1/tfenrichment'                       # without the last '/' too
        self.refused(self.client.get(url), 400, "'tfs'")
        self.refused(self.client.post(url, {'tfs': ' '}), 400, "'tfs'")
        self.refused(self.client.get(url, {'tfs': 'MYC', 'max_phenotypes': '-1'}), 400, 'max_phenotypes')

    def test_request_rate(self):
        limit = int(api_views.AnalysisThrottle.rate.split('/')[0])
        codes = [self.client.get('/api/v1/tfenrichment/', REMOTE_ADDR='203.0.113.9').status_code for _ in range(limit + 1)]
        self.assertEqual(codes, [400] * limit + [429])
        self.assertEqual(self.client.get('/api/v1/cluereg/', REMOTE_ADDR='203.0.113.9').status_code, 429)
        self.assertEqual(self.client.get('/api/v1/cluereg/', REMOTE_ADDR='203.0.113.10').status_code, 400)


class Documentation(SimpleTestCase):
    def test_both_endpoints_are_described(self):
        spec = json.loads(self.client.get('/swagger/', {'format': 'openapi'}).content)
        for path, required in (('/cluereg/', 'targeting'), ('/tfenrichment/', 'tfs')):
            entry = spec['paths'][path]
            self.assertEqual([p['name'] for p in entry['get']['parameters'] if p.get('required')], [required])
            self.assertEqual(sorted(entry['post']['responses']), ['200', '400', '413', '429', '503'])


class PhenotypeTables(SimpleTestCase):
    """The tables of phenotypic variables of the pages, through the API."""

    class Rows(list):
        """The rows of a table, as a query gives them; what they were selected by is kept."""
        def __init__(self, *rows):
            super().__init__(rows)
            self.asked = []

        def count(self):
            return len(self)

        def __getitem__(self, wanted):
            return list(self)[wanted]

    def get(self, path, rows=(), **params):
        """The answer to a request, its table answered by `rows`."""
        rows = self.Rows(*rows)
        with mock.patch.object(phenotypes.Table, 'rows', lambda table, wanted=(): rows.asked.append(wanted) or rows):
            response = self.client.get('/api/v1/phenotypes/' + path, params)
        self.asked = rows.asked
        return response

    @staticmethod
    def row(table, **values):
        return dict(dict.fromkeys(phenotypes.TABLES[table].fields, '-'), **values)

    def test_every_variable_is_a_column_and_has_an_explanation(self):
        for table in phenotypes.TABLES.values():
            columns = {field.name for field in table.model._meta.fields}
            self.assertLessEqual(set(table.fields) | set(table.only) | {name.split('__')[0] for name in table.but}, columns, table.name)
            names = [variable.name for variable in table.variables]
            self.assertEqual(len(names), len(set(names)), table.name)
            self.assertEqual(names[0], 'sample', table.name)
            self.assertTrue(all(variable.about for variable in table.variables), table.name)
            self.assertFalse({'page', 'page_size', 'format'} & set(names), table.name)

    def test_variables_that_gtex_does_not_publish_are_left_out(self):
        for table in phenotypes.TABLES.values():
            self.assertFalse(set(views.NON_PUBLIC_SAMPLE_FIELDS) & set(table.fields), table.name)

    def test_every_sample_table_of_the_pages_is_there(self):
        self.assertEqual({table.model for table in phenotypes.TABLES.values()},
                         {model for name, model in vars(models).items() if name.endswith('sample') or name in
                          ('Tissuesamplethy', 'Tissuesampleegret', 'Cancerpheno', 'Egret')})

    def test_one_spelling_for_all_tables(self):
        read = lambda table, **values: phenotypes.TABLES[table].sample(self.row(table, **values))
        for sex, table, values in (('male', 'gtex', {'gender': '1'}), ('female', 'tcga', {'gender': 'FEMALE'}), ('female', 'lincs', {'donor_sex': 'F'}),
                                   (None, 'ccle', {'sex': 'Unknown'}), (None, 'geo-coad', {'gender': '-'})):
            self.assertEqual(read(table, **values)['sex'], sex, table)
        for state, table, values in (('alive', 'tcga-coad', {'vital_status': '0.0'}), ('dead', 'tcga-gbm-1', {'vitalstatus': '1'}),
                                     ('alive', 'tcga-lihc', {'vital_status': 'Alive'}), (None, 'tcga', {'vital_status': '[Discrepancy]'})):
            self.assertEqual(read(table, **values)['vital_status'], state, table)
        self.assertEqual([read('tcga-coad', uicc_stage=stage)['stage'] for stage in ('2.0', 'Stage IIA', '[Not Available]', '')],
                         ['2', 'stage iia', None, None])
        self.assertEqual([read('tcga', age=age)['age'] for age in ('56', '56.0', '56.5', '-', 'NA', 'nan', '[Not Available]')],
                         [56, 56, 56.5, None, None, None, None])
        self.assertIsInstance(read('tcga', age='56.0')['age'], int)
        self.assertEqual([read('gtex', grdid=name)['tissue'] for name in ('Artery_aorta_tissue', 'Muscle_skeletal_tissue')],
                         ['Artery aorta', 'Skeletal muscle'])
        self.assertEqual([read('geo-brca', mutation=text)['tp53'] for text in ('tp53 mutation status: Mut', 'death status: Alive', '-')], ['Mut', None, None])

    def test_the_network_of_a_sample(self):
        read = lambda table, **values: phenotypes.TABLES[table].sample(self.row(table, **values))
        sample = read('tcga-brca', link='https://granddb.s3.us-east-2.amazonaws.com/x.h5', size='84.0 MB')
        self.assertEqual((sample['network'], sample['network_size']), ('https://granddb.s3.us-east-2.amazonaws.com/x.h5', '84.0 MB'))
        sample = read('tcga-brca', link='-', size='0')
        self.assertEqual((sample['network'], sample['network_size']), (None, None))
        self.assertEqual(read('ccle', depmap='ACH-000004')['network'], 'https://granddb.s3.us-east-2.amazonaws.com/cells/networks/ccle/ACH-000004.csv')
        self.assertEqual(read('1000genomes', reflink='LCL/EGRET_LCL_', sample='NA18489')['network'],
                         'https://granddb.s3.us-east-2.amazonaws.com/cells/networks/LCL/EGRET_LCL_NA18489.csv')

    def sql(self, table, **wanted):
        return str(phenotypes.TABLES[table].rows([(name, [value]) for name, value in wanted.items()]).query)

    def test_selecting_samples(self):
        self.assertIn('"grdid" like artery\\_aorta\\_tissue', self.sql('gtex', tissue='Artery aorta').lower())
        self.assertEqual(self.sql('gtex', tissue='artery_aorta_tissue').lower(), self.sql('gtex', tissue='Artery aorta').lower())
        self.assertIn('Muscle\\_skeletal\\_tissue'.lower(), self.sql('gtex', tissue='Skeletal muscle').lower())
        self.assertEqual(self.sql('tcga', sex='Female'), self.sql('tcga', sex='f'))
        self.assertIn('LIKE FEMALE'.lower(), self.sql('tcga', sex='female').lower())
        self.assertIn('as real) = 56.0', self.sql('tcga', age='56').lower())
        self.assertIn('REGEXP', self.sql('geo-coad', years_to_event='0'))           # NA is no 0
        for table, name, value in (('gtex', 'sex', 'x'), ('tcga', 'age', 'old')):
            with self.assertRaises(phenotypes.NoSuchValue):
                self.sql(table, **{name: value})
        self.assertIn('NOT ("grandapp_tissuesample"."sampleid" = All)', self.sql('gtex'))
        self.assertIn('"presexp" = 1', self.sql('ccle'))

    def test_list_of_the_tables(self):
        answer = self.get('', rows=[1, 2, 3]).json()
        self.assertEqual((answer['count'], len(answer['results']), answer['next']), (len(phenotypes.TABLES), len(phenotypes.TABLES), None))
        first = answer['results'][0]
        self.assertEqual((first['table'], first['samples'], first['url'], first['page']),
                         ('gtex', 3, 'http://testserver/api/v1/phenotypes/gtex/', 'http://testserver/tissues/'))
        self.assertIn({'name': 'sex', 'about': 'male or female'}, first['variables'])
        for table in phenotypes.TABLES:
            self.assertEqual(resolve('/api/v1/phenotypes/%s/' % table).url_name, 'api-phenotypes')
        for table in answer['results']:                                              # a page of the site
            self.assertIn(resolve(table['page'].replace('http://testserver', '')).url_name,
                          ('tissues', 'tissuelanding', 'cancers', 'cancerlanding', 'cell', 'celllanding', 'drugs'))

    def test_samples_of_a_table(self):
        rows = [self.row('geo-gbm', sample='GSM%d' % i, survival='long-term') for i in range(60)]
        response = self.get('geo-gbm/', rows=rows, survival='long-term', format='json')
        answer = response.json()
        self.assertEqual((answer['count'], len(answer['results'])), (60, 50))
        self.assertEqual(answer['results'][0], {'sample': 'GSM0', 'survival': 'long-term', 'network': None, 'network_size': None})
        self.assertIn('page=2', answer['next'])
        self.assertEqual(self.asked, [[('survival', ['long-term'])]])
        self.assertEqual(len(self.get('geo-gbm/', rows=rows, page_size=1000).json()['results']), 60)
        self.assertEqual(len(self.get('geo-gbm/', rows=rows, page=2).json()['results']), 10)

    def test_what_is_wrong_with_a_request(self):
        for path, params, status, words in (('nothing/', {}, 404, 'tcga-coad'), ('gtex/', {'tisue': 'Lung'}, 400, "no variable 'tisue'"),
                                            ('gtex/', {'network': 'x'}, 400, "no variable 'network'"), ('geo-gbm/', {'page': 9}, 404, 'Invalid page')):
            response = self.get(path, rows=[self.row('geo-gbm')], **params)
            self.assertEqual(response.status_code, status, path)
            self.assertIn(words, response.json()['detail'])
        response = self.client.get('/api/v1/phenotypes/gtex/', {'sex': 'x'})
        self.assertEqual((response.status_code, response.json()['detail']), (400, "'sex' is one of: male, female."))

    def test_documentation(self):
        spec = json.loads(self.client.get('/swagger/', {'format': 'openapi'}).content)
        self.assertIn('tcga-paad', spec['paths']['/phenotypes/']['get']['description'])
        table = next(p for p in spec['paths']['/phenotypes/{table}/']['get']['parameters'] if p['name'] == 'table')
        self.assertEqual(table['enum'], list(phenotypes.TABLES))


class SampleTables(SimpleTestCase):
    """The repair of four tables of phenotypic variables (migration 0282)."""
    def test_the_samples_of_k562_and_gm12878(self):
        with open(importlib.import_module('grandapp.migrations.0282_sample_tables').SAMPLES, newline='') as table:
            samples = list(csv.DictReader(table))
        self.assertEqual((len(samples), len({s['sampleid'] for s in samples})), (130, 130))
        for sample in samples:
            self.assertTrue(sample['sampleid'].startswith(sample['subjectid'] + '-'))
            self.assertIn(sample['gender'], ('1', '2'))
            self.assertTrue(sample['age'] and sample['smrin'] and sample['smgnsdtc'])
        self.assertFalse(set(views.NON_PUBLIC_SAMPLE_FIELDS) & set(samples[0]))

    def test_units_and_versions_on_the_pages(self):
        source = lambda name: open(os.path.join(settings.BASE_DIR, 'grandapp', 'templates', name), encoding='utf-8').read()
        self.assertIn("(Death) in {% if slug == 'PAAD' %}days{% else %}years{% endif %}", source('cancerlanding.html'))
        self.assertIn('GTEx v8', source('bonobothy.html'))


class HelpPage(SimpleTestCase):
    def test_api_tutorial_in_r(self):
        page = open(os.path.join(settings.BASE_DIR, 'grandapp', 'templates', 'help.html'), encoding='utf-8').read()
        self.assertEqual((page.count('href="#api-r"'), page.count('id="api-r"')), (1, 1))
        tutorial = page[page.index('<h4 id="api-r"'):page.index('<h3 id="credit"')]
        self.assertIn('library(jsonlite)', tutorial)
        self.assertNotRegex(re.sub(r'<[^<>]*>', '', tutorial), '<')                 # R's arrow is written &lt;-


class PhoneLayout(SimpleTestCase):
    """The pages fit a phone: columns take its full width, wide tables scroll in a box of their own."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        folder = os.path.join(settings.BASE_DIR, 'grandapp', 'templates')
        names = sorted(name for part in ('', 'partials/') for name in glob.glob(part + '*.html', root_dir=folder))
        cls.templates = {name: open(os.path.join(folder, name), encoding='utf-8').read() for name in names}

    def classes(self):
        for name, page in self.templates.items():
            for _, value in re.findall(r'\bclass=(["\'])([^"\'{}]*)\1', page):
                yield name, value.split()

    def test_containers_are_not_narrower_on_a_phone(self):
        # "container col-9" is three quarters of the screen, on a phone too: it needs "col-12 col-md-9"
        narrow = [(name, ' '.join(value)) for name, value in self.classes() if value[0].startswith('container')
                  and 'alert' not in value and any(re.fullmatch(r'col-\d+', c) and c != 'col-12' for c in value)]
        self.assertEqual(narrow, [])

    def test_full_width_columns_say_how_wide_they_are_from_the_breakpoint_on(self):
        # Bootstrap's "col-md" does not take the 100% of "col-12" back, so the columns would stay below each other
        vague = [(name, ' '.join(value)) for name, value in self.classes() if 'col-12' in value and {'col-sm', 'col-md', 'col-lg'} & set(value)]
        self.assertEqual(vague, [])

    def test_the_shared_script_comes_after_what_it_extends(self):
        base = self.templates['base.html']
        for library in ('Chart.min.js', 'jquery.dataTables.js'):
            self.assertLess(base.index(library), base.index("js/responsive.js' %}?v="))


class PublicationChart(SimpleTestCase):
    """The chart of the help page, and the script that counts its networks from the site's tables."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        path = os.path.join(settings.BASE_DIR, 'src', 'builddbDf', 'publicationChart.py')
        spec = importlib.util.spec_from_file_location('publicationChart', path)
        cls.script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.script)

    def publications(self, table, **entry):
        labels = [publication[1] for publication in self.script.PUBLICATIONS]
        return [labels[index] for index in self.script.owners(table, entry)]

    def test_the_help_page_reads_a_file_of_publications_in_order_of_date(self):
        with open(os.path.join(settings.BASE_DIR, 'static', 'js', 'publicationNetworks.csv'), newline='') as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(list(rows[0]), list(self.script.COLUMNS))
        dates = [datetime.date.fromisoformat(row['date']) for row in rows]
        self.assertEqual(dates, sorted(dates))
        for row in rows:
            self.assertGreater(int(row['networks']), 0)
            self.assertTrue(row['publication'] and row['data'])
            self.assertTrue(row['url'].startswith('https://doi.org/10.'))
        with open(os.path.join(settings.BASE_DIR, 'grandapp', 'templates', 'help.html')) as handle:
            self.assertIn("{% static 'js/publicationNetworks.csv' %}", handle.read())

    def test_an_aggregate_network_counts_once_and_sample_networks_once_per_sample(self):
        count = self.script.networks_of
        self.assertEqual(count({'tool': 'PANDA', 'network': 'https://x/Lung.csv', 'samples': 360}), 1)
        self.assertEqual(count({'tool': 'PANDA-LIONESS', 'network': 'https://x/Lung_AllSamples.csv', 'samples': 360}), 360)
        self.assertEqual(count({'tool': 'BONOBO', 'network': '#cardtissuegeo', 'samples': 101}), 101)
        self.assertEqual(count({'tool': 'EGRET', 'network': '#cardtissue', 'samples': 119}), 119)
        self.assertEqual(count({'tool': 'EGRET', 'network': 'https://x/EGRET_K562.csv', 'samples': 130}), 1)

    def test_an_entry_goes_to_the_publication_of_its_reference(self):
        tissues = 'https://www.cell.com/cell-reports/fulltext/S2211-1247(17)31418-3?_returnURL=x'
        self.assertEqual(self.publications('tissue', tool='PANDA', tissue='Lung', refs=tissues),
                         ['Sonawane et al (Tissues)'])
        self.assertEqual(self.publications('tissue', tool='PANDA', tissue='Fibroblast cell line', refs=tissues),
                         ['Lopes-Ramos et al (Cell lines)'])
        # the same reference written as a DOI link
        self.assertEqual(self.publications('cancer', tool='PANDA', refs='https://doi.org/10.1093/gigascience/giaf126'),
                         self.publications('cancer', tool='PANDA', refs='https://www.biorxiv.org/content/10.1101/2024.11.05.622163v1'))
        egret = 'https://genome.cshlp.org/content/32/3/524.short'
        self.assertEqual(self.publications('cell', tool='EGRET', refs=egret), ['Weighill et al (Cell lines)'])
        self.assertEqual(self.publications('cell', tool='DRAGON', refs='https://doi.org/10.1093/nar/gkab778'),
                         ['Ben Guebila et al (Cancer, Cell lines)'])

    def test_an_entry_with_a_new_reference_has_no_publication(self):
        self.assertEqual(self.publications('tissue', tool='PANDA', tissue='Lung', refs='https://doi.org/10.1000/new'), [])
        self.assertEqual(self.publications('cell', tool='PANDA', refs='https://doi.org/10.1016/j.celrep.2017.10.001'), [])


class ReproduceScripts(SimpleTestCase):
    """The scripts behind the Code buttons, and the script that writes them from the site's tables."""

    bucket = 'https://granddb.s3.amazonaws.com/'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.folder = os.path.join(settings.BASE_DIR, 'src', 'builddbDf')
        spec = importlib.util.spec_from_file_location('createReproScript', os.path.join(cls.folder, 'createReproScript.py'))
        cls.script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.script)
        with open(os.path.join(cls.folder, 'reproduceGrandNetwork.m')) as handle:
            cls.body = handle.read()

    def database(self, folder, tissues=(), cancers=(), cells=(), samples=()):
        """A database with the tables the script reads, holding the entries given."""
        path = os.path.join(folder, 'site.sqlite3')
        con = sqlite3.connect(path)
        fields = 'tool, netzoo, netzooRel, ppi, motif, expression, network, script'
        con.execute("create table grandapp_tissuelanding (id integer, tissue, %s, reg default 'TF', precision default 'D')" % fields)
        for name in ('cancerlanding', 'celllanding'):
            con.execute("create table grandapp_%s (id integer, cancer, dataset, %s, precision default 'D')" % (name, fields))
        con.execute('create table grandapp_tissuesample (sampleid, link, grdid)')
        for name, column in (('tcgasample', 'sample'), ('geosample', 'sample'), ('ggbmd1sample', 'submitter_id'),
                             ('ggbmd2sample', 'submitter_id'), ('ggnsample', 'sample')):
            con.execute('create table grandapp_%s (%s, link)' % (name, column))
        con.executemany('insert into grandapp_tissuelanding (id, tissue, %s) values (?,?,?,?,?,?,?,?,?,?)' % fields, tissues)
        for name, rows in (('cancerlanding', cancers), ('celllanding', cells)):
            con.executemany('insert into grandapp_%s (id, cancer, dataset, %s) values (?,?,?,?,?,?,?,?,?,?,?)' % (name, fields), rows)
        con.executemany('insert into grandapp_tissuesample values (?,?,?)', samples)
        con.commit()
        con.close()
        return path

    def tissue(self, id, tool='PANDA', release='0.1', network='tissues/networks/Lung.csv', script=None, netzoo='netZooM',
               expression='tissues/expression/Lung.csv'):
        script = self.bucket + 'tissues/scripts/reproducetissue%dNetwork.m' % id if script is None else script
        return (id, 'Lung', tool, netzoo, release, self.bucket + 'tissues/ppi/tissues_ppi.txt', self.bucket + 'tissues/motif/tissues_motif.txt',
                self.bucket + expression, self.bucket + network, script)

    def other_tissues(self):
        """The PANDA entries of the 37 tissues that are not the lung: with entry 20, the 38 expression files of GTEx."""
        return [self.tissue(id, expression='tissues/expression/Tissue%d.csv' % id) for id in range(1, 39) if id != 20]

    def cell(self, id, expression='cells/expression/CCLE_expression_withinSample.csv'):
        return (id, 'Lung cancer', 'CCLE', 'LIONESS', 'netZooM', '0.5.3', self.bucket + 'optPANDA/ppi/ppi_complete.txt',
                self.bucket + 'cells/motif/regMatCont2ProcessedEdges.csv', self.bucket + expression, '#cardtissue',
                'https://granddb.s3.us-east-2.amazonaws.com/cells/scripts/reproduceccleNetwork.m')

    def lung_samples(self, served='tissues/networks/lioness/singleSample/Lung_tissue_sample_GTEX-1.csv'):
        return [('All', self.bucket + 'tissues/networks/lioness/Lung_AllSamples.csv', 'Lung_tissue'),
                ('GTEX-1', self.bucket + served, 'Lung_tissue'),
                # the row of another tissue, and a sample of the tissue that has no network
                ('GTEX-9', self.bucket + 'tissues/networks/lioness/singleSample/Skin_tissue_sample_GTEX-9.csv', 'Skin_tissue'),
                ('GTEX-2', '', 'Lung_tissue')]

    def test_a_script_names_its_entry_and_carries_the_recipes(self):
        otter = (7, 'Cervix cancer', 'TCGA', 'OTTER', 'netZooM', '0.5.2', self.bucket + 'cancer/cervix_cancer/cancer_cervix_otter_ppi.csv',
                 self.bucket + 'cancer/cervix_cancer/cancer_cervix_otter_motif.csv', self.bucket + 'cancer/cervix_cancer/cancer_cervix_expression_tcga.csv',
                 self.bucket + 'cancer/cervix_cancer/cancer_cervix_otter_network.csv', self.bucket + 'cancer/scripts/reproducecancer5Network.m')
        notebook = self.tissue(144, tool='BONOBO-PANDA', release='0.10.0', netzoo='netZooPy', script='https://github.com/netZoo/netbooks/blob/main/x.ipynb')
        with tempfile.TemporaryDirectory() as folder:
            db = self.database(folder, tissues=self.other_tissues() + [self.tissue(20), self.tissue(57, tool='PANDA-LIONESS', network='tissues/networks/lioness/Lung_AllSamples.csv'), notebook],
                               cancers=[otter], cells=[self.cell(1), self.cell(2)], samples=self.lung_samples())
            written = self.script.scripts(db)
            self.assertEqual(sorted(key for key in written if not re.search(r'reproducetissue(?!20|57)\d+Network', key)),
                             ['cancer/scripts/reproducecancer5Network.m', 'cells/scripts/reproduceccleNetwork.m',
                              'drugs/scripts/reproducedrug1Network.m', 'tissues/scripts/reproducetissue20Network.m',
                              'tissues/scripts/reproducetissue57Network.m'])
            self.assertEqual(len(written), 5 + 37)
            panda = written['tissues/scripts/reproducetissue20Network.m']
            # one file: the function of the entry, named as the file, then the script that is the same for all
            self.assertTrue(panda.startswith('function varargout = reproducetissue20Network()\n% GRAND database (https://grand.networkmedicine.org): Lung, GTEx, PANDA, netZooM 0.1.\n'))
            self.assertTrue(panda.endswith('\nend\n\n' + self.body))
            for line in ("netZooVer   = '0.1';", "netZooTool  = 'PANDA';", "expLink     = '%stissues/expression/Lung.csv';" % self.bucket,
                         "networkLink = '%stissues/networks/Lung.csv';" % self.bucket, "sampleLink  = '';"):
                self.assertIn('\n%s\n' % line, panda)
            # an entry of sample-specific networks names where the network of one sample is served, not the table of all
            lioness = written['tissues/scripts/reproducetissue57Network.m']
            self.assertIn("\nnetworkLink = '';\n", lioness)
            self.assertIn("\nsampleLink  = '%stissues/networks/lioness/singleSample/Lung_tissue_sample_%%s.csv';\n" % self.bucket, lioness)
            # the GTEx sample networks were computed in one run over the samples of all tissues: the script of a tissue
            # names the expression files of the 37 others, and no other script names any
            named = lioness[:-len(self.body)]
            self.assertIn('\n% The networks of the GTEx samples were computed in one LIONESS run over the 9,435 samples of the\n% 38 tissues.', named)
            pool = re.search(r"\npoolLinks   = \{ \.\.\.\n(.*?)\};\n", named, re.S).group(1)
            self.assertEqual(re.findall(r"'([^']+)'", pool), ['%stissues/expression/Tissue%d.csv' % (self.bucket, id) for id in range(1, 39) if id != 20])
            self.assertIn('lastSample, workDir, poolLinks);\n', named)
            for other in ('tissues/scripts/reproducetissue20Network.m', 'cells/scripts/reproduceccleNetwork.m', 'cancer/scripts/reproducecancer5Network.m'):
                self.assertNotIn('poolLinks', written[other][:-len(self.body)])
                self.assertIn('lastSample, workDir);\n', written[other][:-len(self.body)])
            self.assertIn("\nsampleLink  = 'https://granddb.s3.us-east-2.amazonaws.com/cells/networks/ccle/%s.csv';\n", written['cells/scripts/reproduceccleNetwork.m'])
            self.assertIn("\nnetZooVer   = '0.5.2';\n", written['cancer/scripts/reproducecancer5Network.m'])
            self.assertIn("cancer_cervix_otter_network.csv';\n", written['cancer/scripts/reproducecancer5Network.m'])
            # what is known of a network its recipe does not give back in full is said at the top of its script only
            self.assertIn('\n% Known difference: the served network comes out for 29,732 of its 30,119 genes.', written['cancer/scripts/reproducecancer5Network.m'])
            self.assertNotIn('Known difference', panda + lioness)
            # written into a folder, the scripts are found as the database gives them; one that was changed is told
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                self.assertEqual(self.script.main(['--db', db, '--out', folder]), 0)
                self.assertEqual(self.script.main(['--db', db, '--check', folder]), 0)
                with open(os.path.join(folder, 'tissues', 'scripts', 'reproducetissue20Network.m'), 'a') as handle:
                    handle.write('% changed by hand\n')
                self.assertEqual(self.script.main(['--db', db, '--check', folder]), 1)
            self.assertIn('42 scripts, 41 as the database and reproduceGrandNetwork.m give them\n  tissues/scripts/reproducetissue20Network.m: differs', said.getvalue())

    def test_an_entry_the_script_has_no_recipe_for_stops_the_run(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(self.script.Stop, 'no recipe for netZooM 0.4 PANDA'):
                self.script.scripts(self.database(folder, tissues=[self.tissue(20, release='0.4')]))
            # the recipes compute in double precision, which is what the page has to say
            single = self.database(tempfile.mkdtemp(dir=folder), tissues=[self.tissue(20)])
            with contextlib.closing(sqlite3.connect(single)) as con, con:
                con.execute("update grandapp_tissuelanding set precision = 'S'")
            with self.assertRaisesRegex(self.script.Stop, 'entry 20 of the tissue page is in precision S'):
                self.script.scripts(single)
            # PUMA on a prior of TFs: the recipe would list them as microRNAs
            with self.assertRaisesRegex(self.script.Stop, 'entry 68 of the tissue page: the PUMA recipe'):
                self.script.scripts(self.database(tempfile.mkdtemp(dir=folder), tissues=[self.tissue(68, tool='PUMA', release='0.3')]))
            # a script of the bucket that is not where the scripts are kept
            with self.assertRaisesRegex(self.script.Stop, 'in the bucket but not at'):
                self.script.scripts(self.database(tempfile.mkdtemp(dir=folder), tissues=[self.tissue(20, script=self.bucket + 'tissues/reproducetissue20Network.m')]))
            # two entries that share a script and do not name the same files
            with self.assertRaisesRegex(self.script.Stop, 'share cells/scripts/reproduceccleNetwork.m'):
                self.script.scripts(self.database(tempfile.mkdtemp(dir=folder), cells=[self.cell(1), self.cell(2, expression='cells/expression/other.csv')]))
            # sample networks of GTEx when the page does not name the 38 expression files of their run
            with self.assertRaisesRegex(self.script.Stop, 'entry 57 of the tissue page: the GTEx sample networks were computed over the 38 expression files of the PANDA entries; the page names 1 of them'):
                self.script.scripts(self.database(tempfile.mkdtemp(dir=folder), tissues=[self.tissue(20), self.tissue(57, tool='PANDA-LIONESS', network='tissues/networks/lioness/Lung_AllSamples.csv')],
                                                  samples=self.lung_samples()))
            # a sample whose network is served somewhere else than the script would look for it
            with self.assertRaisesRegex(self.script.Stop, 'sample GTEX-1 of entry 57'):
                self.script.scripts(self.database(tempfile.mkdtemp(dir=folder), tissues=[self.tissue(57, tool='PANDA-LIONESS', network='tissues/networks/lioness/Lung_AllSamples.csv')],
                                                  samples=self.lung_samples(served='tissues/networks/lioness/singleSample/GTEX-1.csv')))

    def test_every_recipe_of_the_entries_is_one_the_script_knows(self):
        known = re.search(r"known\s*=\s*\{(.*?)\};", self.body, re.S).group(1)
        known = set(re.findall(r"'([^']+)'", known))
        recipes = {'%s %s %s' % (netzoo, release, 'LIONESS' if tool == 'PANDA-LIONESS' else tool) for netzoo, release, tool in self.script.RECIPES}
        self.assertEqual(recipes, known)
        for recipe in known:
            self.assertIn("'%s'" % recipe, self.body.split('switch recipe')[1])
        # the script is one file of functions that all end with "end", so that it can follow the function of an entry
        self.assertTrue(self.body.startswith('function [netRes, repPres, netTFs, netGenes] = reproduceGrandNetwork('))
        self.assertEqual(len(re.findall(r'^function ', self.body, re.M)), len(re.findall(r'^end$', self.body, re.M)))

    def test_the_script_can_run_over_the_samples_of_several_expression_files(self):
        # the GTEx sample networks: the files of the other tissues are an argument of their own, and their columns come
        # after those of the entry, whose samples keep their position
        self.assertTrue(self.body.split('\n%%')[0].endswith('firstSample, lastSample, workDir, poolLinks, expScale)'))
        self.assertIn('if nargin < 12, poolLinks = {}; end\n', self.body)
        self.assertIn("tables = {expClean};\n", self.body)
        self.assertIn("expClean = poolExpression(tables, fullfile(workDir, 'expression_all.txt'));\n", self.body)
        self.assertIn("'The expression files do not list the same genes in the same order", self.body)
        # a gene that holds one value for all regulators in the served network is left out of the comparison, and said
        self.assertIn('one = size(served, 1) > 1 & max(served, [], 1) == min(served, [], 1);\n', self.body)
        self.assertIn("genes hold one value for all regulators in the served network and are left out. ', sum(one));\n", self.body)

    def test_the_colon_geo_scripts_take_the_log_of_the_served_expression_back(self):
        # the served GEO expression is log2(x + 1) of the table its networks were computed from: the two scripts of
        # that data set say so and tell the script, the scripts of the TCGA data set do not
        colon = self.bucket + 'cancer/colon_cancer/'

        def entry(id, dataset, tool, script):
            network = colon + 'networks/panda/Colon_cancer_%s.csv' % dataset if tool == 'PANDA' else '#cardtissue' + dataset.lower()
            return (id, 'Colon cancer', dataset, tool, 'netZooM', '0.1', colon + 'cancer_colon_ppi.txt', colon + 'cancer_colon_motif.txt',
                    colon + 'cancer_colon_expression_%s.txt' % dataset.lower(), network, self.bucket + 'cancer/scripts/reproducecancer%dNetwork.m' % script)

        with tempfile.TemporaryDirectory() as folder:
            db = self.database(folder, cancers=[entry(1, 'TCGA', 'PANDA', 1), entry(2, 'GEO', 'PANDA', 2),
                                                entry(5, 'TCGA', 'PANDA-LIONESS', 3), entry(6, 'GEO', 'PANDA-LIONESS', 4)])
            con = sqlite3.connect(db)
            for table, sample in (('tcgasample', 'TCGA-1'), ('geosample', 'GSM1')):
                con.execute('insert into grandapp_%s values (?, ?)' % table, (sample, colon + 'networks/lioness/Colon_cancer_sample_%s.csv' % sample))
            con.commit()
            con.close()
            written = self.script.scripts(db)
        named = {number: written['cancer/scripts/reproducecancer%dNetwork.m' % number][:-len(self.body)] for number in (1, 2, 3, 4)}
        for number in (2, 4):
            self.assertIn('\n% The served expression table is log2(x + 1) of the table these networks were computed from (the\n', named[number])
            self.assertIn("\nexpScale    = 'log2(x+1)';\n", named[number])
            self.assertIn('lastSample, workDir, {}, expScale);\n', named[number])
        for number in (1, 3):
            self.assertNotIn('expScale', named[number])
            self.assertNotIn('log2', named[number])
            self.assertIn('lastSample, workDir);\n', named[number])
        # the script: the scale is its last argument, known for the recipes of release 0.1; the run reads 2.^x - 1
        self.assertIn("if nargin < 13, expScale = ''; end\n", self.body)
        self.assertIn("'expScale is known for PANDA and LIONESS of netZooM 0.1 only.'", self.body)
        self.assertIn("expClean = rescaleExpression(expClean, fullfile(workDir, 'expression_rescaled.txt'), expScale);\n", self.body)
        self.assertIn('X = 2 .^ cat(2, c{2:end}) - 1;\n', self.body)
        self.assertEqual(self.script.EXPRESSION_SCALE['cancer_colon_expression_geo.txt'][0], 'log2(x+1)')
        self.assertIn("if ~strcmp(expScale, 'log2(x+1)')\n", self.body)

    def test_the_drug_page_and_the_old_drug_script_point_at_the_notebook(self):
        code = self.script.DRUG_CODE
        self.assertEqual(code, 'https://github.com/QuackenbushLab/grand/blob/master/src/builddbDf/drugs/reproduceDrugNetwork.ipynb')
        self.assertTrue(os.path.exists(os.path.join(self.folder, 'drugs', 'reproduceDrugNetwork.ipynb')))
        with open(os.path.join(settings.BASE_DIR, 'grandapp', 'templates', 'drugslanding.html')) as handle:
            page = handle.read()
        self.assertIn('<a href="%s" title="{%% filelabel drug \'script\' \'%s\' %%}"' % (code, code), page)
        self.assertNotIn('README', page)
        self.assertNotIn('reproducedrug1Network', page)
        with tempfile.TemporaryDirectory() as folder:
            pointer = self.script.scripts(self.database(folder))[self.script.DRUG_SCRIPT]
        self.assertTrue(pointer.startswith('function reproducedrug1Network()\n'))
        self.assertEqual(pointer.count(code), 2)

    def test_the_functions_of_the_drug_notebook_are_those_of_the_scripts(self):
        """On a small made-up example, the functions of the notebook give what the scripts behind the served
        files give: PANDA as in drugs/lincs/panda2019.py, and correlations without a sample as if that sample
        had never been there.  They are compared in double precision, where the two can agree to the last digits;
        the notebook itself computes in single precision, as the scripts did."""
        with open(os.path.join(self.folder, 'drugs', 'reproduceDrugNetwork.ipynb')) as handle:
            cells = [''.join(cell['source']) for cell in json.load(handle)['cells'] if cell['cell_type'] == 'code']
        for cell in cells:
            compile(cell, 'cell', 'exec')
        self.assertRegex(cells[0], r"(?m)^precision = 'float32'")
        notebook = {'np': np, 'print': lambda *words: None, 'precision': 'float64'}
        for cell in cells:
            if re.match(r'def (normalize|coexpression)\(', cell):
                exec(cell, notebook)
        path = os.path.join(self.folder, 'drugs', 'lincs', 'panda2019.py')
        spec = importlib.util.spec_from_file_location('panda2019', path)
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)

        random = np.random.default_rng(1)
        motifs = (random.random((20, 90)) < 0.3) * random.choice([1, 0.5], (20, 90))
        interactions = np.maximum(np.eye(20), 0.3 * (random.random((20, 20)) < 0.1))
        interactions = np.maximum(interactions, interactions.T)
        expression = random.normal(size=(90, 200)) + random.normal(size=(90, 4)) @ random.normal(size=(4, 200))
        prior, proteins = notebook['normalize'](motifs), notebook['normalize'](interactions)
        np.testing.assert_allclose(prior, script.normalize_network(motifs, np), atol=1e-12)

        centred = expression - expression.mean(axis=1, keepdims=True)
        products = centred @ centred.T
        network = notebook['panda'](prior, notebook['coexpression'](products, 0), proteins)
        together = script.normalize_network(script.coexpression(expression.T, np), np)
        np.testing.assert_allclose(network, script.panda(prior, together, proteins, 0.1, np)[0], atol=1e-10)

        x = centred[:, 7]
        without = notebook['coexpression'](products - 200 / 199 * np.outer(x, x), 1)
        apart = np.corrcoef(np.delete(expression, 7, axis=1))
        apart = (apart - apart.mean(axis=0)) / apart.std(axis=0, ddof=1)
        np.testing.assert_allclose(without, (apart + apart.T) / np.sqrt(2), atol=1e-10)

        notebook['precision'] = 'float32'
        single = [notebook['normalize'](motifs), notebook['coexpression'](products, 0), notebook['normalize'](interactions)]
        single.append(notebook['panda'](*single))
        self.assertEqual({array.dtype for array in single}, {np.dtype('float32')})
        np.testing.assert_allclose(single[-1], network, atol=1e-4)

    def test_no_code_button_opens_a_page_of_text(self):
        """A Code button leads to code: no README, no folder."""
        with open(os.path.join(settings.BASE_DIR, 'grandapp', 'templates', 'drugslanding.html')) as handle:
            links = [self.script.DRUG_CODE] + re.findall(r'href="(https://github\.com/QuackenbushLab/grand/[^"]*)"', handle.read())
        for name in ('0279_reproduce_scripts', '0280_lcl_qbic_table'):
            links += [after for _, _, field, _, after in self.migration(name).CHANGES if field == 'script']
        self.assertGreater(len(links), 5)
        for link in links:
            self.assertRegex(link, r'\.(ipynb|py|R|m|nf)$')

    def migration(self, name='0279_reproduce_scripts'):
        path = os.path.join(settings.BASE_DIR, 'grandapp', 'migrations', name + '.py')
        spec = importlib.util.spec_from_file_location('reproduce_scripts_migration', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_the_entries_without_a_netzoom_script_lead_to_a_script_of_the_repository(self):
        migration = self.migration()
        scripts = {after for table, entries, field, before, after in migration.CHANGES if field == 'script'}
        self.assertEqual(len(scripts), 4)
        for address in scripts:
            # a commit, not a branch: the address keeps the script as it was checked
            found = re.match(r'^https://github\.com/QuackenbushLab/grand/blob/[0-9a-f]{40}/src/builddbDf/(.+)$', address)
            self.assertTrue(found, address)
            self.assertTrue(os.path.isfile(os.path.join(self.folder, found.group(1))), address)
            self.assertIn(filelabels.fileFormat(address), ('Python script', 'R script'))

        class Rows:
            def __init__(self, rows):
                self.rows = rows

            def filter(self, id__in, **value):
                (field, wanted), = value.items()
                return Rows([row for row in self.rows if row['id'] in id__in and row[field] == wanted])

            def update(self, **value):
                for row in self.rows:
                    row.update(value)

        class Apps:
            tables = {'Tissuelanding': [{'id': 144, 'script': migration.BONOBO}, {'id': 20, 'script': 'reproducetissue20Network.m'}],
                      'Cancerlanding': [{'id': 11, 'script': migration.BONOBO}],
                      'Celllanding': [{'id': 37, 'script': migration.EGRET, 'expression': migration.EXPRESSION % 'LCL'},
                                      {'id': 39, 'script': migration.EGRET, 'expression': migration.EXPRESSION % 'LCL'},
                                      {'id': 41, 'script': migration.EGRET, 'expression': 'LCL_expression.csv'},
                                      {'id': 36, 'script': 'changed by hand', 'expression': 'x'}]}

            def get_model(self, app, table):
                return type('Model', (), {'objects': Rows(self.tables[table])})

        apps = Apps()
        before = json.dumps(apps.tables, sort_keys=True)
        migration.change(0, 1)(apps, None)
        tissues, cancers, cells = (apps.tables[table] for table in ('Tissuelanding', 'Cancerlanding', 'Celllanding'))
        self.assertTrue(tissues[0]['script'].endswith('/src/builddbDf/tissues/reproduceBonoboThyroid.py'))
        self.assertEqual(tissues[1]['script'], 'reproducetissue20Network.m')
        self.assertTrue(cancers[0]['script'].endswith('/src/builddbDf/cancer/bonobo/reproduceBonoboBreast.py'))
        self.assertTrue(cells[0]['script'].endswith('/src/builddbDf/cells/reproduceEgretBanovich.R'))
        # iPSC-CM gets its own expression table; LCL keeps the table of LCL
        self.assertEqual([cell['expression'].rsplit('/', 1)[-1] for cell in cells[:2]],
                         ['banovich_iPSC-CM_expression.csv', 'banovich_LCL_expression.csv'])
        # GM12878 and K562 have a script of their own (another genotype file each), and their expression table stays
        self.assertTrue(cells[2]['script'].endswith('/src/builddbDf/cells/reproduceEgretCellLines.R'))
        self.assertEqual(cells[2]['expression'], 'LCL_expression.csv')
        # a value that is not the one the migration expects is left alone
        self.assertEqual(cells[3]['script'], 'changed by hand')
        migration.change(1, 0)(apps, None)
        self.assertEqual(json.dumps(apps.tables, sort_keys=True), before)

    def test_the_egret_entries_of_one_study_name_the_qbic_table_the_script_reads(self):
        migration = self.migration('0280_lcl_qbic_table')
        with open(os.path.join(self.folder, 'cells', 'reproduceEgretBanovich.R')) as handle:
            code = handle.read()
        # the table the script downloads for LCL is the one the entry names from now on
        self.assertIn('paste0(grand, "qbic/qbic_banovich_", cell, "_allModels_smart1.txt")', code)
        self.assertEqual({field: (entries, after) for table, entries, field, before, after in migration.CHANGES}['qbic'],
                         ([39], 'https://granddb.s3.us-east-2.amazonaws.com/cells/qbic/qbic_banovich_LCL_allModels_smart1.txt'))
        # the script is linked by a commit, and only where the last migration had put it
        self.assertRegex(migration.AFTER, r'/blob/[0-9a-f]{40}/src/builddbDf/cells/reproduceEgretBanovich\.R$')
        last = {tuple(entries): after for table, entries, field, before, after in self.migration().CHANGES if field == 'script'}
        self.assertEqual(last[(35, 36, 37, 38, 39, 40)], migration.BEFORE)
        self.assertNotEqual(migration.BEFORE, migration.AFTER)

    def test_the_breast_bonobo_script_asks_for_the_settings_of_the_served_networks_and_cuts_their_block(self):
        spec = importlib.util.spec_from_file_location('reproduceBonoboBreast', os.path.join(self.folder, 'cancer', 'bonobo', 'reproduceBonoboBreast.py'))
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)       # netZooPy is imported only when the script runs
        names = ['gene1', 'gene2', 'gene3', 'mir1', 'mir2']

        class Bonobo:
            asked = None
            bonobos = {}

            def run_bonobo(self, **settings):
                self.asked = settings
                self.bonobos['GSM1'] = pd.DataFrame(np.arange(25.).reshape(5, 5), columns=names)

        bonobo = Bonobo()
        network = script.mirna_gene_network(bonobo, 'GSM1', n_genes=3)
        self.assertEqual((list(network.index), list(network.columns)), (['mir1', 'mir2'], ['gene1', 'gene2', 'gene3']))
        self.assertEqual(network.values.tolist(), [[15., 16., 17.], [20., 21., 22.]])
        self.assertEqual(bonobo.asked, {'output_folder': '', 'keep_in_memory': True, 'sample_names': ['GSM1'],
                                        'delta': None, 'precision': 'single', 'sparsify': False})
        self.assertEqual((script.N_GENES, script.N_MIRNA), (19504, 384))

    def test_the_egret_script_keeps_the_two_steps_that_netzoor_runegret_does_not_have(self):
        with open(os.path.join(self.folder, 'cells', 'reproduceEgretBanovich.R')) as handle:
            code = '\n'.join(line for line in handle.read().split('\n') if not line.lstrip().startswith('#'))
        # the 0/1 column of the QBiC table is named, so that it is the one the prior is changed by
        self.assertIn('colnames(qbic) <- c("snpID", "tf", "gene", "qbicEffectSize", "qbicEffect")', code)
        self.assertIn('$alt_allele_count * QTL_tf_gene_pairs$qbicEffect\n', code)
        # every pair of the prior counts once
        self.assertIn('unique(panda_prior[gene %in% rownames(expr_df)])', code)
        # the network GRAND serves is kept under another name than the network computed
        self.assertIn('input(address, paste0("served_", output))', code)

    def test_the_cell_line_egret_script_reads_each_genotype_file_the_way_its_network_was_computed(self):
        with open(os.path.join(self.folder, 'cells', 'reproduceEgretCellLines.R')) as handle:
            code = '\n'.join(line for line in handle.read().split('\n') if not line.lstrip().startswith('#'))
        # GM12878: the two alleles of the phased genotype are added; K562: the count is a column of its own
        self.assertIn('alleles <- tstrsplit(vcf$GENO, "|", fixed = TRUE)', code)
        self.assertIn('as.numeric(alleles[[1]]) + as.numeric(alleles[[2]])', code)
        self.assertIn('select = c(1, 2, 11)', code)
        # the same steps as for the cell types of Banovich et al.
        self.assertIn('colnames(qbic) <- c("snpID", "tf", "gene", "qbicEffectSize", "qbicEffect")', code)
        self.assertIn('$alt_allele_count * QTL_tf_gene_pairs$qbicEffect\n', code)
        self.assertIn('unique(panda_prior[gene %in% rownames(expr_df)])', code)
        self.assertIn('input(address, paste0("served_", output))', code)
        # the three networks and where GRAND serves them
        self.assertIn('outputs <- c("GM12878" = "EGRET_GM12878.csv", "K562" = "EGRET_K562.csv", "PANDA" = "PANDA_LCL_GTEx.csv")', code)
        self.assertIn('address <- paste0(grand, "data/", output)', code)


def network(text):
    """A file's content as "Upload your network" reads it."""
    data = text.encode() if isinstance(text, str) else text
    return uploads.parse(io.BytesIO(data), len(data))


class UploadedFiles(SimpleTestCase):
    def test_a_table_of_numbers_is_read(self):
        for separator in (',', '\t', ';'):
            table = network('TF,G1,G2\nA,1,2.5\nB,-3,\n'.replace(',', separator))
            self.assertEqual(list(table.index), ['A', 'B'])
            self.assertEqual(list(table.columns), ['G1', 'G2'])
            self.assertEqual([str(kind) for kind in table.dtypes], ['float64', 'float64'])
            self.assertEqual(table.loc['A'].tolist(), [1.0, 2.5])
            self.assertEqual(table.loc['B', 'G1'], -3.0)
            self.assertTrue(np.isnan(table.loc['B', 'G2']))
            self.assertEqual(table.index.name, 'TF')
        self.assertEqual(list(network('\ufeff,G1\nA,1\n').columns), ['G1'])       # a byte order mark
        self.assertEqual(network('TF;G1;G2\nA;0,5;-1,25e-1\n').loc['A'].tolist(), [0.5, -0.125])   # decimal commas
        self.assertEqual(network('TF\tG1\tG2\r\nA\t1\t2\r\n').loc['A'].tolist(), [1.0, 2.0])        # Windows line ends
        numbered = network(',101,102\n7,1,2\n8,3,4\n')                          # names that are numbers
        self.assertEqual((list(numbered.index), list(numbered.columns)), (['7', '8'], ['101', '102']))

    def test_the_numbers_are_those_pandas_reads(self):
        text = ',G1,G2\nA,0.1,-2.000000000000001\nB,3e-5,123456789.123456789\n'
        pd.testing.assert_frame_equal(network(text), pd.read_csv(io.StringIO(text), index_col=0, sep=','), check_exact=True)

    def test_other_files_are_turned_down_with_a_reason(self):
        cases = ((b'', 'empty'),
                 (b'PK\x03\x04' + bytes(100), 'Excel'),
                 (b'\x1f\x8b\x08' + bytes(100), 'compressed'),
                 (b'TF,G1\nA,1\x00\n', 'not a text file'),
                 ('TF,G1\nA,1\n'.encode('utf-16'), 'UTF-16'),
                 ('TF,G\u00e9ne\nA,1\n'.encode('latin-1'), 'not plain text in UTF-8'),
                 ('TF;G1;G2\nA;0,5;x\n', 'Column "G1" holds text'),
                 ('tf,gene,weight\nA,G1,0.5\nA,G2,1\n', 'list of edges'),
                 ('TF1\tregulates\tG1\nTF1\tregulates\tG2\nTF2\tregulates\tG1\n', 'list of edges'),
                 ('TF,G1,G2,G3,G4\nA,1,2,x,4\nB,1,2,3,4\n', 'Column "G3" holds text where GRAND expects a number: "x" in row "A"'),
                 ('<html>\n<body></body>\n</html>\n', 'single name'),
                 ('TF,G1,G2\n', 'no numbers'),
                 ('TF,G1,G2\nA,,\n', 'no numbers'),
                 ('TF,G1,G2\nA,1,inf\n', 'infinite'),
                 ('TF,' + 'G' * 300 + '\nA,1\n', 'characters long'))
        for content, reason in cases:
            with self.assertRaises(uploads.BadNetwork) as turned_down:
                network(content)
            self.assertIn(reason, str(turned_down.exception))
        with self.assertRaises(uploads.BadNetwork) as turned_down:
            uploads.parse(io.BytesIO(b'TF,G1\nA,1\n'), uploads.LARGEST + 1)
        self.assertIn('larger than 500 megabytes', str(turned_down.exception))


class StoredTables(SimpleTestCase):
    def test_a_table_comes_back_as_it_was_read_from_text(self):
        text = ',G1,G2,G3\nA,0.1,-2,3e-5\nB,,1,2\n'
        read = pd.read_csv(io.StringIO(text), index_col=0, sep=',').astype('float64')
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'new folder', 'table.npz')
            tables.write(path, read, version='one')
            pd.testing.assert_frame_equal(tables.read(path), read, check_exact=True)
            self.assertEqual(tables.note(path, 'version'), 'one')
            self.assertIsNone(tables.note(path, 'other'))
            self.assertIsNone(tables.note(path + '.missing', 'version'))
            self.assertEqual(os.listdir(os.path.dirname(path)), ['table.npz'])      # no unfinished file left

    def test_single_precision_stays_single(self):
        table = pd.DataFrame(np.array([[0.1, -2.0], [3e-5, 7.25]], dtype='float32'), index=['A', 'B'], columns=['G1', 'G2'])
        with tempfile.TemporaryDirectory() as folder:
            tables.write(os.path.join(folder, 'table.npz'), table)
            pd.testing.assert_frame_equal(tables.read(os.path.join(folder, 'table.npz')), table, check_exact=True)

    def test_the_name_of_the_first_column_is_kept(self):
        read = pd.read_csv(io.StringIO('TF,G1\nA,1.5\n'), index_col=0, sep=',')
        with tempfile.TemporaryDirectory() as folder:
            tables.write(os.path.join(folder, 'table.npz'), read)
            self.assertEqual(tables.read(os.path.join(folder, 'table.npz')).index.name, 'TF')


class NetworkCopies(SimpleTestCase):
    table = pd.DataFrame([[0.5, -1.0], [2.0, 0.25]], index=['A', 'B'], columns=['G1', 'G2'])

    def test_the_copies_can_be_switched_off(self):
        edges = pd.DataFrame({'source': ['A'], 'target': ['G1'], 'value': [1.0]})
        with self.settings(GRAND_NETWORK_CACHE='/somewhere'):
            self.assertTrue(netcache.on())
        with self.settings(GRAND_NETWORK_CACHE=None):
            self.assertFalse(netcache.on())
            netcache.write('tissues/networks/Liver.csv', 'first', self.table)             # nothing is written anywhere
            netcache.writeSupport('tissues/motif/motif.txt', 'first', netcache.Support.of(edges))
            netcache.writeMeans('tissues/expression/Liver.csv', 'all', 'first', self.table.mean(axis=1), 0.4375)
            self.assertIsNone(netcache.read('tissues/networks/Liver.csv', 'first'))
            self.assertIsNone(netcache.readSupport('tissues/motif/motif.txt', 'first'))
            self.assertIsNone(netcache.readMeans('tissues/expression/Liver.csv', 'all', 'first'))

    def test_only_a_table_a_copy_gives_back_unchanged_is_kept(self):
        with tempfile.TemporaryDirectory() as folder, self.settings(GRAND_NETWORK_CACHE=folder, GRAND_NETWORK_CACHE_GB=25):
            numbered = self.table.copy()
            numbered.columns = [1, 2]                                     # a copy would name them '1' and '2'
            titled = self.table.copy()
            titled.columns.name = 'gene'
            mixed = self.table.astype({self.table.columns[0]: 'float32'})  # a copy would make it all double precision
            for name, table in (('mixed', mixed), ('text', self.table.astype(object)), ('numbered', numbered), ('titled', titled)):
                netcache.write('cells/networks/%s.csv' % name, 'first', table)
                self.assertIsNone(netcache.read('cells/networks/%s.csv' % name, 'first'))
            self.assertEqual(os.listdir(folder), [])
            single = self.table.astype('float32')                         # the TCGA sample networks
            netcache.write('cancer/lioness-sample.h5', 'first', single)
            pd.testing.assert_frame_equal(netcache.read('cancer/lioness-sample.h5', 'first'), single, check_exact=True)

    def test_a_copy_serves_only_the_file_it_was_made_from(self):
        with tempfile.TemporaryDirectory() as folder, self.settings(GRAND_NETWORK_CACHE=folder, GRAND_NETWORK_CACHE_GB=25):
            key = 'tissues/networks/Liver.csv'
            self.assertIsNone(netcache.read(key, 'first'))
            netcache.write(key, 'first', self.table)
            pd.testing.assert_frame_equal(netcache.read(key, 'first'), self.table, check_exact=True)
            self.assertIsNone(netcache.read(key, 'second'))                   # the bucket's file was replaced
            self.assertIsNone(netcache.read('tissues/networks/Lung.csv', 'first'))
            netcache.write(key, 'second', self.table * 2)
            pd.testing.assert_frame_equal(netcache.read(key, 'second'), self.table * 2, check_exact=True)
            netcache.write('tissues/networks/Lung.csv', 'first', self.table.astype(object))     # not all numbers
            self.assertIsNone(netcache.read('tissues/networks/Lung.csv', 'first'))

    def test_the_edges_a_motif_supports(self):
        edges = pd.DataFrame({'source': ['B', 'A', 'B', 'A'], 'target': ['G2', 'G1', 'G1', 'G1'], 'value': [0.5, 1.0, 2.0, 9.0]})
        support = netcache.Support.of(edges)
        self.assertEqual(len(support), 3)                                    # A-G1 is named twice: the first value counts
        asked = (['A', 'B', 'B', 'A', 'C', 'B'], ['G1', 'G1', 'G2', 'G2', 'G1', 'G7'])
        expected = [1.0, 2.0, 0.5, np.nan, np.nan, np.nan]
        np.testing.assert_array_equal(support.values(*asked), expected)
        self.assertEqual(len(netcache.Support.of(edges.iloc[:0]).values(['A'], ['G1'])), 1)      # a motif without edges
        with tempfile.TemporaryDirectory() as folder, self.settings(GRAND_NETWORK_CACHE=folder, GRAND_NETWORK_CACHE_GB=25):
            netcache.writeSupport('tissues/motif/motif.txt', 'first', support)
            np.testing.assert_array_equal(netcache.readSupport('tissues/motif/motif.txt', 'first').values(*asked), expected)
            self.assertIsNone(netcache.readSupport('tissues/motif/motif.txt', 'second'))
            self.assertIsNone(netcache.read('tissues/motif/motif.txt', 'first'))

    def test_a_large_motif_answers_as_a_join_of_tables_does(self):
        random = np.random.default_rng(3)
        edges = pd.DataFrame({'source': ['T%d' % i for i in random.integers(0, 40, 3000)], 'target': ['G%d' % i for i in random.integers(0, 500, 3000)],
                              'value': random.random(3000)}).drop_duplicates(['source', 'target'])
        asked = pd.DataFrame({'source': ['T%d' % i for i in random.integers(0, 45, 400)], 'target': ['G%d' % i for i in random.integers(0, 520, 400)]})
        joined = pd.merge(asked, edges, how='left', on=['source', 'target'])['value'].to_numpy()
        np.testing.assert_array_equal(netcache.Support.of(edges).values(asked['source'], asked['target']), joined)

    def test_means(self):
        rows = pd.Series([1.5, np.nan, -2.0], index=['G1', 'G2', 'G3'])
        with tempfile.TemporaryDirectory() as folder, self.settings(GRAND_NETWORK_CACHE=folder, GRAND_NETWORK_CACHE_GB=25):
            key = 'tissues/expression/Liver.csv'
            netcache.writeMeans(key, 'all', 'first', rows, 0.1 + 0.2)
            found, overall = netcache.readMeans(key, 'all', 'first')
            pd.testing.assert_series_equal(found, rows, check_exact=True)
            self.assertEqual(overall, 0.1 + 0.2)                             # to the last digit
            self.assertIsNone(netcache.readMeans(key, 'all', 'second'))      # the bucket's file was replaced
            self.assertIsNone(netcache.readMeans(key, 'some samples', 'first'))
            self.assertIsNone(netcache.read(key, 'first'))                   # the means are not the table
            netcache.writeMeans(key, 'some samples', 'first', rows, float('nan'))
            self.assertTrue(np.isnan(netcache.readMeans(key, 'some samples', 'first')[1]))

    def test_the_copies_used_longest_ago_make_room(self):
        with tempfile.TemporaryDirectory() as folder, self.settings(GRAND_NETWORK_CACHE=folder, GRAND_NETWORK_CACHE_GB=25):
            netcache.write('tissues/networks/Liver.csv', 'first', self.table)
            size = os.path.getsize(os.path.join(folder, os.listdir(folder)[0]))
            os.utime(os.path.join(folder, os.listdir(folder)[0]), (1000000000, 1000000000))
            with self.settings(GRAND_NETWORK_CACHE_GB=1.5 * size / 1e9):         # room for one copy, not for two
                netcache.write('tissues/networks/Lung.csv', 'first', self.table)
            self.assertEqual(os.listdir(folder), ['tissues__networks__Lung.csv.npz'])

    def test_what_an_unfinished_write_left_is_removed(self):
        with tempfile.TemporaryDirectory() as folder, self.settings(GRAND_NETWORK_CACHE=folder, GRAND_NETWORK_CACHE_GB=25):
            for name, age in (('old.part', 7200), ('new.part', 60)):
                open(os.path.join(folder, name), 'w').close()
                os.utime(os.path.join(folder, name), (time.time() - age, time.time() - age))
            netcache.write('tissues/networks/Liver.csv', 'first', self.table)
            self.assertEqual(sorted(os.listdir(folder)), ['new.part', 'tissues__networks__Liver.csv.npz'])


class GeneNames(SimpleTestCase):
    """The symbols mygene.info gives, kept on the server."""

    def setUp(self):
        self.asked = []
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.file = os.path.join(self.folder.name, 'cache', 'gene_symbols.npz')

    def ask(self, names):
        self.asked.append(list(names))
        return [{'ENSG01': 'ABC1', 'ENSG02': 'DEF2', 'TF1': 'TF1'}.get(name) for name in names]

    def test_a_name_is_asked_once(self):
        with self.settings(GRAND_GENE_NAMES=self.file, GRAND_GENE_NAMES_DAYS=30):
            self.assertEqual(genenames.symbols(['TF1', 'ENSG01', 'ENSG09'], self.ask), ['TF1', 'ABC1', None])
            self.assertEqual(genenames.symbols(['ENSG09', 'ENSG02', 'ENSG01', 'ENSG02'], self.ask), [None, 'DEF2', 'ABC1', 'DEF2'])
            self.assertEqual(self.asked, [['TF1', 'ENSG01', 'ENSG09'], ['ENSG02']])     # that a name has no symbol is kept too
            self.assertEqual(genenames.count(), 4)
            self.assertEqual(genenames.symbols([], self.ask), [])
            genenames._kept.update(path=None, seen=None, answers={})                  # another process, or after a restart
            self.assertEqual(genenames.symbols(['ENSG01', 'ENSG09', 'TF1'], self.ask), ['ABC1', None, 'TF1'])
            self.assertEqual(len(self.asked), 2)
            self.assertEqual(os.listdir(os.path.dirname(self.file)), ['gene_symbols.npz'])

    def test_an_old_answer_is_asked_again(self):
        with self.settings(GRAND_GENE_NAMES=self.file, GRAND_GENE_NAMES_DAYS=30):
            with mock.patch.object(genenames.time, 'time', return_value=1000.0):
                genenames.symbols(['ENSG01', 'ENSG02'], self.ask)
            with mock.patch.object(genenames.time, 'time', return_value=1000.0 + 29 * 86400):
                genenames.symbols(['ENSG01'], self.ask)
                self.assertEqual(len(self.asked), 1)
            with mock.patch.object(genenames.time, 'time', return_value=1000.0 + 31 * 86400):
                self.assertEqual(genenames.symbols(['ENSG01'], self.ask), ['ABC1'])
                self.assertEqual(self.asked[1:], [['ENSG01']])

    def test_without_mygene_the_answers_kept_serve(self):
        def down(names):
            raise OSError('mygene.info cannot be reached')
        with self.settings(GRAND_GENE_NAMES=self.file, GRAND_GENE_NAMES_DAYS=30):
            with mock.patch.object(genenames.time, 'time', return_value=1000.0):
                genenames.symbols(['ENSG01', 'ENSG09'], self.ask)
            with mock.patch.object(genenames.time, 'time', return_value=1000.0 + 31 * 86400):
                self.assertEqual(genenames.symbols(['ENSG01', 'ENSG09'], down), ['ABC1', None])    # old answers
                with self.assertRaises(OSError):
                    genenames.symbols(['ENSG01', 'ENSG02'], down)                                  # no answer for ENSG02

    def test_the_file_can_be_switched_off(self):
        with self.settings(GRAND_GENE_NAMES=None, GRAND_GENE_NAMES_DAYS=30):
            self.assertEqual(genenames.symbols(['ENSG01'], self.ask), ['ABC1'])
            self.assertEqual(genenames.symbols(['ENSG01'], self.ask), ['ABC1'])
            self.assertEqual(len(self.asked), 2)
            self.assertEqual(genenames.count(), 0)

    def test_the_labels_of_a_drawing(self):
        answer = pd.DataFrame({'symbol': ['TF1', 'ABC1', 'ABC1-alt', np.nan], 'notfound': [np.nan, np.nan, np.nan, True]},
                              index=pd.Index(['TF1', 'ENSG01', 'ENSG01', 'ENSG09'], name='query'))
        with self.settings(GRAND_GENE_NAMES=self.file, GRAND_GENE_NAMES_DAYS=30), \
                mock.patch.object(views.mg, 'querymany', return_value={'out': answer}) as querymany:
            self.assertEqual(views.geneSymbols(pd.Series(['TF1', 'ENSG01', 'ENSG09'])), ['TF1', 'ABC1', 'ENSG09'])
            self.assertEqual(views.geneSymbols(['ENSG09', 'ENSG01']), ['ENSG09', 'ABC1'])
            self.assertEqual(querymany.call_count, 1)
        nothing = pd.DataFrame({'notfound': [True]}, index=pd.Index(['ENSG77'], name='query'))
        with self.settings(GRAND_GENE_NAMES=None), mock.patch.object(views.mg, 'querymany', return_value={'out': nothing}):
            self.assertEqual(views.geneSymbols(['ENSG77']), ['ENSG77'])      # mygene.info knows none of the names

    def test_a_drawing_is_labelled_while_mygene_cannot_be_reached(self):
        answer = pd.DataFrame({'symbol': ['ABC1']}, index=pd.Index(['ENSG01'], name='query'))
        with self.settings(GRAND_GENE_NAMES=self.file, GRAND_GENE_NAMES_DAYS=30):
            with mock.patch.object(views.mg, 'querymany', return_value={'out': answer}):
                self.assertEqual(views.geneSymbols(['ENSG01']), ['ABC1'])
            with mock.patch.object(views.mg, 'querymany', side_effect=OSError('no route')), mock.patch('sys.stderr'):
                # the name the server has an answer for keeps its symbol, the other its own spelling
                self.assertEqual(views.geneSymbols(['TF1', 'ENSG01', 'ENSG02']), ['TF1', 'ABC1', 'ENSG02'])
            self.assertEqual(genenames.count(), 1)                           # nothing is kept of a failure
        with self.settings(GRAND_GENE_NAMES=None), mock.patch.object(views.mg, 'querymany', side_effect=OSError('no route')), mock.patch('sys.stderr'):
            self.assertEqual(views.geneSymbols(['ENSG01']), ['ENSG01'])


class EdgeSelection(SimpleTestCase):
    def by_sorting(self, table, number, topbottom, absval):
        """The selection made the long way: list every edge, sort them, keep one end."""
        edges = table.stack().dropna().reset_index()
        edges.columns = ['source', 'target', 'value']
        edges = edges.iloc[np.argsort((edges['value'].abs() if absval == 'on' else edges['value']).to_numpy(), kind='stable')]
        return edges.iloc[:number] if topbottom == 'Smallest' else edges.iloc[max(len(edges) - number, 0):]

    def same(self, table, number, topbottom, absval):
        found, expected = views._extremeEdges(table, number, topbottom, absval), self.by_sorting(table, number, topbottom, absval)
        self.assertEqual(list(zip(found['source'], found['target'], found['value'])),
                         list(zip(expected['source'], expected['target'], expected['value'])))

    def test_the_edges_are_those_sorting_all_of_them_gives(self):
        random = np.random.default_rng(1)
        for rows, columns in ((1, 1), (3, 4), (20, 50)):
            table = pd.DataFrame(random.normal(size=(rows, columns)), index=['T%d' % i for i in range(rows)],
                                 columns=['G%d' % i for i in range(columns)])
            if rows > 1:
                table.iloc[1, 2] = np.nan                                         # an edge without a weight
            for number in (1, 7, 100, 5000):
                for topbottom in ('Largest', 'Smallest'):
                    for absval in ('on', False):
                        self.same(table, number, topbottom, absval)

    def test_equal_weights_are_taken_in_the_order_of_the_table(self):
        random = np.random.default_rng(2)
        table = pd.DataFrame(random.integers(-2, 3, size=(15, 30)).astype(float), index=['T%d' % i for i in range(15)],
                             columns=['G%d' % i for i in range(30)])
        for number in (1, 50, 449, 450, 451):
            for topbottom in ('Largest', 'Smallest'):
                for absval in ('on', False):
                    self.same(table, number, topbottom, absval)

    def test_a_network_without_weights_has_no_edges(self):
        empty = pd.DataFrame(np.full((2, 3), np.nan), index=['A', 'B'], columns=['G1', 'G2', 'G3'])
        self.assertEqual(len(views._extremeEdges(empty, 100, 'Largest', False)), 0)
        self.assertEqual(len(views._extremeEdges(empty.iloc[:, :0], 100, 'Smallest', 'on')), 0)

    def test_number_of_edges(self):
        self.assertEqual(views._count('100', views.MOST_EDGES), 100)
        self.assertEqual(views._count('1000000', views.MOST_EDGES), 150)
        self.assertEqual(views._count('-5', views.MOST_EDGES), 1)
        self.assertEqual(views._count(None, views.MOST_EDGES), 100)
        self.assertEqual(views._count('many', views.MOST_SCORES), 100)


class Drawings(SimpleTestCase):
    """What vis-network is handed.  The three largest edges of the table, smallest first:
    B-G1 (2), A-G1 (3), B-G2 (4)."""
    table = pd.DataFrame([[3.0, -1.0, 0.5], [2.0, 4.0, -5.0]], index=['A', 'B'], columns=['G1', 'G2', 'G3'])

    def drawing(self, table=None, nedges=3, topbottom='Largest', absval=False, brd=False, dt='no', **more):
        with mock.patch.object(views, '_hoverTitles', lambda labels, regulators: ['%d %s' % (regulators, label) for label in labels]):
            return views._drawing(self.table if table is None else table, nedges, topbottom, absval, brd, dt, **more)

    def test_nodes_and_edges(self):
        nodes, edges = self.drawing()
        self.assertEqual(nodes.to_dict('list'), {'label': ['A', 'B', 'G1', 'G2'], 'id': [0, 1, 2, 3], 'group': ['tf', 'tf', 'exp', 'exp'],
                                                 'title': ['2 A', '2 B', '2 G1', '2 G2']})
        self.assertEqual(list(zip(edges['from'], edges['to'])), [(1, 2), (0, 2), (1, 3)])
        self.assertEqual(edges[['color', 'dispval', 'title', 'arrows']].drop_duplicates().to_dict('records'),
                         [{'color': 'green', 'dispval': 1, 'title': 1, 'arrows': 'to'}])
        self.assertEqual((list(edges['sourcelabel']), list(edges['targetlabel'])), ([['B'], ['A'], ['B']], [['G1'], ['G1'], ['G2']]))
        self.assertNotIn('value', edges)

    def test_weights_signs_and_absolute_values(self):
        nodes, edges = self.drawing(absval='on', brd='on')                   # by absolute value: A-G1 (3), B-G2 (4), B-G3 (-5)
        self.assertEqual(list(edges['value']), [3.0, 4.0, 5.0])
        self.assertEqual(list(edges['dispval']), [3.0, 4.0, -5.0])
        self.assertEqual(list(edges['color']), ['green', 'green', 'red'])
        nodes, edges = self.drawing(topbottom='Smallest', brd='on')          # B-G3 (-5), A-G2 (-1), A-G3 (0.5)
        self.assertEqual(list(edges['title']), [-5.0, -1.0, 0.5])
        self.assertEqual(list(edges['color']), ['red', 'red', 'green'])

    def test_fewer_edges_than_asked_for(self):
        nodes, edges = self.drawing(nedges=100)
        self.assertEqual(len(edges), 6)
        self.assertEqual(self.drawing(table=self.table * np.nan), (None, None))

    def test_mirna_regulators(self):
        nodes, edges = self.drawing(regulators='mir')
        self.assertEqual(list(nodes['group']), ['mir', 'mir', 'exp', 'exp'])
        self.assertTrue(views._mirna('Liver_TargetScan_PUMA') and views._mirna('mirnadragon') and views._mirna('BRCA_mirna_bonobo_GSM496794'))
        self.assertFalse(views._mirna('Liver') or views._mirna('ACH_000001') or views._mirna('THY_PANDA_BONOBO_GTEX_111CU_0226_SM_5GZXC'))
        nodes, edges = views._placeholderNetwork(mirna=True)
        self.assertEqual(json.loads(nodes)[0], {'label': 'miRNA', 'id': 0, 'group': 'mir'})
        self.assertEqual(json.loads(views._placeholderNetwork()[0])[0], {'label': 'TF', 'id': 0, 'group': 'tf'})

    def test_edges_a_motif_supports_are_marked(self):
        motif = pd.DataFrame({'source': ['A', 'B', 'B'], 'target': ['G1', 'G3', 'G9'], 'value': [1.0, 1.0, 1.0]})
        nodes, edges = self.drawing(motif=netcache.Support.of(motif))
        self.assertEqual(len(edges), 3)                                      # marking adds no edge
        # vis-network draws a solid line only for false itself: 0 would be dashed like 1
        self.assertEqual([edge['dashes'] for edge in json.loads(edges.to_json(orient='records'))], [False, 1.0, False])
        self.assertIn('"dashes":false', edges.to_json(orient='records'))
        whole = pd.DataFrame({'source': ['A', 'B', 'B'], 'target': ['G1', 'G1', 'G2'], 'value': [1, 1, 1]})
        nodes, edges = self.drawing(motif=netcache.Support.of(whole))                             # every edge marked, by a motif of whole numbers
        self.assertEqual(edges.to_json(orient='records').count('"dashes":1.0'), 3)

    def test_nodes_sized_by_targeting(self):
        nodes, edges = self.drawing(dt='dtt', sizes=(self.table.sum(axis=1), self.table.sum(axis=0)))
        self.assertEqual(list(nodes['value']), [100.0, 0.0, 100.0, 0.0])     # A 2.5, B 1; G1 5, G2 3

    def test_nodes_sized_by_expression(self):
        expression = pd.Series([10.0, 20.0, 30.0], index=['G1', 'B', 'G7'])
        nodes, edges = self.drawing(dt='dee', sizes=(expression, 7.0))
        self.assertEqual(list(nodes['value']), [7.0, 20.0, 10.0, 7.0])       # A and G2 are not in the expression table


class ExpressionSizes(SimpleTestCase):
    """What the nodes of a network page are sized by under "expression": one mean for each gene of
    the page's expression table.  Every table has a gene in each row but the one of the DRAGON
    miRNA network, which has a cell line in each row."""
    genes = pd.DataFrame([[1.0, 3.0], [8.0, 4.0]], index=['G1', 'G2'], columns=['S1', 'S2'])
    lines = pd.DataFrame([[2.0, 6.0, 7.0], [4.0, 8.0, 2039.0]], index=['ACH-000001', 'ACH-000002'], columns=['G1', 'G2', 'mir-1'])

    def bucket(self, table):
        described = {'ETag': '"first"', 'ContentLength': 1, 'LastModified': datetime.datetime(2026, 12, 29)}
        client = mock.Mock(head_object=mock.Mock(return_value=described))
        return (mock.patch.object(views, 'bucketOf', return_value=(client, 'granddb')),
                mock.patch.object(views, 'fetchNetwork', return_value=table))

    def test_a_table_with_a_gene_in_each_row(self):
        asked, read = self.bucket(self.genes)
        with self.settings(GRAND_NETWORK_CACHE=None), asked, read as fetch:
            means, everywhere = views.expressionMeans('tissues/expression/Liver.csv')
            fetch.assert_called_once_with('tissues/expression/Liver.csv', sexind=())
        self.assertEqual(means.to_dict(), {'G1': 2.0, 'G2': 6.0})
        self.assertEqual(everywhere, 4.0)

    def test_a_table_with_a_cell_line_in_each_row(self):
        asked, read = self.bucket(self.lines)
        with self.settings(GRAND_NETWORK_CACHE=None), asked, read:
            means, everywhere = views.expressionMeans(views.CELL_LINES_IN_ROWS, samplesInRows=True)
        self.assertEqual(means.to_dict(), {'G1': 3.0, 'G2': 7.0, 'mir-1': 1023.0})      # not one mean for each cell line
        self.assertEqual(everywhere, 2066.0 / 6)

    def test_the_means_of_the_columns_are_not_taken_from_a_copy_of_the_means_of_the_rows(self):
        asked, read = self.bucket(self.lines)
        with tempfile.TemporaryDirectory() as folder, self.settings(GRAND_NETWORK_CACHE=folder, GRAND_NETWORK_CACHE_GB=25), asked, read as fetch:
            rows = views.expressionMeans(views.CELL_LINES_IN_ROWS)[0]                   # what a server may hold of this very file
            self.assertEqual(list(rows.index), ['ACH-000001', 'ACH-000002'])
            columns = views.expressionMeans(views.CELL_LINES_IN_ROWS, samplesInRows=True)[0]
            self.assertEqual(list(columns.index), ['G1', 'G2', 'mir-1'])
            self.assertEqual(fetch.call_count, 2)
            again = views.expressionMeans(views.CELL_LINES_IN_ROWS, samplesInRows=True)[0]
            self.assertEqual(fetch.call_count, 2)                                       # from the copy the server kept
            pd.testing.assert_series_equal(again, columns, check_exact=True)

    def test_the_dragon_mirna_network(self):
        self.assertEqual(views.mapObjectkey('mirnadragon', modality='expression')[0], views.CELL_LINES_IN_ROWS)
        asked, read = self.bucket(self.lines)
        with self.settings(GRAND_NETWORK_CACHE=None), asked, read:
            means, everywhere = views.pageExpression('mirnadragon', regulators=['mir-1'])
        self.assertEqual(means.to_dict(), {'G1': 3.0, 'G2': 7.0, 'mir-1': 10.0})        # the miRNA: log2(1023 + 1)
        self.assertEqual(everywhere, 20.0 / 3)
        network = pd.DataFrame([[0.5, 0.25]], index=['mir-1'], columns=['G1', 'G2'])
        with mock.patch.object(views, '_hoverTitles', lambda labels, regulators: list(labels)):
            nodes, edges = views._drawing(network, 100, 'Largest', False, False, 'dee', sizes=(means, everywhere), regulators='mir')
        self.assertEqual(dict(zip(nodes['label'], nodes['value'])), {'mir-1': 10.0, 'G1': 3.0, 'G2': 7.0})      # three sizes, not one

    def test_the_other_networks_are_sized_as_before(self):
        asked, read = self.bucket(self.genes)
        with self.settings(GRAND_NETWORK_CACHE=None), asked, read as fetch:
            means, everywhere = views.pageExpression('ACC', regulators=['G1'])
            fetch.assert_called_once_with('cancer/aggnets/expression/expression_tcga_ACC.txt', sexind=[])
        self.assertEqual(means.to_dict(), {'G1': 2.0, 'G2': 6.0})                       # a regulator's mean stays as it is
        self.assertEqual(everywhere, 4.0)


class NetworkPageScript(SimpleTestCase):
    """The script at the end of the network page changes fields of its forms: it greys one out
    where the regulators are miRNAs, and ties "Absolute value" to "Weighted edges".  It must find
    them in every state of the page: a form that was just submitted names its fields without the
    "id_" that the fields of the other forms have."""
    network   = {'dt': 'no', 'topbottom': 'Largest', 'nedges': 100, 'tfgenesel': 'nosel'}
    targeting = {'topbottomtar': 'Largest', 'nedgestar': 100, 'topbottomtartf': 'Largest', 'nedgestartf': 100, 'tfgeneseltar': 'nosel'}

    def setUp(self):
        self.enterContext(mock.patch.object(networks, 'ofPage', return_value=None))     # the version of the network, from the database

    def states(self, slug):
        where = views.mapObjectkey(slug)
        yield 'as first shown', views._networkPage(slug, where)
        yield 'a network asked for', views._networkPage(slug, where, netform=views.NetForm(self.network, auto_id=True))
        yield 'targeting scores asked for', views._networkPage(slug, where, tarform=views.TarForm(self.targeting, auto_id=True), activetab='tar')

    def test_the_script_finds_every_field_it_changes(self):
        for slug in ('mirnadragon', 'ACC'):
            for state, page in self.states(slug):
                html = loader.render_to_string('networksagg.html', page)
                ids = set(re.findall(r'\bid="([^"]+)"', html))
                fields = set(re.findall(r"formField\('(\w+)'\)", html))
                self.assertEqual(fields, {'tfgeneselclue_1', 'absval', 'brd'})
                for name in fields:                  # under its bare name or with "id_" before it, not both
                    self.assertEqual(len({name, 'id_' + name} & ids), 1, '%s, %s: %s' % (slug, state, name))
                for name in set(re.findall(r"""getElementById\(["'](\w+)["']\)""", html)):
                    self.assertIn(name, ids, '%s, %s: %s' % (slug, state, name))

    def test_the_script_of_the_comparison_page_finds_them_too(self):
        states = {'as first shown': {}, 'a comparison asked for': {'netform': views.CompForm(dict(self.network, comp1='Liver', comp2='LIHC'), auto_id=True)},
                  'targeting scores asked for': {'tarform': views.DiffTarForm(dict(self.targeting, comp11='Liver', comp22='LIHC', tfseltar='nosel'), auto_id=True), 'activetab': 'tar'}}
        for state, shown in states.items():
            html = loader.render_to_string('netcomp.html', views._netcompPage('1', **shown))
            ids = set(re.findall(r'\bid="([^"]+)"', html))
            fields = set(re.findall(r"formField\('(\w+)'\)", html))
            self.assertEqual(fields, {'comp1', 'comp2', 'comp11', 'comp22', 'absval', 'brd'})
            for name in fields:
                self.assertEqual(len({name, 'id_' + name} & ids), 1, '%s: %s' % (state, name))
            for name in set(re.findall(r"""getElementById\(["'](\w+)["']\)""", html)):
                self.assertIn(name, ids, '%s: %s' % (state, name))

    def test_the_fields_of_a_submitted_form_have_their_bare_names(self):
        states = dict(self.states('mirnadragon'))
        shown = loader.render_to_string('networksagg.html', states['as first shown'])
        asked = loader.render_to_string('networksagg.html', states['a network asked for'])
        self.assertIn('id="id_absval"', shown)
        self.assertIn('id="absval"', asked)
        self.assertNotIn('id="id_absval"', asked)
        self.assertIn('id="id_tfgeneselclue_1"', asked)      # the CLUEreg choice is never part of the submitted form


class NetworkPages(SimpleTestCase):
    """Which files of the bucket a network page draws from."""

    def setUp(self):
        self.enterContext(mock.patch.object(networks, 'ofPage', return_value=None))     # the version of the network, from the database

    def sample(self, **more):
        fields = dict(age_at_initial_pathologic_diagnosis='61', race='-', gender='FEMALE', tumor_location='cecum',
                      anatomic_neoplasm_subdivision='Cecum')
        fields.update(more)
        return mock.Mock(**fields)

    def test_an_aggregate_network_and_its_motif(self):
        where = views.mapObjectkey('ACC')
        self.assertEqual(where[:3], ('cancer/aggnets/networks/panda_ACC.csv', 'Aggregate', 'Cancer'))
        self.assertEqual(views.motifKey('ACC', where), 'tissues/motif/tissues_motif.txt')
        self.assertEqual(views.motifKey('BRCA', views.mapObjectkey('BRCA')), 'cancer/breast_cancer/cancer_breast_otter_motif.csv')

    def test_a_network_without_a_motif_offers_no_prior_edges(self):
        where = views.mapObjectkey('mirnadragon')
        self.assertIsNone(views.motifKey('mirnadragon', where))
        page = views._networkPage('mirnadragon', where)
        self.assertEqual(page['netform'].fields['edgetargeting'].widget.attrs.get('disabled'), 'disabled')
        self.assertIn('"label":"miRNA"', page['nodes'])
        page = views._networkPage('ACC', views.mapObjectkey('ACC'))
        self.assertNotIn('disabled', page['netform'].fields['edgetargeting'].widget.attrs)
        self.assertIn('"label":"TF"', page['nodes'])

    def test_the_two_colon_networks_and_their_samples(self):
        self.assertEqual(views.mapObjectkey('COAD_1')[:2], ('cancer/colon_cancer/networks/panda/Colon_cancer_TCGA.csv', 'Aggregate'))
        self.assertEqual(views.mapObjectkey('COAD_2')[:2], ('cancer/colon_cancer/networks/panda/Colon_cancer_GEO.csv', 'Aggregate'))
        self.assertEqual(views.mapObjectkey('COAD_2')[4], 'cancers/COAD_cancer')
        with mock.patch.object(views.Geosample.objects, 'get', return_value=self.sample()) as get:
            where = views.mapObjectkey('COAD_2_GSM358341')
            get.assert_called_with(sample='GSM358341')
            self.assertEqual(where[:2], ('cancer/colon_cancer/networks/lioness/Colon_cancer_sample_GSM358341.csv', 'Single sample'))
            self.assertEqual(where[4], 'cancers/COAD_cancer')
            self.assertEqual(views.motifKey('COAD_2_GSM358341', where), 'cancer/colon_cancer/cancer_colon_motif_geo.txt')
            self.assertEqual(views.mapObjectkey('COAD_2_GSM358341', modality='expression')[0], 'cancer/colon_cancer/cancer_colon_expression_geo.txt')
        with mock.patch.object(views.Tcgasample.objects, 'get', return_value=self.sample()) as get:
            slug = 'COAD_1_TCGA_3L_AA1B_01A_11R_A37K_07'
            where = views.mapObjectkey(slug)
            get.assert_called_with(sample='TCGA-3L-AA1B-01A-11R-A37K-07')
            self.assertEqual(where[:2], ('cancer/colon_cancer/networks/lioness/Colon_cancer_sample_TCGA-3L-AA1B-01A-11R-A37K-07.csv', 'Single sample'))
            self.assertEqual(views.motifKey(slug, where), 'cancer/colon_cancer/cancer_colon_motif.txt')
            self.assertEqual(views.mapObjectkey(slug, modality='expression')[0], 'cancer/colon_cancer/cancer_colon_expression_tcga.txt')

    def test_a_glioblastoma_sample_has_the_motif_and_expression_of_its_data_set(self):
        with mock.patch.object(views.Ggnsample.objects, 'get', return_value=mock.Mock(sample='GSM1299517', survival='1')):
            slug = 'GBM_3_GSM1299517'
            where = views.mapObjectkey(slug)
            self.assertEqual(where[:2], ('cancer/glioblastoma_cancer/networks/lioness/GSM1299517.csv', 'Single sample'))
            self.assertEqual(views.motifKey(slug, where), 'cancer/glioblastoma_cancer/cancer_glioblastoma_v_motif.txt')
            self.assertEqual(views.mapObjectkey(slug, modality='expression')[0], 'cancer/glioblastoma_cancer/cancer_glioblastoma_v_expression.txt')
        with mock.patch.object(views.Ggbmd1sample.objects, 'get', return_value=mock.Mock()):
            slug = 'GBM_2_TCGA_02_0001_01C_01R_0177_01'
            where = views.mapObjectkey(slug)
            self.assertEqual(where[0], 'cancer/glioblastoma_cancer/networks/lioness/TCGA-02-0001-01C-01R-0177-01.csv')
            self.assertEqual(views.motifKey(slug, where), 'cancer/glioblastoma_cancer/cancer_glioblastoma_d2_motif.txt')
            self.assertEqual(views.mapObjectkey('GBM_1' + slug[5:], modality='expression')[0], 'cancer/glioblastoma_cancer/cancer_glioblastoma_d1_expression.txt')

    def test_a_pancreatic_cancer_sample_of_the_netbook_has_the_motif_of_the_netbook(self):
        with mock.patch.object(views.Pancreassample.objects, 'get', return_value=mock.Mock()) as get:
            slug = 'PAAD_1_TCGA_2J_AAB1_01A_11R_A41B_07'
            where = views.mapObjectkey(slug)
            get.assert_called_with(sample='TCGA-2J-AAB1-01A-11R-A41B-07')
            self.assertEqual(where[:2], ('cancer/pancreas_cancer/networks/lioness/TCGA-2J-AAB1-01A-11R-A41B-07.csv', 'Single sample'))
            self.assertEqual(views.motifKey(slug, where), views.PANCREAS_NETBOOK_MOTIF)
            self.assertEqual(views.mapObjectkey(slug, modality='expression')[0], 'cancer/pancreas_cancer/pdac_expression_sd_log_04.txt')

    def test_a_file_kept_in_another_bucket_is_read_there_without_credentials(self):
        asked = []
        def client(*args, **settings):
            asked.append(settings)
            return mock.Mock(get_object=mock.Mock(return_value={'Body': io.BytesIO(b'TF1\tENSG1\t1\nTF2\tENSG2\t1\n')}))
        with mock.patch.object(views.boto3, 'client', side_effect=client):
            reader, bucket = views.bucketOf(views.PANCREAS_NETBOOK_MOTIF)
            self.assertEqual(bucket, 'netzoo')
            self.assertEqual(asked[-1]['config'].signature_version, views.UNSIGNED)
            self.assertEqual(views.bucketOf('tissues/motif/tissues_motif.txt')[1], 'granddb')
            self.assertEqual(asked[-1], {})
            edges = views.fetchNetwork(views.PANCREAS_NETBOOK_MOTIF, how='motif')
        self.assertEqual(edges.to_dict('list'), {'source': ['TF1', 'TF2'], 'target': ['ENSG1', 'ENSG2'], 'value': [1, 1]})

    def test_the_motif_of_an_otter_network_has_its_regulators_in_the_columns(self):
        bucket = mock.Mock()
        bucket.get_object.return_value = {'Body': io.BytesIO(b'Row,TF1,TF2\nG1,1,0\nG2,0,1\nG3,1,1\n')}
        with mock.patch.object(views.boto3, 'client', return_value=bucket):
            edges = views.fetchNetwork('cancer/breast_cancer/cancer_breast_otter_motif.csv', how='motif')
        self.assertEqual(list(edges.columns), ['source', 'target', 'value'])
        support = netcache.Support.of(edges[edges['value'] > 0])
        np.testing.assert_array_equal(support.values(['TF1', 'TF2', 'TF1', 'TF2', 'G1'], ['G1', 'G1', 'G3', 'G2', 'TF1']), [1, np.nan, 1, 1, np.nan])

    def test_a_motif_as_a_list_of_edges(self):
        bucket = mock.Mock()
        bucket.get_object.return_value = {'Body': io.BytesIO(b'TF1\tG1\t1\nTF1\tG2\t0\nTF2\tG2\t1\n')}
        with mock.patch.object(views.boto3, 'client', return_value=bucket):
            edges = views.fetchNetwork('tissues/motif/tissues_motif.txt', how='motif')
        self.assertEqual(edges.to_dict('list'), {'source': ['TF1', 'TF1', 'TF2'], 'target': ['G1', 'G2', 'G2'], 'value': [1, 0, 1]})


class CancerPages(SimpleTestCase):
    """The two bar charts of GO terms of a cancer page, which the pages of six cancers do not have."""

    def test_a_page_with_the_charts_gets_their_data_and_their_script(self):
        rows = json.dumps([{'model': 'grandapp.enrichtfs', 'pk': 1, 'fields': {'term': 'response to "stress"', 'go': 'GO:0006950', 'logpval': 3.5}}])
        page = loader.render_to_string('cancerlanding.html', {'slug': 'ACC', 'data4tfs': rows, 'data4genes': '[]', 'data': '[]'})
        for canvas in ('cancerbubble2', 'cancerbubble3'):
            self.assertEqual(page.count('<canvas id="%s"' % canvas), 1)
        self.assertEqual(len(re.findall(r'<script src="[^"]*js/barChartgo\.js[^"]*"></script>', page)), 1)
        given = re.search(r'var data5tfs = JSON\.parse\("(.*)"\);', page).group(1)
        self.assertEqual(json.loads(given.encode().decode('unicode_escape')), json.loads(rows))
        self.assertIn('var data5genes = JSON.parse("[]");', page)

    def test_a_page_without_the_charts_gets_neither(self):
        # views.cancerlanding has no rows for these six: a page that asks for them all the same parses an empty string,
        # and the script of the charts then fails on the rows that are not there
        for code in ('COAD', 'GBM', 'PAAD', 'BRCA', 'LIHC', 'CESC'):
            for given in ({}, {'data4tfs': '', 'data4genes': ''}):
                page = loader.render_to_string('cancerlanding.html', dict(given, slug=code))
                self.assertNotIn('cancerbubble', page, code)
                self.assertNotIn('barChartgo.js', page, code)
                self.assertNotIn('JSON.parse("")', page, code)
                self.assertNotIn('data5', page, code)


class References(SimpleTestCase):
    """The Reference column of the pages: every entry leads to its own publication."""

    names = {'Tissuelanding': ('refs3',), 'Cancerlanding': ('refs2',), 'Celllanding': ('refs2', 'refs3')}

    def migration(self):
        path = os.path.join(settings.BASE_DIR, 'grandapp', 'migrations', '0281_publication_links.py')
        spec = importlib.util.spec_from_file_location('publication_links_migration', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_an_entry_gets_the_doi_and_the_name_of_its_publication(self):
        migration = self.migration()

        class Rows:
            def __init__(self, rows):
                self.rows = rows

            def filter(self, **wanted):
                return Rows([row for row in self.rows if all(row[field] == value for field, value in wanted.items())])

            def update(self, **values):
                for row in self.rows:
                    row.update(values)

        tables = {table: [] for table in self.names}
        for table, name, address, named, doi, after in migration.CHANGES:
            self.assertIn(name, self.names[table])
            tables[table].append(dict({field: named for field in self.names[table]}, refs=address))
        by_hand = {'refs': 'https://doi.org/10.1000/new', 'refs2': 'New et al. (2027)'}
        tables['Cancerlanding'].append(dict(by_hand))
        apps = mock.Mock(get_model=lambda app, table: type('Model', (), {'objects': Rows(tables[table])}))
        before = json.dumps(tables, sort_keys=True)

        migration.change(True)(apps, None)
        self.assertEqual(tables['Cancerlanding'].pop(), by_hand)        # an address the migration does not know stays
        for (table, name, address, named, doi, after), row in zip(migration.CHANGES, sum(tables.values(), [])):
            self.assertEqual([row['refs']] + [row[field] for field in self.names[table]],
                             ['https://doi.org/' + doi] + [after] * len(self.names[table]))
            self.assertRegex(doi, r'^10\.\d{4,}/\S+$')
            self.assertNotRegex(doi, r'10\.48550/|10\.1101/20')         # the DOI of a preprint on arXiv or bioRxiv
            self.assertRegex(after, r'^[A-Z][A-Za-z -]+ et al\. \(20\d\d\)$')
        # the two articles that shared one address
        self.assertEqual({row['refs2']: row['refs'].rsplit('/', 1)[-1] for row in tables['Celllanding']},
                         {'Ben Guebila et al. (2023)': 's13059-023-02877-1', 'Weighill et al. (2022)': 'gr.275107.120',
                          'Ben Guebila et al. (2022)': 'gkab778'})

        tables['Cancerlanding'].append(by_hand)
        migration.change(False)(apps, None)
        self.assertEqual(json.dumps(tables, sort_keys=True), before)

    def shown(self, page):
        """For each book icon of a page, the pop-ups it opens: their text and their link."""
        popups = re.findall(r'<div class="modal fade" id="([^"]+)".*?<div class="modal-body">(.*?)</div>', page, re.S)
        icons = re.findall(r'<a href="#"[^>]*><i class="fas fa-book"[^>]*>', page)
        targets = [re.search(r'data-bs-toggle="modal" data-bs-target="#([^"]+)"', icon).group(1) for icon in icons]
        return [[(' '.join(re.sub(r'<[^>]+>', '', text).split()), re.findall(r'href="([^"]+)"', text)) for name, text in popups if name == target]
                for target in targets]

    def test_the_icon_of_a_cancer_entry_opens_its_own_publication(self):
        entries = [{'tool': tool, 'netzoo': netzoo, 'refs': 'https://doi.org/10.1000/%d' % i, 'refs2': 'Author%d et al. (2024)' % i}
                   for i, (tool, netzoo) in enumerate((('PANDA', 'netZooPy'), ('BONOBO', 'netZooPy'), ('PANDA', 'netZooR'),
                                                       ('PANDA', 'netZooM'), ('OTTER', 'netZooM'), ('OTTER', 'netZooM')))]
        with mock.patch.object(filelabels, 'apart', return_value=''):
            page = loader.render_to_string('cancerlanding.html', {'slug': 'BRCA', 'cancerlanding': [models.Cancerlanding(**entry) for entry in entries]})
        self.assertEqual(self.shown(page), [[('Please check the reference %s at the following link.' % entry['refs2'], [entry['refs']])]
                                            for entry in entries])
        names = re.findall(r' id="(exampleModal[^"]*)"', page)
        self.assertEqual((len(names), len(set(names))), (12, 12))

    def test_a_drug_page_gives_the_publication_of_the_network_and_the_pubchem_page_of_the_drug(self):
        drug = models.Druglanding(drug='vorinostat', tool='PANDA-LIONESS', refs='https://pubchem.ncbi.nlm.nih.gov/compound/vorinostat')
        page = loader.render_to_string('drugslanding.html', {'drugslanding': [drug], 'drugdesc': {'image_name': 'vorinostat'}})
        self.assertEqual(self.shown(page), [[('Please check the reference Ben Guebila et al. (2022) at the following link.',
                                              ['https://doi.org/10.1093/nar/gkab778'])]])
        self.assertEqual(re.findall(r'<a [^>]*href ?= ?"%s"[^>]*>(.*?)</a>' % re.escape(drug.refs), page), ['vorinostat'])


class CluregVersion(SimpleTestCase):
    """The version of CLUEreg on its page, and what it says of the database."""

    def test_the_page_names_the_version_and_the_size_of_the_database(self):
        for name, half in (('sparse_cmapregtf', 'tfs'), ('sparse_cmapreg', 'genes')):
            with np.load(os.path.join(settings.BASE_DIR, 'src', 'cluereg', 'data', name + '.npz')) as matrix:
                self.assertEqual(sorted(matrix['shape']), sorted((2 * views.CLUEREG[half], views.CLUEREG['compounds'])))
        page = loader.render_to_string('analysis.html', {'geneform': views.GeneForm(auto_id=True), 'analyses_count': 1, 'cluereg': views.CLUEREG})
        version = ' '.join(re.sub(r'<[^>]+>', '', re.search(r'<p [^>]*id="clueregversion">(.*?)</p>', page, re.S).group(1)).split())
        self.assertEqual(version, 'CLUEreg version: %s &middot; 19,812 compounds, targeting of 644 TFs and 12,282 genes' % views.CLUEREG['version'])
        self.assertEqual(page.count('19,812'), 3)           # the version, the tour and the description give one number


class ClueregAddress(SimpleTestCase):
    """CLUEreg is at /cluereg/; /analysis/, its address until December 2026, leads there."""
    def test_page_script_and_api_have_their_own_address(self):
        self.assertEqual(reverse('analysis'), '/cluereg/')
        for path, name in (('/cluereg/', 'analysis'), ('/cluereg/signature.py', 'cluereg-signature'), ('/api/v1/cluereg/', 'api-cluereg')):
            self.assertEqual(resolve(path).url_name, name)

    def test_old_address(self):
        response = self.client.get('/analysis/?utm_source=paper')
        self.assertEqual((response.status_code, response['Location']), (301, '/cluereg/?utm_source=paper'))
        response = self.client.post('/analysis/', {'contentup': 'AHR'})
        self.assertEqual((response.status_code, response['Location']), (308, '/cluereg/'))

    def test_no_page_links_the_old_address(self):
        for path in glob.glob(os.path.join(settings.BASE_DIR, 'grandapp', 'templates', '**', '*.html'), recursive=True):
            with open(path, encoding='utf-8') as page:
                self.assertNotIn('/analysis/', page.read(), path)


class CellPages(SimpleTestCase):
    """The two charts at the top of a cell line page: two bar charts, or on five pages two scatter charts.
    Each pair has its own script, which fails on a page without its canvases."""

    scatter = ('mirna', 'lcl', 'fibroblast_gtex', 'k562', 'gm12878')
    bars = ('Lung_Cancer', 'Fibroblast', 'Engineered', 'ipsc', 'cm')

    def scripts(self, page):
        return {name: len(re.findall(r'<script src="[^"]*js/%s\.js[^"]*"></script>' % name, page))
                for name in ('exptfs', 'scatterChartcell')}

    def canvases(self, page):
        return sorted(re.findall(r'<canvas id="(cellbar\w+|scatterChart\w*)"', page))

    def test_a_page_with_the_bar_charts_gets_their_script_alone(self):
        for slug in self.bars:
            page = loader.render_to_string('celllanding.html', {'slug': slug})
            self.assertEqual(self.canvases(page), ['cellbargenes', 'cellbartf'], slug)
            self.assertEqual(self.scripts(page), {'exptfs': 1, 'scatterChartcell': 0}, slug)

    def test_a_page_with_the_scatter_charts_gets_their_script_alone(self):
        for slug in self.scatter:
            page = loader.render_to_string('celllanding.html', {'slug': slug})
            self.assertEqual(self.canvases(page), ['scatterChart', 'scatterChart2'], slug)
            self.assertEqual(self.scripts(page), {'exptfs': 0, 'scatterChartcell': 1}, slug)

    def test_the_lcl_page_lists_the_genotypes_the_qbic_table_and_the_eqtls_of_its_egret_entry(self):
        files = {'genotype': 'https://x/genotypes.txt', 'qbic': 'https://x/qbic_LCL.txt', 'eqtl': 'https://x/eqtl.txt'}
        entries = [models.Tissuelanding(tool='PANDA', samples=146), models.Celllanding(tool='EGRET', samples=119, **files),
                   models.Tissuelanding(tool='PUMA', samples=146)]
        for slug, inputs in (('lcl', 3), ('fibroblast_gtex', 0)):
            with mock.patch.object(filelabels, 'apart', return_value=''):
                page = loader.render_to_string('celllanding.html', {'slug': slug, 'celllanding': entries})
            table = page.split('id="tissuestabletcga"')[1].split('</table>')[0]
            head, body = table.split('</thead>')
            names = [name for name in ('Genotypes', 'QBIC', 'eQTLs') if '<th scope="col">%s<br>' % name in head]
            self.assertEqual(len(names), inputs, slug)
            # one cell for each column, whatever the tool of the entry
            columns = len(re.findall(r'<th[ >]', head))
            for row in body.split('<tr>')[1:]:
                self.assertEqual(len(re.findall(r'<t[hd][ >]', row)), columns, slug)
            self.assertEqual([address for address in files.values() if '<a href="%s"' % address in body], list(files.values()) if inputs else [], slug)


class CellPageSamples(SimpleTestCase):
    """A cell line page turns four variables of its samples into numbers for its scatter charts, 'NA' where there
    is none.  On the objects in memory, from which the page is made: a page view saves no sample."""

    class Sample:
        def __init__(self, **values):
            self.__dict__.update(values)
            self.saved = 0

        def save(self, *args, **kwargs):
            self.saved += 1

    class Rows(list):
        """What a query of the view returns: a list that answers filter() with itself."""
        def filter(self, *args, **kwargs):
            return self

    def page(self, slug, samples):
        """What the view hands to the template, its queries answered by `samples`."""
        table = mock.Mock(**{'objects.filter.return_value': self.Rows(samples)})
        landings = mock.Mock(**{'objects.filter.return_value': self.Rows()})
        landing = mock.Mock(samples=len(samples), cancer='Lung Cancer')
        with mock.patch.object(views, 'Cellsample', table), mock.patch.object(views, 'Egret', table), \
                mock.patch.object(views, 'Celllanding', landings), mock.patch.object(views, 'get_object_or_404', return_value=landing), \
                mock.patch.object(views, 'serialize_samples', side_effect=list), \
                mock.patch.object(views, 'render', side_effect=lambda request, template, context: context), \
                mock.patch('builtins.print'):
            return views.celllanding(RequestFactory().get('/cell/%s/' % slug), slug)

    def test_a_page_view_converts_in_memory_and_saves_no_sample(self):
        for slug in ('Lung_Cancer', 'mirna'):
            samples = [self.Sample(age='63', cas9act='NA', mutrate='259.732', doublt=''),
                       self.Sample(age=None, cas9act='0.5', mutrate='-', doublt='979')]
            page = self.page(slug, samples)
            self.assertEqual([(s.age, s.cas9act, s.mutrate, s.doublt) for s in samples],
                             [(63.0, 'NA', 259.732, 'NA'), ('NA', 0.5, 'NA', 979.0)], slug)
            self.assertEqual(sum(s.saved for s in samples), 0, slug)
            self.assertEqual(page['data'], samples, slug)                       # what the charts get: these very objects
            self.assertIs(page['cellsample'][0], samples[0], slug)              # and the tables

    def test_samples_without_the_four_variables_are_not_saved_either(self):
        for slug in ('ipsc', 'cm'):
            samples = [self.Sample(sample='S1'), self.Sample(sample='S2')]      # the rows of these two pages have none of the four
            self.page(slug, samples)
            self.assertEqual({(s.age, s.cas9act, s.mutrate, s.doublt) for s in samples}, {('NA', 'NA', 'NA', 'NA')}, slug)
            self.assertEqual(sum(s.saved for s in samples), 0, slug)


class DrugPageSamples(SimpleTestCase):
    """A drug page rounds the value `infl` of its samples; its table and the data of its charts are made from them.
    On the objects in memory: a page view saves neither the samples nor the description of the drug."""

    STORED = (('All', '-'), ('A375', '0.123456'), ('MCF7', '1'), ('PC3', ''))       # cell line and `infl` of each row

    def page(self, drug):
        """What the view hands to the template, and how many times it saved a row."""
        def query(**kwargs):        # as a table does, new objects with the stored values for every query
            return [models.Drugsample(pk=i, pert_iname=drug, cell_id=cell, infl=infl) for i, (cell, infl) in enumerate(self.STORED, 1)]
        with mock.patch.object(views, 'Drugsample', mock.Mock(**{'objects.all.return_value.filter.side_effect': query})), \
                mock.patch.object(views, 'Druglanding', mock.Mock(**{'objects.all.return_value.filter.return_value': []})), \
                mock.patch.object(views, 'get_object_or_404', return_value=models.Drugdesc(pert_iname=drug)), \
                mock.patch.object(models.Drugsample, 'save') as sample, mock.patch.object(models.Drugdesc, 'save') as description, \
                mock.patch.object(views, 'render', side_effect=lambda request, template, context: context), \
                mock.patch('builtins.print'):
            page = views.druglanding(RequestFactory().get('/drugs/%s_drug/' % drug))
        return page, sample.call_count + description.call_count

    def test_a_page_view_rounds_in_memory_and_saves_nothing(self):
        page, saves = self.page('vorinostat')
        self.assertEqual(saves, 0)
        self.assertEqual([s.infl for s in page['drugsample']], ['-', '0.1235', '1.0', ''])
        self.assertEqual([(row['fields']['cell_id'], row['fields']['infl']) for row in json.loads(page['data'])],
                         [('A375', '0.1235'), ('MCF7', '1.0'), ('PC3', '')])        # the charts: the same values, without 'All'

    def test_the_name_of_the_drawing_is_set_without_saving_the_description(self):
        for drug, drawing in (('vorinostat', 'vorinostat'), ('atenolol-(+/-)', 'atenolol-(+-)')):
            page, saves = self.page(drug)
            self.assertEqual((page['drugdesc'].image_name, saves), (drawing, 0))


class ContactForm(SimpleTestCase):
    """The contact form, on the contact page and on the page that says thank you: the visitor's browser
    sends it to FormSubmit, which emails it."""

    def test_the_form_goes_to_formsubmit_with_what_it_needs(self):
        for path in ('/about/', '/thanks/'):
            page = self.client.get(path).content.decode()
            form = re.search(r'<form id="contactform" action="https://formsubmit\.co/[0-9a-f]{32}" method="post">(.*?)</form>', page, re.S)
            self.assertIsNotNone(form, path)
            self.assertEqual(re.findall(r'<(?:input|textarea)[^>]* name="(\w+)"', form.group(1)),
                             ['_next', '_template', '_captcha', '_honey', 'name', 'email', '_subject', 'message'], path)
            self.assertIn('name="_next" value="https://grand.networkmedicine.org/thanks/"', form.group(1), path)

    def test_neither_our_address_nor_a_csrf_token_is_in_the_page(self):
        for path in ('/about/', '/thanks/'):
            page = self.client.get(path).content.decode()
            self.assertNotIn('csrfmiddlewaretoken', page, path)
            self.assertNotRegex(page, r'@(gmail|hsph|channing)', path)

    def test_formsubmit_sees_the_name_of_the_site(self):
        """It refuses a message without one.  Every other page keeps the default, which shows nothing."""
        self.assertEqual(self.client.get('/about/')['Referrer-Policy'], 'strict-origin-when-cross-origin')
        self.assertEqual(self.client.get('/no-such-page/')['Referrer-Policy'], 'same-origin')

    @override_settings(ALLOWED_HOSTS=['*'])
    def test_the_form_opens_under_one_name_of_the_site(self):
        """FormSubmit is switched on for each name apart."""
        page = self.client.get('/about/', headers={'host': 'www.grand.networkmedicine.org'})
        self.assertEqual((page.status_code, page['Location']), (302, 'https://grand.networkmedicine.org/about/'))

    def test_a_page_opened_before_the_change_is_not_told_that_its_message_was_sent(self):
        self.assertEqual(self.client.post('/about/', {'contact_name': 'A'}).status_code, 405)


class NamedSelection(SimpleTestCase):
    table = pd.DataFrame(np.arange(12.0).reshape(3, 4), index=['MYC', 'TP53', 'hsa-miR-21-5p'], columns=['G1', 'G2', 'G3', 'G4'])

    def test_regulators_are_matched_as_typed(self):
        chosen, found, entered, matched = views.selectgenes(self.table, 'by tf', False, ' TP53 \r\nhsa-miR-21-5p\r\n\r\nNOPE\n', False, False)
        self.assertEqual((list(chosen.index), found, entered, matched), (['TP53', 'hsa-miR-21-5p'], 'found', 3, 2))
        chosen, found, entered, matched = views.selectgenes(self.table, 'by tf', False, 'NOPE', False, False)
        self.assertEqual((chosen.shape, found, entered, matched), ((3, 4), '', 1, 0))

    def test_genes_named_as_the_network_names_them_need_no_lookup(self):
        chosen, found, entered, matched = views.selectgenes(self.table, 'by gene', 'G3\r\n G1 \r\n', False, False, False)
        self.assertEqual((list(chosen.columns), found, entered, matched), (['G1', 'G3'], 'found', 2, 2))

    def test_no_selection(self):
        chosen, found, entered, matched = views.selectgenes(self.table, 'nosel', False, False, False, False)
        self.assertTrue(chosen.equals(self.table))
        self.assertEqual((found, entered, matched), ('', 0, 0))


class SendTo(SimpleTestCase):
    def test_the_lists_a_targeting_page_carries(self):
        tfs   = pd.DataFrame({'TF': ['A', 'B', 'C'], 'tar': [1.5, -0.2, 0.0]})
        genes = pd.DataFrame({'index': ['G1', 'G2'], 'tar': [-1.0, 2.0]})
        self.assertEqual(views._sendto(tfs, genes),
                         {'tfs': 'A\nB\nC', 'genesup': 'G2', 'genesdown': 'G1', 'tfsup': 'A', 'tfsdown': 'B'})

    def test_the_lists_a_button_sends(self):
        request = RequestFactory().post('/disease/', {'sent': 'tfs', 'tfs': ' A \r\n\r\nB\n'})
        self.assertEqual(views._sent(request, 'tfs'), 'A\nB')
        self.assertEqual(views._sent(request, 'genesup'), '')


class FileLabels(SimpleTestCase):
    """What the pages and the API call a file: about what, from which data, with which tool, holding what."""
    bucket = 'https://granddb.s3.us-east-2.amazonaws.com/'

    def tissue(self, **fields):
        entry = dict(tissue='Lung', tool='PANDA', netzoo='netZooM', netzooRel='0.1', reg='TF', motifDesc='Motif', samples='427',
                     network=self.bucket + 'tissues/networks/Lung.csv', ppi=self.bucket + 'tissues/ppi/tissues_ppi.txt',
                     ppiLink='https://string-db.org/', motif=self.bucket + 'tissues/motif/tissues_motif.txt',
                     expression=self.bucket + 'tissues/expression/Lung.csv', expLink='https://gtexportal.org/',
                     script=self.bucket + 'tissues/scripts/reproducetissue22Network.m', cardtissue='#cardtissue')
        return models.Tissuelanding(**{**entry, **fields})

    def cancer(self, **fields):
        entry = dict(cancer='Colon cancer', dataset='TCGA', tool='PANDA', netzoo='netZooM', netzooRel='0.1', regulator='TF', samples='445',
                     network=self.bucket + 'cancer/colon_cancer/networks/panda/Colon_cancer_TCGA.csv',
                     ppi=self.bucket + 'cancer/colon_cancer/ppi/cancer_colon_ppi.txt', motif=self.bucket + 'cancer/colon_cancer/motif/cancer_colon_motif.txt',
                     expression=self.bucket + 'cancer/colon_cancer/expression/cancer_colon_expression.txt',
                     script=self.bucket + 'cancer/colon_cancer/scripts/reproducecancer1Network.m')
        return models.Cancerlanding(**{**entry, **fields})

    def test_a_label_says_about_what_from_where_with_what_and_what_it_holds(self):
        lung = self.tissue()
        self.assertEqual(filelabels.entryLabel(lung), 'Lung · GTEx · PANDA')
        self.assertEqual([filelabels.fileLabel(lung, link) for link in ('network', 'ppi', 'ppiLink', 'motif', 'expression', 'expLink', 'script')],
                         ['Lung · GTEx · PANDA · network (CSV)', 'Lung · GTEx · PANDA · PPI prior (TXT)', 'Lung · GTEx · PANDA · source of the PPI prior',
                          'Lung · GTEx · PANDA · motif prior (TXT)', 'Lung · GTEx · PANDA · expression (CSV)', 'Lung · GTEx · PANDA · source of the expression data',
                          'Lung · GTEx · PANDA · code to reproduce the network (MATLAB script)'])
        self.assertEqual(filelabels.fileLabel(self.cancer(dataset='GEO'), 'network'), 'Colon cancer · GEO · PANDA · network (CSV)')
        cells = models.Celllanding(cancer='Skin Cancer', dataset='CCLE', tool='LIONESS', reg='TF', motif=self.bucket + 'cells/motif/regMatCont2ProcessedEdges.csv')
        self.assertEqual(filelabels.fileLabel(cells, 'motif'), 'Skin Cancer · CCLE · LIONESS · motif prior (CSV)')
        self.assertEqual(filelabels.entryLabel(models.Celllanding(cancer='All', dataset='CCLE', tool='DRAGON')), 'All cell lines · CCLE · DRAGON')

    def test_the_files_of_the_drugs_are_those_of_all_the_drugs(self):
        drug = models.Druglanding(drug='10-DEBC', tool='PANDA-LIONESS', network='', ppi='https://granddb.s3.amazonaws.com/drugs/drugs_ppi.txt',
                                  expression='https://granddb.s3.amazonaws.com/drugs/drugExpression/Drugs_Gene_Expression_AllSamples.csv')
        self.assertEqual(filelabels.entryLabel(drug), '10-DEBC · Connectivity Map · PANDA-LIONESS')
        self.assertEqual(filelabels.fileLabel(drug, 'ppi'), 'Small-molecule drugs · Connectivity Map · PANDA-LIONESS · PPI prior (TXT)')
        self.assertEqual(filelabels.fileLabel(drug, 'expression'), 'Small-molecule drugs · Connectivity Map · PANDA-LIONESS · expression (CSV)')
        self.assertEqual(filelabels.fileLabel(drug, 'script', 'https://github.com/QuackenbushLab/grand/blob/master/src/builddbDf/drugs/reproduceDrugNetwork.ipynb'),
                         'Small-molecule drugs · Connectivity Map · PANDA-LIONESS · code to reproduce the network (Jupyter notebook)')
        self.assertEqual(filelabels.fileLabel(drug, 'network'), '')
        self.assertEqual(filelabels.apart(drug), '')

    def test_the_format_is_read_from_the_end_of_the_address(self):
        written = {'a/b/Lung.csv': 'CSV', 'a/prior.TXT': 'TXT', 'a/table.tsv': 'TSV', 'a/samples.tar.gz': 'tar.gz', 'data/ipsc.tgz': 'tar.gz',
                   'data/net_ggn.RData': 'RData', 'lioness-TCGA-AY-A71X-01A-438.h5': 'HDF5', 'CCLE_miRNA_20181103.gct': 'GCT', 'k562.vcf': 'VCF',
                   'reproducetissue1Network.m': 'MATLAB script', 'netbooks/tcga_networks.ipynb': 'Jupyter notebook', 'tcga_wfs.nf': 'Nextflow workflow',
                   'tissues/reproduceBonoboThyroid.py': 'Python script', 'cells/reproduceEgretBanovich.R': 'R script',
                   'cells/reproduceEgretCellLines.R': 'R script',
                   'a/Lung.csv?versionId=3': 'CSV', 'https://zenodo.org/record/838734#.YPsYy1NKiL8': '', 'https://string-db.org/': '', '': '', None: ''}
        self.assertEqual({address: filelabels.fileFormat(address) for address in written}, written)

    def test_no_label_where_an_entry_has_no_file(self):
        for nothing in ('', '-', 'NA', None, '  '):
            self.assertEqual(filelabels.fileLabel(self.tissue(ppi=nothing), 'ppi'), '')
        self.assertEqual(filelabels.sampleLabel('TCGA-2L-AAQE-01A-11R-A39D-07', 'NA'), '')
        self.assertEqual(filelabels.sampleLabel('TCGA-2L-AAQE-01A-11R-A39D-07', '-'), '')

    def test_an_entry_of_single_sample_networks_leads_to_its_samples(self):
        entry = self.cancer(tool='PANDA-LIONESS', network='#cardtissuetcga')
        self.assertEqual(filelabels.fileLabel(entry, 'network'), 'Colon cancer · TCGA · PANDA-LIONESS · single-sample networks, listed on this page')
        self.assertEqual(filelabels.fileLabel(self.tissue(tool='PANDA-LIONESS'), 'cardtissue'), 'Lung · GTEx · PANDA-LIONESS · single-sample networks, listed on this page')

    def test_a_network_of_mirnas_names_its_inputs_as_they_are(self):
        puma = self.tissue(tool='PUMA', reg='miRNA', motifDesc='TargetScan', ppi='-', motif=self.bucket + 'tissues/motif/tissue_TargetScan_prior.txt')
        self.assertEqual(filelabels.fileLabel(puma, 'motif'), 'Lung · GTEx · PUMA · miRNA target prior (TXT)')
        self.assertEqual(filelabels.fileLabel(puma, 'ppi'), '')
        dragon = models.Celllanding(cancer='All', dataset='CCLE', tool='DRAGON', reg='miRNA', motif='', ppi=self.bucket + 'cells/expression/CCLE_miRNA_20181103.gct',
                                    ppiLink='https://depmap.org/', expression=self.bucket + 'cells/expression/CCLE_expression.csv', expLink='https://depmap.org/')
        self.assertEqual([filelabels.fileLabel(dragon, link).split(' · ')[-1] for link in ('ppi', 'ppiLink', 'expression', 'expLink', 'motif')],
                         ['miRNA expression (GCT)', 'source of the miRNA expression', 'gene expression (CSV)', 'source of the gene expression', ''])

    def test_an_entry_with_two_priors_says_which_is_which(self):
        thyroid = self.tissue(tissue='Thyroid', tool='BONOBO-PANDA', motifDesc='Motif male', motifDesc2='Motif female',
                              motif=self.bucket + 'tissues/motif/MotifPriorGencode_p5.txt', motif2=self.bucket + 'tissues/motif/MotifPriorGencode_p5_female.txt')
        self.assertEqual(filelabels.fileLabel(thyroid, 'motif'), 'Thyroid · GTEx · BONOBO-PANDA · motif prior, male (TXT)')
        self.assertEqual(filelabels.fileLabel(thyroid, 'motif2'), 'Thyroid · GTEx · BONOBO-PANDA · motif prior, female (TXT)')
        self.assertEqual(filelabels.fileLabel(self.tissue(motif2='-'), 'motif'), 'Lung · GTEx · PANDA · motif prior (TXT)')

    def test_entries_that_would_read_the_same_are_told_apart(self):
        entries = [self.tissue(id=1), self.tissue(id=2, tool='PANDA-LIONESS'),
                   self.tissue(id=3, tool='PUMA', reg='miRNA', netzooRel='0.3', motifDesc='miRanda'),
                   self.tissue(id=4, tool='PUMA', reg='miRNA', netzooRel='0.3', motifDesc='TargetScan'),
                   self.cancer(id=1), self.cancer(id=2, dataset='GEO'), self.cancer(id=3, netzoo='netZooPy', netzooRel='0.9.13', samples='444'),
                   self.cancer(id=15, cancer='Glioblastoma cancer', samples='522'), self.cancer(id=16, cancer='Glioblastoma cancer', samples='431'),
                   self.cancer(id=20, cancer='Liver cancer'), self.cancer(id=21, cancer='Liver cancer')]
        tissues, cancers = filelabels.distinguish(entries[:4]), filelabels.distinguish(entries[4:])
        self.assertEqual(tissues, {3: 'miRanda prior', 4: 'TargetScan prior'})
        # by the release where it differs, by the number of samples where it does not; nothing where nothing differs
        self.assertEqual(cancers, {1: 'netZooM 0.1', 3: 'netZooPy 0.9.13', 15: '522 samples', 16: '431 samples'})
        labels = [filelabels.fileLabel(entry, 'network', None, tissues[entry.pk]) for entry in entries[2:4]]
        labels += [filelabels.fileLabel(entry, 'network', None, cancers[entry.pk]) for entry in (entries[4], entries[7])]
        self.assertEqual(labels, ['Lung · GTEx · PUMA (miRanda prior) · network (CSV)', 'Lung · GTEx · PUMA (TargetScan prior) · network (CSV)',
                                  'Colon cancer · TCGA · PANDA (netZooM 0.1) · network (CSV)', 'Glioblastoma cancer · TCGA · PANDA (522 samples) · network (CSV)'])
        self.assertEqual(filelabels.entryLabel(entries[6], cancers[3]), 'Colon cancer · TCGA · PANDA (netZooPy 0.9.13)')

    def test_networks_of_a_part_of_the_samples_and_of_data_run_twice(self):
        men = self.tissue(id=1, subset='male', run='August 2023', samples='395')
        first = self.tissue(id=2, subset='male', run='February 2023', samples='397')
        other = self.tissue(id=3, subset='male', dataset='LGRC', samples='49')
        whole = self.tissue(id=4)
        self.assertEqual(filelabels.entryLabel(other), 'Lung, male · LGRC · PANDA')
        told = filelabels.distinguish([men, first, other, whole])
        self.assertEqual(told, {1: 'run of August 2023', 2: 'run of February 2023'})
        self.assertEqual(filelabels.fileLabel(men, 'network', None, told[1]), 'Lung, male · GTEx · PANDA (run of August 2023) · network (CSV)')
        luad = self.cancer(cancer='Lung adenocarcinoma', subset='by sex', tool='PANDA-LIONESS', network='#cardtcga_2023_08',
                           motifDesc='Motif male', motifDesc2='Motif female', motif2=self.bucket + 'cancer/lung_cancer/x_female_motif.tsv')
        self.assertEqual(filelabels.fileLabel(luad, 'network'), 'Lung adenocarcinoma, by sex · TCGA · PANDA-LIONESS · single-sample networks, listed on this page')
        self.assertEqual(filelabels.fileLabel(luad, 'motif2'), 'Lung adenocarcinoma, by sex · TCGA · PANDA-LIONESS · motif prior, female (TSV)')
        # an entry of a cancer has one prior unless it names a second one
        self.assertEqual(filelabels.fileLabel(self.cancer(), 'motif'), 'Colon cancer · TCGA · PANDA · motif prior (TXT)')
        self.assertEqual(filelabels.fileLabel(self.cancer(), 'motif2'), '')

    def test_the_table_of_an_entry_is_read_once_for_all_its_labels(self):
        entries = [self.cancer(id=1), self.cancer(id=3, netzoo='netZooPy', netzooRel='0.9.13')]
        with mock.patch.dict(filelabels._apart, clear=True), mock.patch.object(models.Cancerlanding.objects, 'all', return_value=entries) as read:
            self.assertEqual([filelabels.apart(entry) for entry in entries * 3], ['netZooM 0.1', 'netZooPy 0.9.13'] * 3)
            self.assertEqual(read.call_count, 1)
            with mock.patch.object(filelabels.time, 'monotonic', return_value=filelabels.time.monotonic() + filelabels.KEEP + 1):
                filelabels.apart(entries[0])
            self.assertEqual(read.call_count, 2)

    def test_a_file_of_one_sample_and_the_file_of_all_samples(self):
        self.assertEqual(filelabels.sampleLabel('GSM358341', self.bucket + 'cancer/colon_cancer/networks/lioness/Colon_cancer_sample_GSM358341.csv'), 'GSM358341 · network (CSV)')
        self.assertEqual(filelabels.sampleLabel('TCGA-AY-A71X-01A-12R-A37K-07', self.bucket + 'cancer/colon_cancer/lioness_tcga_coad/lioness-TCGA-AY-A71X-01A-438.h5'),
                         'TCGA-AY-A71X-01A-12R-A37K-07 · network (HDF5)')
        self.assertEqual(filelabels.sampleLabel('ACH-000008', '.csv'), 'ACH-000008 · network (CSV)')
        self.assertEqual(filelabels.sampleLabel('All', self.bucket + 'tissues/networks/lioness/Lung_AllSamples.csv'), 'All samples · networks, one row per edge (CSV)')
        self.assertEqual(filelabels.sampleLabel('All', self.bucket + 'cancer/glioblastoma_cancer/networks/lioness/Gbm_cancer_GGN_AllSamples.txt'), 'All samples · networks, one row per edge (TXT)')
        self.assertEqual(filelabels.sampleLabel('ASG001_MCF7_24H:F13', 'TFtargeting_ASG001_MCF7_24H:F13.csv', 'TF targeting scores'), 'ASG001_MCF7_24H:F13 · TF targeting scores (CSV)')
        self.assertEqual(filelabels.sampleLabel('All', 'Drugs_Gene_Targeting_AllSamples.csv', 'gene targeting scores'), 'All samples · gene targeting scores (CSV)')

    def test_a_page_writes_the_labels_with_three_tags(self):
        page = Template("{% load filelabels %}<div aria-label=\"{% entrylabel entry %}\"><a title=\"{% filelabel entry 'network' %}\">Adj</a>"
                        "<a title=\"{% filelabel entry 'script' 'https://example.org/run.m' %}\">Code</a>"
                        "<a title=\"{% samplelabel sample.name sample.link %}\">Adj</a><a title=\"{% samplelabel 'All' table %}\">Edg</a>"
                        "<a title=\"{% samplelabel sample.name sample.link 'TF targeting scores' %}\">tt</a></div>")
        entry = self.cancer(cancer='Head & Neck "squamous" carcinoma')
        with mock.patch.object(filelabels, 'apart', return_value='netZooR 0.9'):
            written = page.render(Context({'entry': entry, 'sample': {'name': 'TCGA-01', 'link': 'a/TCGA-01.h5'}, 'table': 'a/All.txt'}))
        self.assertEqual(written, '<div aria-label="Head &amp; Neck &quot;squamous&quot; carcinoma · TCGA · PANDA (netZooR 0.9)">'
                                  '<a title="Head &amp; Neck &quot;squamous&quot; carcinoma · TCGA · PANDA (netZooR 0.9) · network (CSV)">Adj</a>'
                                  '<a title="Head &amp; Neck &quot;squamous&quot; carcinoma · TCGA · PANDA (netZooR 0.9) · code to reproduce the network (MATLAB script)">Code</a>'
                                  '<a title="TCGA-01 · network (HDF5)">Adj</a><a title="All samples · networks, one row per edge (TXT)">Edg</a>'
                                  '<a title="TCGA-01 · TF targeting scores (HDF5)">tt</a></div>')

    def test_every_link_to_a_file_of_the_network_pages_has_its_label(self):
        files = 'network|script|ppiLink|ppi|motif2|motif|expression|expLink|genotype|qbic|eqtl'
        found = {'entry': 0, 'sample': 0}
        for name in ('tissueslanding', 'cancerlanding', 'celllanding', 'drugslanding', 'bonobothy', 'cancerpandasample', 'geobrca', 'lungsets'):
            with open(os.path.join(os.path.dirname(__file__), 'templates', name + '.html')) as handle:
                page = handle.read()
            self.assertNotIn('aria-label="Basic example"', page)
            for link in re.findall(r'<a\b[^>]*>', page):
                of_entry = re.search(r'href="\{\{ ?(tissue|drug)\.(%s) ?\}\}"' % files, link)
                of_sample = re.search(r'href="(\{\{ ?(tissue|drug)\.(link2|linksTF|links|link) ?\}\}|https://granddb[^"]*/cells/networks/[^"]*)"', link)
                if of_entry:
                    self.assertIn('title="{%% filelabel %s \'%s\' %%}"' % of_entry.groups(), link, name)
                    found['entry'] += 1
                if of_sample:
                    self.assertRegex(link, r'title="\{% samplelabel [^%]+ %\}"', name)
                    found['sample'] += 1
        # a link added later is checked above; these only say that the pattern still finds the links
        self.assertGreaterEqual(found['entry'], 40)
        self.assertGreaterEqual(found['sample'], 23)

    def test_the_api_gives_the_label_of_each_entry(self):
        with mock.patch.object(filelabels, 'apart', side_effect=lambda entry: 'netZooM 0.1' if type(entry).__name__ == 'Cancerlanding' else ''):
            self.assertEqual(serializers.CancerlandingSerializer(self.cancer()).data['label'], 'Colon cancer · TCGA · PANDA (netZooM 0.1)')
            self.assertEqual(serializers.TissuelandingSerializer(self.tissue()).data['label'], 'Lung · GTEx · PANDA')
            self.assertEqual(serializers.DruglandingSerializer(models.Druglanding(drug='10-DEBC', tool='PANDA-LIONESS')).data['label'],
                             '10-DEBC · Connectivity Map · PANDA-LIONESS')
        spec = json.loads(self.client.get('/swagger/', {'format': 'openapi'}).content)
        for entry in ('Tissuelanding', 'Cancerlanding', 'Druglanding'):
            self.assertEqual(spec['definitions'][entry]['properties']['label']['readOnly'], True)
            self.assertIn('in that order', spec['definitions'][entry]['properties']['label']['description'])

    def test_the_downloads_page_describes_its_files_in_the_same_order(self):
        with open(os.path.join(os.path.dirname(__file__), 'templates', 'downloads.html')) as handle:
            rows = re.findall(r'<tr>\s*<td>(.*?)</td>\s*<td>(.*?)</td>', handle.read(), flags=re.S)
        self.assertGreaterEqual(len(rows), 80)
        held = ('network', 'single-sample networks', 'gene targeting scores', 'TF targeting scores', 'sample phenotypes', 'gene indegrees')
        for described, name in rows:
            # about what, from which data, with which tool where one tool made the file, and what it holds
            parts = described.split(' · ')
            self.assertIn(len(parts), (3, 4), described)
            self.assertTrue(all(part.strip() for part in parts), described)
            self.assertTrue(parts[-1].startswith(held), described)
            self.assertNotIn(name.strip().rsplit('.', 1)[0], described)
        described = dict((name.strip(), described) for described, name in rows)
        self.assertEqual(described['Lung_AllSamples.csv'], 'Lung · GTEx · PANDA-LIONESS · single-sample networks')
        self.assertEqual(described['net_ggn.RData'], 'Glioblastoma cancer · GGN · PANDA-LIONESS · single-sample networks')
        self.assertEqual(described['panda_LUAD.csv'], 'Lung adenocarcinoma · TCGA · PANDA (netZooR 0.9) · network')


class Identifiers(SimpleTestCase):
    """The names of a visitor's list, in whatever format they have them, as the databases spell them."""

    DATABASE = {'TP53': ['TP53'], 'SEPTIN9': ['SEPTIN9'], 'MARCHF8': ['MARCHF8'], 'THAP12': ['THAP12'],
                'BMAL1': ['BMAL1'], 'POU5F1': ['POU5F1']}

    def ask(self, asked, how):
        """mygene.info as this test stands in for it: every format of TP53, and the two gene names a
        spreadsheet turns into dates."""
        self.asked = asked
        known = {'tp53': 'TP53', 'p53': 'TP53', '7157': 'TP53', '11998': 'TP53', 'ENSG00000141510': 'TP53',
                 'ENST00000269305': 'TP53', 'ENSP00000269305': 'TP53', 'P04637': 'TP53', 'NM_000546': 'TP53',
                 '201746_at': 'TP53', 'SEPT9': 'SEPTIN9', 'MARCH8': 'MARCHF8', 'PRKRIR': 'THAP12',
                 'ARNTL': 'BMAL1', 'OCT4': 'POU5F1'}
        found = {name: [known[name]] for name in asked if name in known}
        if how == 'ens':
            found = {name: ['ENSG00000141510'] for name in found}
        return found

    def convert(self, names, **options):
        options.setdefault('known', self.DATABASE)
        return identifiers.convert(names, ask=self.ask, **options)

    def test_every_format_of_a_name_leads_to_the_same_gene(self):
        for given in ('TP53', 'tp53', 'p53', '7157', 'HGNC:11998', 'ENSG00000141510', 'ENSG00000141510.18',
                      'ENST00000269305', 'ENSP00000269305', 'P04637', 'NM_000546', '201746_at', ' TP53 '):
            found = self.convert([given])
            self.assertEqual(found.converted, ['TP53'], given)
            self.assertEqual(found.unknown, [], given)

    def test_each_format_is_named_as_the_visitor_wrote_it(self):
        shapes = {'TP53': 'symbol', 'ENSG00000141510.18': 'Ensembl gene id', 'ENST00000269305': 'Ensembl transcript id',
                  'ENSP00000269305': 'Ensembl protein id', 'NM_000546': 'RefSeq id', 'P04637': 'UniProt accession',
                  '201746_at': 'probe id', '7157': 'Entrez or HGNC id', '9-Sep': 'spreadsheet date',
                  'Sep-9': 'spreadsheet date'}
        for given, shape in shapes.items():
            self.assertEqual(identifiers.shapeOf(identifiers.tidy(given)), shape, given)

    def test_a_name_the_database_holds_is_kept_as_it_is(self):
        found = self.convert(['TP53', 'PRKRIR'], known={'TP53', 'PRKRIR'})
        self.assertEqual(found.converted, ['TP53', 'PRKRIR'])
        self.assertEqual([name.note for name in found.names], [identifiers.OWN, identifiers.OWN])

    def test_an_older_symbol_is_followed_to_the_name_of_today(self):
        found = self.convert(['PRKRIR', 'ARNTL', 'OCT4'])
        self.assertEqual(found.converted, ['THAP12', 'BMAL1', 'POU5F1'])
        self.assertEqual(found.names[0].note, 'read as THAP12')

    def test_a_gene_name_a_spreadsheet_made_a_date_of_is_read_back(self):
        found = self.convert(['9-Sep', 'Sep-9', '8-MAR'])
        self.assertEqual(found.converted, ['SEPTIN9', 'MARCHF8'])
        self.assertIn('a spreadsheet had turned SEPT9 into a date', found.names[0].note)

    def test_the_two_dates_that_are_two_genes_are_not_guessed(self):
        for given in ('1-MAR', '1-Mar', 'Mar-1', '2-MAR'):
            found = self.convert([given])
            self.assertEqual(found.converted, [], given)
            self.assertIn('please write the one you mean', found.names[0].note)
        self.assertIn('MARCH1', self.convert(['1-MAR']).names[0].note)
        self.assertIn('MARC2', self.convert(['2-MAR']).names[0].note)

    def test_a_name_is_looked_up_once_however_often_it_is_given(self):
        found = self.convert(['SEPT9', '9-Sep', 'SEPT9'])
        self.assertEqual(self.asked, ['SEPT9'])
        self.assertEqual(found.converted, ['SEPTIN9'])

    def test_a_name_the_database_lists_under_an_older_symbol_is_found_by_its_new_one(self):
        found = identifiers.convert(['THAP12'], known={'PRKRIR'}, aliases={'THAP12': 'PRKRIR'}, ask=self.ask)
        self.assertEqual(found.converted, ['PRKRIR'])

    def test_a_gene_the_database_does_not_hold_is_told_apart_from_one_that_is_no_gene(self):
        found = identifiers.convert(['ARNTL', 'NOTAGENE'], known={'TP53'}, ask=self.ask)
        self.assertEqual(found.converted, [])
        self.assertEqual([name.note for name in found.names], [identifiers.NOT_IN_DB, identifiers.NOT_FOUND])

    def test_the_sentence_says_what_was_read_and_what_was_not(self):
        told = self.convert(['TP53', '7157', 'NOTAGENE']).told()
        self.assertIn('2 of the 3 names can be read', told)
        self.assertIn('7157 as TP53', told)
        self.assertIn('1 is not in it: NOTAGENE', told)
        self.assertIn('empty', identifiers.convert([], ask=self.ask).told())

    def test_the_ensembl_ids_of_a_gene_database_come_back(self):
        self.assertEqual(self.convert(['tp53'], how='ens', known={'ENSG00000141510'}).converted, ['ENSG00000141510'])


class ValidateButton(SimpleTestCase):
    """What the Validate button of the two forms answers."""

    def check(self, **sent):
        return views.checkNames(RequestFactory().post('/names/check/', sent))

    def test_the_names_of_a_list_are_read_without_running_the_query(self):
        with mock.patch.object(views, 'convertNames',
                               side_effect=lambda names, **options: identifiers.convert(
                                   names, known={'STAT3'}, ask=lambda asked, how: {})), \
             mock.patch.object(views, 'clueregNames', return_value={'STAT3'}), \
             mock.patch.object(views, 'databaseAliases', return_value={}):
            answer = json.loads(self.check(list='cluereg-tf', names='STAT3, NOTAGENE\nSTAT3').content)
        self.assertEqual((answer['submitted'], answer['found']), (3, 1))
        self.assertEqual([name['database'] for name in answer['names']], ['STAT3', None, 'STAT3'])

    def test_an_empty_or_unknown_list_is_answered_in_a_sentence(self):
        self.assertIn('empty', json.loads(self.check(list='enrichment', names=' ').content)['told'])
        self.assertEqual(self.check(list='somethingelse', names='STAT3').status_code, 400)
        self.assertEqual(self.check(list='enrichment', names='\n'.join(['STAT3'] * 2001)).status_code, 400)
        self.assertEqual(views.checkNames(RequestFactory().get('/names/check/')).status_code, 405)

    def test_the_forms_have_the_button_and_the_address_it_asks(self):
        self.assertTrue(reverse('check-names').startswith('/names/check'))
        for page in ('analysis.html', 'disease.html'):
            with open(os.path.join(os.path.dirname(__file__), 'templates', page)) as handle:
                html = handle.read()
            self.assertIn('>Validate</a>', html, page)
            self.assertIn("fetch('/names/check/'", html, page)


class OneListIsEnough(SimpleTestCase):
    """CLUEreg scores a query with only high-targeted names, or only low-targeted ones."""

    def test_either_list_on_its_own_is_a_complete_query(self):
        from .forms import GeneForm
        common = {'ngenes': 10, 'tfgene': 'TF targeting'}
        self.assertTrue(GeneForm(dict(contentup='STAT3', **common)).is_valid())
        self.assertTrue(GeneForm(dict(contentdown='STAT3', **common)).is_valid())
        self.assertTrue(GeneForm(dict(contentup='STAT3', contentdown='MYC', **common)).is_valid())
        empty = GeneForm(dict(contentup=' ', contentdown='', **common))
        self.assertFalse(empty.is_valid())
        self.assertIn('Enter a list', str(empty.errors))

    def test_the_api_has_said_so_all_along(self):
        with open(os.path.join(os.path.dirname(__file__), 'api_views.py')) as handle:
            self.assertIn("at least one name in 'up' or in 'down'", handle.read())


class ClueregExample(SimpleTestCase):
    """The example of the form is a real comparison, not a list of names in alphabetical order."""

    def page(self):
        with open(os.path.join(os.path.dirname(__file__), 'templates', 'analysis.html')) as handle:
            return handle.read()

    def test_the_example_is_the_colon_cancer_comparison_of_the_netbook(self):
        page = self.page()
        self.assertIn('drug_repurposing_colon_cancer.ipynb', page)
        self.assertIn('Example: colon cancer TFs', page)
        self.assertIn('Example: colon cancer genes', page)
        for name in ('ARID3A', 'FOXP1', 'SMAD3', 'ZBED1'):     # of the TF lists
            self.assertIn(name, page, name)
        self.assertRegex(page, r'ENSG\d{11}')                  # the gene lists

    def test_each_example_list_is_long_enough_to_be_scored(self):
        page = self.page()
        for box in ('contentup', 'contentdown'):
            for lists in re.findall(r'getElementById\("%s"\).value=\'([^\']*)\'' % box, page):
                self.assertGreaterEqual(len(lists.split(r'\n')), 100, box)


class ClueregZScore(SimpleTestCase):
    """The z-score of a result row: where its cosine sits in the compound's own null distribution."""

    def test_it_counts_the_standard_deviations_from_the_mean_of_the_random_cosines(self):
        nulls = np.array([0.0, 0.1, 0.2, 0.3, 0.4])      # mean 0.2, standard deviation 0.158
        self.assertEqual(views.zScore(0.2, nulls), 0.0)
        self.assertEqual(views.zScore(0.5162, nulls), 2.0)
        self.assertEqual(views.zScore(-0.1162, nulls), -2.0)

    def test_a_compound_whose_random_cosines_are_all_the_same_has_none(self):
        self.assertIsNone(views.zScore(0.5, np.zeros(10)))
        self.assertIsNone(views.zScore(0.5, np.array([0.3])))

    def test_the_tables_and_the_own_compound_box_have_the_column(self):
        for page in ('drugresult.html', 'drugresultsimilar.html', 'partials/own_compound.html'):
            with open(os.path.join(os.path.dirname(__file__), 'templates', *page.split('/'))) as handle:
                html = handle.read()
            self.assertIn('<th scope="col">Z ', html, page)
            self.assertIn('zval', html, page)
        self.assertEqual(models.DrugResultUp._meta.get_field('zval').null, True)
        self.assertEqual(models.DrugResultDown._meta.get_field('zval').null, True)

    def test_the_hidden_columns_of_the_tables_moved_with_it(self):
        with open(os.path.join(os.path.dirname(__file__), '..', 'static', 'js', 'barChart.js')) as handle:
            script = handle.read()
        self.assertEqual(script.count('"targets": [ 8,9,10,11,12,13 ]'), 2)
        for page in ('drugresult.html', 'drugresultsimilar.html'):
            with open(os.path.join(os.path.dirname(__file__), 'templates', page)) as handle:
                html = handle.read()
            self.assertIn("js/barChart.js' %}?v=1", html, page)       # the browser keeps a static file for a year
            self.assertIn('dd[13]', html, page)                       # the name of the compound, one place further

    def test_the_api_answers_it_too(self):
        spec = json.loads(self.client.get('/swagger/', {'format': 'openapi'}).content)
        answer = spec['paths']['/cluereg/']['post']['responses']['200']['schema']['properties']
        self.assertIn('z', answer['reverse']['items']['properties'])
        self.assertIn('standard deviations', answer['similar']['items']['properties']['z']['description'])
        self.assertIn('z', answer['own_compound']['properties'])


class PubchemIds(SimpleTestCase):
    """One PubChem identifier for a compound, from the two sources that describe it."""

    KEY = 'CAOTVXGYTWCKQE-BRNYJPRKSA-N'
    OTHER = 'LDCYZAJDBXYCGN-VIFPVBQESA-N'

    def test_the_two_sources_are_followed_where_they_describe_the_same_molecule(self):
        same = 'CAOTVXGYTWCKQE-UHFFFAOYSA-N'                      # another record of the same substance
        self.assertEqual(compounds.agreed('616479', self.KEY, '616479', self.KEY), ('616479', 'agreed'))
        self.assertEqual(compounds.agreed('616479.0', self.KEY, '616479', same), ('616479', 'agreed'))
        self.assertEqual(compounds.agreed('169870', self.KEY, '5702072', same), ('169870', 'same compound'))
        self.assertEqual(compounds.agreed('', self.KEY, '15604015', same), ('15604015', 'only source'))
        self.assertEqual(compounds.agreed('NaN', self.KEY, '15604015', same), ('15604015', 'only source'))
        self.assertEqual(compounds.agreed('135678104', self.KEY, '-666', ''), ('135678104', 'only source'))

    def test_no_identifier_is_shown_where_they_describe_different_molecules(self):
        self.assertEqual(compounds.agreed('6971044', self.KEY, '589768', self.OTHER), ('', 'disagree'))
        self.assertEqual(compounds.agreed('6604934', self.KEY, '', self.OTHER), ('', 'disagree'))
        self.assertEqual(compounds.agreed('NaN', self.KEY, '-666', self.OTHER), ('', 'none'))
        self.assertEqual(compounds.agreed('', '', '', ''), ('', 'none'))

    def test_the_table_of_the_migration_follows_that_rule(self):
        with open(os.path.join(os.path.dirname(__file__), 'migrations', 'data', '0291_pubchem_ids.csv'),
                  newline='') as handle:
            rows = list(csv.DictReader(handle))
        self.assertGreater(len(rows), 100)
        for row in rows:
            self.assertNotEqual(row['pubchem_cid'], row['hub'], row['compound'])   # only what changes is listed
            if row['why'] == 'only source':
                self.assertEqual(row['pubchem_cid'], row['clue'], row['compound'])
            elif row['why'] == 'disagree':
                self.assertEqual(row['pubchem_cid'], '', row['compound'])
        changed = {row['compound']: row for row in rows}
        self.assertEqual(changed['ABC-294640']['pubchem_cid'], '15604015')          # its page showed none
        self.assertEqual(len([row for row in rows if row['pubchem_cid']]), 60)
        self.assertEqual(len([row for row in rows if not row['pubchem_cid']]), 99)

    def test_a_value_clue_does_not_have_is_shown_as_nothing(self):
        self.assertEqual(compounds.shown('-666'), '')
        self.assertEqual(compounds.shown(' -666 '), '')
        self.assertEqual(compounds.shown('NaN'), '')
        self.assertEqual(compounds.shown(None), '')
        self.assertEqual(compounds.shown(float('nan')), '')
        self.assertEqual(compounds.shown(' 2519 '), '2519')
        self.assertEqual(compounds.shown('Cn1cnc2n(C)c(=O)n(C)c(=O)c12'), 'Cn1cnc2n(C)c(=O)n(C)c(=O)c12')

    def test_a_result_row_leaves_out_what_clue_writes_as_minus_666(self):
        table = pd.DataFrame([['caffeine', 'BRD-K02404261', 'trt_cp', 1.0, 'x',
                               'RYYVLZVUVIJVGH', 'RYYVLZVUVIJVGH-UHFFFAOYSA-N',
                               'Cn1cnc2n(C)c(=O)n(C)c(=O)c12', '-666'],
                              ['ABC-294640', '-666', 'trt_cp', 0.0, 'x', '-666', '-666', '-666', '12345']])
        with mock.patch.dict(views._pageCompounds, {'ABC-294640': '15604015'}, clear=True):
            said = views.compoundFacts(table, 0, 'caffeine')
            self.assertEqual(said['pubchem_cid'], '')                   # CLUE has no identifier for it
            self.assertEqual(said['altid'], 'BRD-K02404261')
            self.assertEqual(said['inchi_key'], 'RYYVLZVUVIJVGH-UHFFFAOYSA-N')
            said = views.compoundFacts(table, 1, 'ABC-294640')
            self.assertEqual(said['pubchem_cid'], '15604015')           # its page knows one
            self.assertEqual([said['altid'], said['inchi_key_prefix'], said['inchi_key'],
                              said['canonical_smiles']], ['', '', '', ''])

    def test_the_migration_empties_every_column_that_held_it(self):
        found = importlib.import_module('grandapp.migrations.0292_missing_values')
        held = dict(found.EMPTIED)
        self.assertEqual(held['grandapp_drugsample'], ('modification',))
        for table in ('grandapp_drugresultup', 'grandapp_drugresultdown'):
            self.assertEqual(held[table], ('altid', 'inchi_key_prefix', 'inchi_key', 'canonical_smiles', 'pubchem_cid'))
        fields = {field.name for field in models.DrugResultUp._meta.get_fields()}
        self.assertTrue(set(held['grandapp_drugresultup']).issubset(fields))
        self.assertIn('modification', {field.name for field in models.Drugsample._meta.get_fields()})

    def test_the_result_tables_of_cluereg_take_the_identifier_of_the_page(self):
        with mock.patch.dict(views._pageCompounds, {'ABC-294640': '15604015'}, clear=True):
            self.assertEqual(views.pageCompounds()['ABC-294640'], '15604015')
        for page in ('drugresult.html', 'drugresultsimilar.html'):
            with open(os.path.join(os.path.dirname(__file__), 'templates', page)) as handle:
                self.assertIn("/^\\d+$/.test(dd[12])", handle.read(), page)       # no link where there is no id



class TargetingVolcano(SimpleTestCase):
    """The plot that says how far a network's targeting sits from the networks like it."""

    def test_the_reference_holds_the_five_families(self):
        held = targeting.reference()
        for family in targeting.FAMILIES:
            self.assertIn('%s|networks' % family, held, family)
            for side in ('gene', 'tf'):
                names, total, squares, count = targeting.named(family, side)
                self.assertEqual(len(names), len(total))
                self.assertEqual(len(names), len(squares))
                self.assertEqual(count, len(held['%s|networks' % family]))
        self.assertEqual(len(held['gtex|networks']), 38)
        self.assertEqual(len(held['tcga_2021|networks']), 26)
        self.assertEqual(len(held['tcga_2024|networks']), 10)

    def test_a_network_is_placed_by_the_file_it_was_read_from(self):
        self.assertEqual(targeting.familyOf('tissues/networks/Lung.csv'), 'gtex')
        self.assertEqual(targeting.familyOf('cancer/aggnets/networks/panda_LUAD.csv'), 'tcga_2021')
        self.assertEqual(targeting.familyOf('tissues/networks/puma/Lung_miRanda_PUMA.csv'), 'puma_miranda')
        self.assertIsNone(targeting.familyOf('cells/networks/ccle/ACH-000001.csv'))   # nothing like it
        self.assertIsNone(targeting.familyOf('tissues/networks/lioness/GTEX-1117F.csv'))

    def test_a_network_is_left_out_of_the_family_it_is_compared_with(self):
        names, total, squares, count = targeting.named('gtex', 'gene')
        held = names[:4]
        mine = np.array([2.0, 0.0, -1.0, 0.5])
        kept, difference, spread, freedom = targeting.deviations(held, mine, 'gtex', leaveOut=True)
        self.assertEqual(freedom, count - 2)
        others = (total[:4] - mine) / (count - 1)
        self.assertTrue(np.allclose(difference, mine - others))
        # and with the network counted in, the mean moves and the degrees of freedom with it
        kept, inside, spread, freedom = targeting.deviations(held, mine, 'gtex', leaveOut=False)
        self.assertEqual(freedom, count - 1)
        self.assertFalse(np.allclose(difference, inside))

    def test_names_the_family_does_not_hold_are_dropped(self):
        names, total, squares, count = targeting.named('gtex', 'gene')
        asked = np.array([names[0], 'NOTAGENE', names[1]])
        kept, difference, spread, freedom = targeting.deviations(asked, np.array([1.0, 1.0, 1.0]), 'gtex')
        self.assertEqual(kept.tolist(), [names[0], names[1]])

    def test_the_correction_is_that_of_benjamini_and_hochberg(self):
        pvalues = np.array([0.001, 0.008, 0.039, 0.041, 0.042, 0.06, 0.074, 0.205])
        corrected = targeting.corrected(pvalues)
        self.assertTrue(np.all(np.diff(corrected) >= 0))            # it keeps the order of the P-values
        self.assertTrue(np.all(corrected >= pvalues))
        self.assertAlmostEqual(corrected[0], 0.008)
        self.assertAlmostEqual(corrected[-1], 0.205)

    def test_the_plot_draws_at_most_six_thousand_points_and_counts_the_rest(self):
        deviation = np.concatenate([np.linspace(-6, 6, 25000), np.array([40.0])])
        drawn = targeting.thinned(deviation, 6000)
        self.assertLessEqual(len(drawn), 6000)
        self.assertEqual(drawn[0], len(deviation) - 1)              # the one that deviates most is drawn
        self.assertGreater(len(drawn), 3000)                        # with a sample of the others
        self.assertEqual(len(set(drawn.tolist())), len(drawn))
        few = targeting.thinned(np.array([1.0, -2.0]), 6000)
        self.assertEqual(sorted(few.tolist()), [0, 1])

    def test_a_network_of_no_family_gets_no_plot(self):
        names = np.array(['A', 'B', 'C'])
        self.assertIsNone(targeting.plot(names, np.array([1.0, 2.0, 3.0]), 'cells/networks/ccle/ACH-000001.csv'))
        self.assertIsNone(targeting.plot(np.array([]), np.array([]), 'tissues/networks/Lung.csv'))

    def test_the_page_of_such_a_network_says_so_instead(self):
        page = views.volcanoes(_frame(), 'cells/networks/ccle/ACH-000001.csv')
        self.assertTrue(page['novolcano'])
        said = loader.render_to_string('partials/volcano.html', {'found': page['genevolcano'], 'nofamily': page['novolcano']})
        self.assertIn('not available for this network', said)
        self.assertNotIn('&lt;', said)
        self.assertEqual(re.findall('href="([^"]+)"', said), ['/help/#targeting'])

    def test_what_the_canvas_is_given(self):
        found = views.volcanoes(_frame(), 'tissues/networks/Lung.csv')
        for side in ('gene', 'tf'):
            plot = found['%svolcano' % side]
            self.assertEqual(len(plot['x']), len(plot['y']))
            self.assertEqual(len(plot['x']), len(plot['name']))
            self.assertEqual(plot['family'], 'the 38 aggregate GTEx tissue networks')
            self.assertEqual(plot['about'], 'than in the 38 aggregate GTEx tissue networks')
            self.assertTrue(all(value >= 0 for value in plot['y']))
            self.assertEqual(json.loads(found['%svolcanojson' % side])['tested'], plot['tested'])

    def test_the_comparison_tab_subtracts_two_networks(self):
        found = views.volcanoes(_frame(), 'tissues/networks/Lung.csv',
                                other=(_frame(shift=0.5), 'cancer/aggnets/networks/panda_LUAD.csv'))
        self.assertEqual(found['genevolcano']['about'], 'between the two networks')
        self.assertEqual(found['tfvolcano']['family'], 'the 26 aggregate TCGA cancer networks of 2021')

    def test_the_line_under_a_plot(self):
        line = lambda passing, tested, about, what: ' '.join(re.sub(r'<[^>]+>', '', loader.render_to_string('partials/volcano.html', {
            'found': {'passing': passing, 'tested': tested, 'about': about}, 'which': 'genevolcano', 'what': what})).split())
        self.assertEqual(line(78, 29375, 'between the two networks', 'genes'),
                         '78 of the 29,375 genes are targeted differently between the two networks, with a corrected '
                         'p-value (FDR) below 0.05. How it is computed.')
        self.assertEqual(line(1, 644, 'than in the 38 aggregate GTEx tissue networks', 'TFs'),
                         '1 of the 644 TFs is targeted differently than in the 38 aggregate GTEx tissue networks, with a '
                         'corrected p-value (FDR) below 0.05. How it is computed.')

    def test_the_title_and_the_legend(self):
        with open(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'js', 'volcano.js')) as handle:
            shown = handle.read()
        self.assertIn("text: 'Differentially targeted ' + what}", shown)
        self.assertIn('return item.text !== EDGE;', shown)          # the legend names the two groups of points only
        for gone in ('the rest', 'own kind', 'data.about'):
            self.assertNotIn(gone, shown)

    def test_both_pages_draw_it(self):
        for page in ('networksagg.html', 'netcomp.html'):
            with open(os.path.join(os.path.dirname(__file__), 'templates', page)) as handle:
                shown = handle.read()
            self.assertIn("js/volcano.js", shown, page)
            self.assertIn('which=\'genevolcano\'', shown, page)
            self.assertIn('which=\'tfvolcano\'', shown, page)


def _frame(shift=0.0):
    """A small network of real names, for the tests above: the first genes and TFs of the GTEx family."""
    genes = targeting.named('gtex', 'gene')[0][:300]
    tfs = targeting.named('gtex', 'tf')[0][:40]
    values = np.linspace(0.1, 1.0, len(tfs) * len(genes)).reshape(len(tfs), len(genes)) + shift
    return pd.DataFrame(values, index=tfs, columns=genes)


class GeneAndTfPages(SimpleTestCase):
    """The page of one gene and the page of one regulator: what they read and what they show."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.tables = os.path.join(self.folder, 'gene_profiles.npz')
        np.savez(self.tables, **_profileTables())
        self.patches = [mock.patch.object(profiles, 'PROFILES', self.tables),
                        mock.patch.object(profiles.networks, 'aggregates', return_value=[]),
                        mock.patch.object(views, 'pageCompounds', return_value={'sirolimus': 2}),
                        mock.patch.object(views, 'drugDatabase', side_effect=_drugTables)]
        for patch in self.patches:
            patch.start()
        profiles.tables.cache_clear()
        profiles.places.cache_clear()
        profiles.shown.cache_clear()
        profiles.everyName.cache_clear()
        profiles.shown.cache_clear()
        views.askedName.cache_clear()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()
        profiles.tables.cache_clear()
        profiles.places.cache_clear()
        profiles.shown.cache_clear()
        profiles.everyName.cache_clear()
        profiles.shown.cache_clear()

    def test_the_networks_of_a_set_are_ranked_and_the_missing_ones_left_out(self):
        found = profiles.ranked('gtex', 'gene', 0, 'z')
        self.assertEqual([network['name'] for network in found], ['Lung', 'Whole Blood'])
        self.assertEqual([network['value'] for network in found], [1.0, -1.0])
        self.assertEqual(profiles.ranked('gtex', 'gene', 2, 'z'),           # one of its two is missing
                         [{'name': 'Whole Blood', 'page': None, 'value': 0.25}])

    def test_a_network_carries_the_name_and_the_page_of_its_entry(self):
        entry = mock.Mock(network='https://granddb.s3.amazonaws.com/tissues/networks/Lung.csv',
                          type='Lung', page='/networks/aggregate/Lung/')
        with mock.patch.object(profiles.networks, 'aggregates', return_value=[entry]):
            profiles.places.cache_clear()
            profiles.shown.cache_clear()
            self.assertEqual(profiles.label('tissues/networks/Lung'), ('Lung', '/networks/aggregate/Lung/'))
            self.assertEqual(profiles.label('tissues/networks/Whole_Blood'), ('Whole Blood', None))
        profiles.places.cache_clear()
        profiles.shown.cache_clear()

    def test_a_gene_is_given_its_regulators_and_a_regulator_its_targets(self):
        self.assertEqual(profiles.partners('gtex', 'gene', 0),
                         [{'name': 'GATA1', 'weight': 3.0}, {'name': 'STAT1', 'weight': 2.0}])
        self.assertEqual(profiles.partners('gtex', 'tf', 0),
                         [{'name': 'ENSG3', 'weight': 4.0}, {'name': 'ENSG1', 'weight': 1.0}])

    def test_the_compounds_are_read_from_the_two_halves_of_the_matrix(self):
        matrix, _, names, drugs = _drugTables(1)
        found = profiles.compounds(matrix, list(names[0]), list(drugs['pert_iname']), 'ENSG1')
        self.assertEqual(found['up']['count'], 2)           # a name is kept once and read by itself
        self.assertEqual(found['up']['compounds'], ['BRD-K12345', 'sirolimus'])
        self.assertEqual(found['down'], {'count': 1, 'compounds': ['vorinostat']})
        self.assertIsNone(profiles.compounds(matrix, list(names[0]), list(drugs['pert_iname']), 'NOTAGENE'))

    def test_the_page_of_a_gene_shows_its_targeting_its_expression_and_its_regulators(self):
        with mock.patch.object(views, 'geneSymbols', return_value=['TP53']):
            page = self.client.get('/gene/ENSG1/')
        self.assertEqual(page.status_code, 200)
        shown = page.content.decode()
        self.assertIn('TP53', shown)
        self.assertIn('Highest in Lung, lowest in Whole Blood, over 2 networks.', shown)
        self.assertIn('GATA1', shown)                       # its heaviest regulator
        self.assertIn('sirolimus', shown)                   # a compound that targets it more
        self.assertIn('/cluereg/compound/sirolimus/', shown)  # leading to its targeting profile
        self.assertIn('js/profile.js', shown)
        drawn = json.loads(re.search(r'id="profilecharts"[^>]*>(.*?)</script>', shown, re.S).group(1))
        self.assertEqual([chart['canvas'] for chart in drawn], ['targeting-gtex', 'expression-gtex'])
        self.assertEqual(drawn[0]['labels'], ['Lung', 'Whole Blood'])
        self.assertEqual(drawn[1]['values'], [10.0, 3.0])

    def test_the_page_of_a_regulator_takes_its_expression_from_the_gene_it_is(self):
        with mock.patch.object(views.mg, 'querymany', return_value=[{'query': 'STAT1', 'ensembl': {'gene': 'ENSG2'}}]), \
                mock.patch.object(views, 'geneSymbols', side_effect=lambda names: ['TP53', 'MYC'][:len(names)]):
            page = self.client.get('/tf/STAT1/')
        self.assertEqual(page.status_code, 200)
        shown = page.content.decode()
        self.assertIn('/gene/ENSG3/', shown)                # the gene it targets most, linked by its id
        self.assertIn('>TP53</a>', shown)                   # and named by its symbol
        self.assertIn('Its page as a gene', shown)
        drawn = json.loads(re.search(r'id="profilecharts"[^>]*>(.*?)</script>', shown, re.S).group(1))
        self.assertEqual(drawn[1]['values'], [2.0, 1.0])     # the expression of ENSG2, largest first

    def test_a_name_that_is_in_no_network_gets_a_page_that_says_so(self):
        with mock.patch.object(views.mg, 'querymany', return_value=[{'query': 'NOTAGENE', 'notfound': True}]):
            page = self.client.get('/gene/NOTAGENE/')
        self.assertEqual(page.status_code, 200)
        self.assertIn('Nothing of this name is in the networks.', page.content.decode())
        self.assertNotIn('js/profile.js', page.content.decode())

    def test_mygene_being_down_does_not_break_the_page(self):
        with mock.patch.object(views.mg, 'querymany', side_effect=OSError('no route')), mock.patch('sys.stderr'):
            page = self.client.get('/gene/TP53/')
        self.assertEqual(page.status_code, 200)
        self.assertIn('Nothing of this name is in the networks.', page.content.decode())

    def test_the_look_up_page_lists_the_regulators_and_sends_a_name_to_its_page(self):
        page = self.client.get('/gene/')
        self.assertEqual(page.status_code, 200)
        self.assertIn('/tf/STAT1/', page.content.decode())
        self.assertIn('The 2 regulators', page.content.decode())
        self.assertEqual(self.client.get('/gene/', {'name': 'TP53'}).url, '/gene/TP53/')
        self.assertEqual(self.client.get('/gene/', {'name': 'STAT1', 'which': 'tf'}).url, '/tf/STAT1/')
        # a name with slashes in it cannot send a visitor somewhere else
        self.assertEqual(self.client.get('/gene/', {'name': '..//example.com'}).url, '/gene/..%2F%2Fexample.com/')

    def test_without_the_tables_the_pages_say_so_instead_of_failing(self):
        with mock.patch.object(profiles, 'PROFILES', os.path.join(self.folder, 'nothing.npz')):
            profiles.tables.cache_clear()
            profiles.everyName.cache_clear()
            profiles.shown.cache_clear()
            self.assertFalse(profiles.built())
            page = self.client.get('/gene/')
            self.assertEqual(page.status_code, 200)
            self.assertIn('are not on this server yet', page.content.decode())
            with mock.patch.object(views.mg, 'querymany', return_value=[]):
                self.assertEqual(self.client.get('/gene/TP53/').status_code, 200)
        profiles.tables.cache_clear()
        profiles.everyName.cache_clear()
        profiles.shown.cache_clear()


def _profileTables():
    """A small gene_profiles.npz for the tests above: two tissues, three genes, two regulators."""
    return {
        'gtex|networks': np.array(['tissues/networks/Lung', 'tissues/networks/Whole_Blood']),
        'gtex|gene|names': np.array(['ENSG1', 'ENSG2', 'ENSG3']),
        'gtex|tf|names': np.array(['STAT1', 'GATA1']),
        'gtex|gene|z': np.array([[1.0, -1.0], [0.5, 2.0], [np.nan, 0.25]], dtype='float32'),
        'gtex|tf|z': np.array([[2.0, 0.5], [0.1, 0.2]], dtype='float32'),
        'gtex|gene|expression': np.array([[10.0, 3.0], [1.0, 2.0], [0.0, 0.0]], dtype='float32'),
        'gtex|gene|regulators': np.array([[1, 0], [0, 1], [0, 1]], dtype='int32'),
        'gtex|gene|weights': np.array([[3.0, 2.0], [1.0, 0.5], [0.2, 0.1]], dtype='float32'),
        'gtex|tf|targets': np.array([[2, 0], [1, 2]], dtype='int32'),
        'gtex|tf|weights': np.array([[4.0, 1.0], [2.0, 1.5]], dtype='float32'),
    }


def _drugTables(gene):
    """What views.drugDatabase gives, in small: three compounds, and the genes each targets more
    (the top half of the matrix) and less (the bottom half)."""
    names = pd.DataFrame(['ENSG1', 'ENSG2', 'ENSG3'] if gene else ['STAT1', 'GATA1'])
    half = len(names)
    rows = np.zeros((half * 2, 3))
    rows[0, 0] = rows[0, 1] = 1.0                      # the first name: two compounds target it more
    rows[half, 2] = 1.0                                # and one targets it less
    matrix = scipy.sparse.csc_matrix(rows)
    drugs = pd.DataFrame({'pert_iname': ['sirolimus', 'BRD-K12345', 'vorinostat']})
    return matrix, matrix[:half, :] + matrix[half:, :], names, drugs


class FakeCompounds:
    """Two compounds of CLUEreg, as views.drugDatabase hands them over."""

    GENES = ['ENSG1', 'ENSG2', 'ENSG3']
    TFS = ['GATA1', 'STAT1']

    def _database(self, gene):
        """The names twice, targeted more above and targeted less below, +1 and -1 as the real database
        writes them."""
        names = self.GENES if gene == 1 else self.TFS
        half = len(names)
        values = np.zeros((2 * half, 2), dtype='float64')
        if gene == 1:
            values[0, 0] = values[2, 0] = 1.0        # caffeine targets ENSG1 and ENSG3 more
            values[half + 1, 0] = -1.0               # and ENSG2 less
            values[1, 1] = 1.0
        else:
            values[0, 0] = 1.0                       # and GATA1 more
            values[half + 1, 1] = -1.0
        matrix = scipy.sparse.csc_matrix(values)
        drugs = pd.DataFrame([['caffeine', 'BRD-K02404261', 'trt_cp', 1.0, 'x', 'RYYVLZVUVIJVGH',
                               'RYYVLZVUVIJVGH-UHFFFAOYSA-N', 'Cn1cnc2n(C)c(=O)n(C)c(=O)c12', '-666', 111, 15],
                              ['other-one', 'BRD-K99999999', 'trt_cp', 0.0, 'x', '-666', '-666', '-666', '2244', 4, 1]],
                             columns=['pert_iname', 'pert_id', 'pert_type', 'is_touchstone', 'inchi_key_prefix0',
                                      'inchi_key_prefix', 'inchi_key', 'canonical_smiles', 'pubchem_cid',
                                      'n_profiles', 'n_cell_lines'])
        return matrix, matrix[:half] + matrix[half:], pd.DataFrame(names), drugs

    def useFakeDatabase(self):
        """Patches, until tearDown, what the pages read."""
        self.patches = [mock.patch.object(views, 'drugDatabase', side_effect=self._database),
                        mock.patch.object(views, 'geneSymbols',
                                          side_effect=lambda listed: [{'ENSG1': 'TP53', 'ENSG2': 'MYC',
                                                                       'ENSG3': 'EGFR'}.get(name, name)
                                                                      for name in listed]),
                        mock.patch.object(views, 'GENE_NAMES', len(self.GENES)),
                        mock.patch.object(views, 'TF_NAMES', len(self.TFS)),
                        mock.patch.object(views, 'pageCompounds', return_value={})]
        for patch in self.patches:
            patch.start()
        views.compoundPlaces.cache_clear()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()
        views.compoundPlaces.cache_clear()


class CompoundProfile(FakeCompounds, SimpleTestCase):
    """The page of one compound of CLUEreg: what a query is compared with."""

    def setUp(self):
        self.useFakeDatabase()

    def test_a_compound_is_found_by_its_name_or_by_its_broad_identifier(self):
        places = signatures.lookup(self._database(1)[3])
        self.assertEqual(signatures.place(places, 'caffeine'), 0)
        self.assertEqual(signatures.place(places, ' CAFFEINE '), 0)
        self.assertEqual(signatures.place(places, 'brd-k02404261'), 0)
        self.assertEqual(signatures.place(places, 'other-one'), 1)
        self.assertIsNone(signatures.place(places, 'nothing of this name'))
        self.assertIsNone(signatures.place(places, ''))

    def test_the_two_halves_of_a_column_are_read_as_the_two_lists(self):
        matrix, _, names, _ = self._database(1)
        high, low = signatures.profile(matrix, names.iloc[:, 0], 0, half=3)
        self.assertEqual((high, low), (['ENSG1', 'ENSG3'], ['ENSG2']))
        high, low = signatures.profile(matrix, names.iloc[:, 0], 1, half=3)
        self.assertEqual((high, low), (['ENSG2'], []))

    def test_the_page_lists_what_a_query_is_compared_with(self):
        with mock.patch.object(views, 'pageCompounds', return_value={'caffeine': '2519'}):
            page = self.client.get('/cluereg/compound/caffeine/')
        self.assertEqual(page.status_code, 200)
        shown = page.content.decode()
        self.assertIn('High-targeted &middot; 2', shown)                 # its two genes
        self.assertIn('Low-targeted &middot; 1', shown)
        self.assertIn('/gene/ENSG1/', shown)                             # linked by id
        self.assertIn('>TP53</a>', shown)                                # named by symbol
        self.assertIn('/tf/GATA1/', shown)
        self.assertIn('/drugs/caffeine_drug/', shown)                    # its page in GRAND
        self.assertIn('2519', shown)                                     # the identifier of that page
        self.assertNotIn('-666', shown)                                  # not what CLUE writes for none
        self.assertIn('111', shown)                                      # the profiles LINCS measured

    def test_the_broad_identifier_leads_to_the_same_page(self):
        page = self.client.get('/cluereg/compound/BRD-K02404261/')
        self.assertEqual(page.status_code, 200)
        self.assertIn('Caffeine', page.content.decode())

    def test_a_compound_the_database_does_not_have_says_so(self):
        page = self.client.get('/cluereg/compound/nothing-of-this-name/')
        self.assertEqual(page.status_code, 404)
        self.assertIn('is in CLUEreg', page.content.decode())
        self.assertIn('noindex', page.content.decode())

    def test_the_profile_can_be_downloaded(self):
        page = self.client.get('/cluereg/compound/caffeine/profile.csv')
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page['Content-Type'], 'text/csv')
        self.assertIn('caffeine_cluereg_profile.csv', page['Content-Disposition'])
        rows = list(csv.reader(io.StringIO(page.content.decode())))
        self.assertEqual(rows[0], ['compound', 'kind', 'name', 'symbol', 'targeting'])
        self.assertIn(['caffeine', 'gene', 'ENSG1', 'TP53', 'high'], rows)
        self.assertIn(['caffeine', 'gene', 'ENSG2', 'MYC', 'low'], rows)
        self.assertIn(['caffeine', 'tf', 'GATA1', 'GATA1', 'high'], rows)
        self.assertEqual(len(rows), 5)                                   # the header and four names

    def test_a_name_with_a_slash_in_it_cannot_send_a_visitor_elsewhere(self):
        self.assertEqual(self.client.get('/cluereg/compound/', {'name': '..//example.com'}).url,
                         '/cluereg/compound/..%2F%2Fexample.com/')
        self.assertEqual(self.client.get('/cluereg/compound/').url, '/cluereg/')

    def test_the_result_tables_lead_to_the_profile_of_each_compound(self):
        for page in ('drugresult.html', 'drugresultsimilar.html'):
            with open(os.path.join(os.path.dirname(__file__), 'templates', page)) as handle:
                self.assertIn('/cluereg/compound/{{ dd.orig|urlencode', handle.read(), page)


class CompoundProfileOfAQuery(FakeCompounds, TestCase):
    """The names of a visitor's own query, marked in the profile of a compound they came from."""

    def setUp(self):
        self.useFakeDatabase()

    def kept(self, kind, up, down, query=4242):
        """A result of CLUEreg as results.keep leaves it, with the names its query was made with."""
        models.Params.objects.update_or_create(
            id=7, defaults={'query': query, 'asked': json.dumps({'kind': kind, 'up': up, 'down': down})})
        return query

    def test_a_query_is_kept_with_its_result(self):
        self.assertEqual(json.loads(signatures.asked(1, ['ENSG1'], ['ENSG2'])),
                         {'kind': 'gene', 'up': ['ENSG1'], 'down': ['ENSG2']})
        self.assertEqual(json.loads(signatures.asked(0, ['GATA1'], []))['kind'], 'tf')
        many = signatures.asked(1, ['ENSG%d' % i for i in range(signatures.MOST_ASKED + 500)], [])
        self.assertEqual(len(json.loads(many)['up']), signatures.MOST_ASKED)
        self.assertIn('asked', results.EMPTY)                      # and a result that names none keeps none

    def test_only_the_names_of_the_query_are_marked(self):
        query = self.kept('gene', ['ENSG1'], ['ENSG2'])
        page = self.client.get('/cluereg/compound/caffeine/', {'from': query, 'sense': 'reverse'})
        shown = page.content.decode()
        self.assertIn('Your query is marked here', shown)
        self.assertIn('/drugresult/%d/reverse/' % query, shown)     # and the way back to the results
        # ENSG1 was sent up and is high-targeted (the same way); ENSG2 was sent down and is low-targeted
        self.assertInHTML('<a href="/gene/ENSG1/" class="text-decoration-none fw-bold">TP53</a>', shown)
        self.assertInHTML('<a href="/gene/ENSG3/" class="text-decoration-none">EGFR</a>', shown)
        self.assertEqual(shown.count('asked-up">&uarr;</span>'), 1 + 1)   # the legend and ENSG1
        self.assertEqual(shown.count('asked-down">&darr;</span>'), 1 + 1)
        self.assertIn('This profile holds 2 of its', shown)

    def test_the_sentence_counts_each_way_and_gives_the_overlap_of_the_result(self):
        # ENSG1 up and high-targeted goes the same way; ENSG2 down and low-targeted goes the same way too
        query = self.kept('gene', ['ENSG1'], ['ENSG2'])
        shown = self.client.get('/cluereg/compound/caffeine/', {'from': query}).content.decode()
        self.assertIn('0 of them the other way round and 2 the same way', shown)
        self.assertIn('the first less the second, -2', shown)
        # the other way round: both names go against the compound
        query = self.kept('gene', ['ENSG2'], ['ENSG1'], query=4243)
        shown = self.client.get('/cluereg/compound/caffeine/', {'from': query}).content.decode()
        self.assertIn('2 of them the other way round and 0 the same way', shown)
        self.assertIn('the first less the second, 2', shown)

    def test_a_query_of_tfs_marks_tfs_and_leaves_the_genes_alone(self):
        query = self.kept('tf', ['GATA1'], [])
        shown = self.client.get('/cluereg/compound/caffeine/', {'from': query}).content.decode()
        self.assertInHTML('<a href="/tf/GATA1/" class="text-decoration-none fw-bold">GATA1</a>', shown)
        self.assertInHTML('<a href="/gene/ENSG1/" class="text-decoration-none">TP53</a>', shown)
        self.assertIn('This profile holds 1 of its', shown)

    def test_a_query_whose_names_are_not_in_the_profile_says_so(self):
        query = self.kept('tf', ['STAT1'], [])      # caffeine's profile holds GATA1 only
        shown = self.client.get('/cluereg/compound/caffeine/', {'from': query}).content.decode()
        self.assertIn('No name of your query is in this profile', shown)
        self.assertNotIn('fw-bold', shown)

    def test_a_result_that_kept_no_query_leaves_the_page_as_it_is(self):
        models.Params.objects.create(id=8, query=99, asked='')
        for address in ('/cluereg/compound/caffeine/?from=99', '/cluereg/compound/caffeine/?from=nothing',
                        '/cluereg/compound/caffeine/?from=123456', '/cluereg/compound/caffeine/'):
            shown = self.client.get(address).content.decode()
            self.assertNotIn('Your query is marked here', shown)
            self.assertNotIn('fw-bold', shown)
            self.assertIn('High-targeted', shown)

    def test_the_chart_of_the_page_counts_the_four_lists(self):
        query = self.kept('gene', ['ENSG1'], ['ENSG2'])
        chart = self.client.get('/cluereg/compound/caffeine/', {'from': query}).context['chart']
        self.assertEqual(chart['labels'], ['Genes, high-targeted', 'Genes, low-targeted',
                                           'TFs, high-targeted', 'TFs, low-targeted'])
        self.assertEqual(chart['mine'], [1, 1, 0, 0])          # one of each list came from the query
        self.assertEqual(chart['rest'], [1, 0, 1, 0])          # and what is left of each
        plain = self.client.get('/cluereg/compound/caffeine/').context['chart']
        self.assertIsNone(plain['mine'])                       # with no query, one bar a list
        self.assertEqual(plain['rest'], [2, 1, 1, 0])

    def test_the_result_tables_carry_the_query_to_the_profile(self):
        for page, sense in (('drugresult.html', 'reverse'), ('drugresultsimilar.html', 'similar')):
            with open(os.path.join(os.path.dirname(__file__), 'templates', page)) as handle:
                self.assertIn('?from={{ id }}&amp;sense=%s' % sense, handle.read(), page)


class GeneProfilesScript(SimpleTestCase):
    """src/builddbDf/geneProfiles.py: what it makes of the networks it reads."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        path = os.path.join(settings.BASE_DIR, 'src', 'builddbDf', 'geneProfiles.py')
        spec = importlib.util.spec_from_file_location('geneProfiles', path)
        cls.script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.script)

    def _family(self):
        """Two networks of the same four genes and three regulators."""
        held = self.script.Family('gtex')
        first = pd.DataFrame([[1.0, 2.0, 3.0, 4.0], [0.0, 1.0, 0.0, 1.0], [5.0, 0.0, 0.0, 0.0]],
                             index=['TF1', 'TF2', 'TF3'], columns=['G1', 'G2', 'G3', 'G4'])
        held.add('tissues/networks/A.csv', first)
        held.add('tissues/networks/B.csv', first * 3)
        return held, first

    def test_targeting_is_standardised_within_each_network(self):
        held, first = self._family()
        table = held.table('gene', ['tissues/networks/A.csv', 'tissues/networks/B.csv'], held.names('gene'))
        sums = first.to_numpy().sum(axis=0)
        self.assertTrue(np.allclose(table[:, 0], (sums - sums.mean()) / sums.std()))
        # three times the weights give the same standardised targeting
        self.assertTrue(np.allclose(table[:, 0], table[:, 1]))

    def test_the_heaviest_edges_are_found_over_the_networks_of_the_set(self):
        held, first = self._family()
        genes, tfs = held.names('gene'), held.names('tf')
        places, weights = held.strongest(2, axis=0, mineNames=genes, theirNames=tfs)
        self.assertEqual(places.shape, (4, 2))
        self.assertEqual(list(places[:, 0]), [2, 0, 0, 0])   # TF3 is heaviest on G1, TF1 on the rest
        self.assertTrue(np.allclose(weights[:, 0], [10.0, 4.0, 6.0, 8.0]))   # the mean of x and 3x
        places, weights = held.strongest(2, axis=1, mineNames=tfs, theirNames=genes)
        self.assertEqual(places.shape, (3, 2))
        self.assertEqual(list(places[0]), [3, 2])           # TF1 targets G4 most, then G3
        self.assertTrue(np.allclose(weights[0], [8.0, 6.0]))

    def test_a_network_of_its_own_genes_joins_the_mean_only_where_it_has_the_edge(self):
        held, first = self._family()
        held.add('tissues/networks/C.csv',
                 pd.DataFrame([[9.0, 9.0, 9.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]],
                              index=['TF1', 'TF2', 'TF3'], columns=['G1', 'G2', 'G5']))
        genes, tfs = held.names('gene'), held.names('tf')
        self.assertEqual(list(genes), ['G1', 'G2', 'G3', 'G4', 'G5'])   # the gene of its own is kept
        self.assertEqual(list(held.counted[0]), [3, 3, 2, 2])           # G3 and G4 are not in it
        places, weights = held.strongest(2, axis=0, mineNames=genes, theirNames=tfs)
        # TF3 reaches G1 in all three networks, 5, 15 and 0; TF1 reaches it with 1, 3 and 9
        self.assertEqual(list(places[0]), [2, 0])
        self.assertTrue(np.allclose(weights[0], [20.0 / 3, 13.0 / 3]))
        self.assertEqual(list(places[4]), [-1, -1])                     # G5 is in no list of its own
        self.assertTrue(np.isnan(weights[4]).all())
        table = held.table('gene', ['tissues/networks/C.csv'], genes)
        self.assertTrue(np.isnan(table[2, 0]) and np.isnan(table[3, 0]))
        self.assertFalse(np.isnan(table[4, 0]))

    def test_the_expression_of_a_set_is_the_file_the_networks_were_built_from(self):
        self.assertEqual(self.script.EXPRESSION['gtex']('tissues/networks/Lung.csv'),
                         'tissues/expression/Lung.csv')
        self.assertEqual(self.script.EXPRESSION['tcga_2021']('cancer/aggnets/networks/panda_LUAD.csv'),
                         'cancer/aggnets/expression/expression_tcga_LUAD.txt')
        self.assertEqual(self.script.EXPRESSION['tcga_2024']('cancer/aggnets/networks/panda_tcga_luad.csv'),
                         'cancer/aggnets/expression/recount3_tcga_luad_purity03_normlogcpm_'
                         'mintpm1_fracsamples01_tissueall_nodot.txt')

class Neighbourhood(SimpleTestCase):
    """The part of a network around the names a visitor entered (neighbourhood.py)."""

    def network(self):
        # four regulators over six genes; the weights make each regulator prefer a different pair
        weights = np.array([[9., 8., 1., 1., 1., 1.],
                            [1., 1., 9., 8., 1., 1.],
                            [1., 1., 1., 1., 9., 8.],
                            [7., 1., 1., 1., 1., 1.]])
        return pd.DataFrame(weights, index=['TF1', 'TF2', 'TF3', 'TF4'],
                            columns=['G1', 'G2', 'G3', 'G4', 'G5', 'G6'])

    def test_a_radius_of_one_keeps_the_gene_its_regulators_and_their_genes(self):
        small, genes, regulators = neighbourhood.around(self.network(), genes=['G1'], radius=1, edges=2)
        self.assertEqual(sorted(small.index), ['TF1', 'TF4'])       # the two that target G1 most
        self.assertEqual(sorted(small.columns), ['G1', 'G2'])       # and the genes those two prefer
        self.assertEqual((genes, regulators), (2, 2))

    def test_a_second_step_reaches_further(self):
        small, genes, _ = neighbourhood.around(self.network(), genes=['G1'], radius=2, edges=2)
        self.assertGreater(genes, 2)

    def test_a_regulator_is_a_starting_point_too(self):
        small, genes, regulators = neighbourhood.around(self.network(), regulators=['TF2'], radius=1, edges=2)
        self.assertEqual(list(small.index), ['TF2'])
        self.assertEqual(sorted(small.columns), ['G3', 'G4'])

    def test_a_name_the_network_does_not_have_is_left_out(self):
        small, genes, regulators = neighbourhood.around(self.network(), genes=['G1', 'NOTAGENE'], radius=1, edges=2)
        self.assertEqual(genes, 2)

    def test_with_no_name_in_the_network_it_is_returned_whole(self):
        network = self.network()
        small, genes, regulators = neighbourhood.around(network, genes=['NOTAGENE'], radius=1)
        self.assertIs(small, network)
        self.assertEqual((genes, regulators), (0, 0))

    def test_the_sets_stop_growing_at_the_caps(self):
        many = pd.DataFrame(np.random.rand(120, 500),
                            index=['TF%d' % i for i in range(120)],
                            columns=['G%d' % i for i in range(500)])
        small, genes, regulators = neighbourhood.around(many, genes=['G1'], radius=3, edges=20)
        self.assertLessEqual(genes, neighbourhood.MOST_GENES)
        self.assertLessEqual(regulators, neighbourhood.MOST_REGULATORS)

    def test_the_radius_entered_is_read_as_a_small_whole_number(self):
        self.assertEqual(neighbourhood.asked('2'), 2)
        self.assertEqual(neighbourhood.asked(''), 0)          # nothing typed
        self.assertEqual(neighbourhood.asked(None), 0)
        self.assertEqual(neighbourhood.asked('-4'), 0)        # never below zero
        self.assertEqual(neighbourhood.asked('9'), 3)         # nor above the most the form allows
        self.assertEqual(neighbourhood.asked('two'), 0)

    def test_the_network_view_keeps_a_radius_of_zero_as_it_was(self):
        network = self.network()
        small, found, nasked, nfound = views.selectgenes(network, 'by gene', 'G1', '', '', '', radius=0)
        self.assertEqual(list(small.columns), ['G1'])                  # the gene with every regulator
        self.assertEqual(list(small.index), list(network.index))
        self.assertEqual((found, nasked, nfound), ('found', 1, 1))

    def bigger(self):
        # ten regulators over twenty genes, where the first five regulators hold the first five genes
        weights = np.ones((10, 20))
        weights[:5, :5] = 9.0
        return pd.DataFrame(weights, index=['TF%d' % i for i in range(10)],
                            columns=['G%d' % i for i in range(20)])

    def test_the_network_view_grows_the_selection_with_a_radius(self):
        small, found, nasked, nfound = views.selectgenes(self.bigger(), 'by gene', 'G0', '', '', '', radius=1)
        self.assertEqual(sorted(small.index), ['TF0', 'TF1', 'TF2', 'TF3', 'TF4'])
        self.assertEqual(sorted(small.columns), ['G0', 'G1', 'G2', 'G3', 'G4'])
        self.assertEqual(nfound, 1)                                    # one name was entered and found

    def test_the_network_view_grows_around_a_regulator_too(self):
        small, found, nasked, nfound = views.selectgenes(self.bigger(), 'by tf', '', 'TF0', '', '', radius=1)
        self.assertEqual(list(small.index), ['TF0'])
        self.assertEqual(sorted(small.columns), ['G0', 'G1', 'G2', 'G3', 'G4'])


class RegulatorsOfATargetingTable(SimpleTestCase):
    """The targeting tab now selects regulators as well as genes."""

    def table(self):
        return pd.DataFrame({'TF': ['TF1', 'TF2', 'TF3'], 'tar': [3.0, 2.0, 1.0]})

    def test_nothing_selected_leaves_the_table_whole(self):
        table, found, nasked, nfound = views.selecttfstar(self.table(), 'nosel', 'TF1')
        self.assertEqual(len(table), 3)
        self.assertEqual((found, nasked, nfound), ('', 0, 0))

    def test_the_regulators_entered_are_kept(self):
        table, found, nasked, nfound = views.selecttfstar(self.table(), 'by tf', 'TF1\nTF3\n')
        self.assertEqual(list(table['TF']), ['TF1', 'TF3'])
        self.assertEqual((found, nasked, nfound), ('found', 2, 2))

    def test_a_name_the_network_does_not_have_is_counted_but_not_kept(self):
        table, found, nasked, nfound = views.selecttfstar(self.table(), 'by tf', 'TF1\nNOTATF')
        self.assertEqual(list(table['TF']), ['TF1'])
        self.assertEqual((found, nasked, nfound), ('found', 2, 1))

    def test_with_none_of_them_found_the_table_stays_whole(self):
        table, found, nasked, nfound = views.selecttfstar(self.table(), 'by tf', 'NOTATF')
        self.assertEqual(len(table), 3)
        self.assertEqual((found, nasked, nfound), ('not found', 1, 0))

    def test_the_targeting_view_passes_the_regulators_on(self):
        network = pd.DataFrame(np.array([[2., 1.], [4., 3.], [6., 5.]]),
                               index=['TF1', 'TF2', 'TF3'], columns=['G1', 'G2'])
        table, found, nasked, nfound = views.computetargeting(network, False, 'Largest', 10, 'tf', 'nosel',
                                                              '', '', '', tfsel='by tf', tfform='TF2')
        self.assertEqual(list(table.iloc[:, 0]), ['TF2'])
        self.assertEqual((found, nasked, nfound), ('found', 1, 1))
