"""Tests that need neither the databases nor the data files.

The analysis endpoints of the API: how a request is read, and what a request that cannot be answered
gets back.  "Upload your network" and "Network comparison": what is made of an uploaded file, how a
network is kept on disk, which edges are drawn and what the "send to" buttons carry.

    python manage.py test grandapp
"""
import io
import json
import os
import tempfile
import time

import numpy as np
import pandas as pd
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase

from . import api_views, netcache, tables, uploads, views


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

    def test_the_name_of_the_first_column_is_kept(self):
        read = pd.read_csv(io.StringIO('TF,G1\nA,1.5\n'), index_col=0, sep=',')
        with tempfile.TemporaryDirectory() as folder:
            tables.write(os.path.join(folder, 'table.npz'), read)
            self.assertEqual(tables.read(os.path.join(folder, 'table.npz')).index.name, 'TF')


class NetworkCopies(SimpleTestCase):
    table = pd.DataFrame([[0.5, -1.0], [2.0, 0.25]], index=['A', 'B'], columns=['G1', 'G2'])

    def test_which_networks_are_kept(self):
        with self.settings(GRAND_NETWORK_CACHE='/somewhere'):
            for key in ('tissues/networks/Liver.csv', 'cancer/aggnets/networks/panda_ACC.csv'):
                self.assertTrue(netcache.keeps(key))
            for key in ('tissues/networks/lioness/GTEX-1.csv', 'tissues/expression/Liver.csv', 'tissues/networks/Liver.h5',
                        'cells/networks/ccle/ACH-000001.csv', 'x/tissues/networks/Liver.csv'):
                self.assertFalse(netcache.keeps(key))
        with self.settings(GRAND_NETWORK_CACHE=None):
            self.assertFalse(netcache.keeps('tissues/networks/Liver.csv'))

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

    def test_edges(self):
        edges = pd.DataFrame({'source': ['A', 'B'], 'target': ['G1', 'G2'], 'value': [1.0, 0.5]})
        with tempfile.TemporaryDirectory() as folder, self.settings(GRAND_NETWORK_CACHE=folder, GRAND_NETWORK_CACHE_GB=25):
            netcache.writeEdges('tissues/motif/motif.txt', 'first', edges)
            pd.testing.assert_frame_equal(netcache.readEdges('tissues/motif/motif.txt', 'first'), edges, check_exact=True)
            self.assertIsNone(netcache.readEdges('tissues/motif/motif.txt', 'second'))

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
