"""Tests of the analysis endpoints of the API that need neither the databases nor the data files:
how a request is read, and what a request that cannot be answered gets back.

    python manage.py test grandapp
"""
import json

from django.core.cache import cache
from django.test import SimpleTestCase

from . import api_views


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
