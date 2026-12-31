"""A visitor's own compound in CLUEreg, on a database of five compounds over eight names.

The rule under test: a compound of the database, sent as a visitor's own, gets the numbers of its
row in the result table.  Its overlap and cosine are compared with what the table's formulas give,
and its two null distributions with what the script that writes the null tables computes
(src/builddbDf/drugs/lincs/nulls.py), value for value.  Needs neither the databases nor the data files.

    python manage.py test grandapp
"""
import importlib.util
import json
import os
import tempfile
from unittest import mock

import numpy as np
import pandas as pd
import scipy.sparse
from django.conf import settings
from django.core.cache import cache
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase
from django.urls import resolve
from statsmodels.stats import multitest

from . import api_views, owncompound, views
from .forms import GeneForm

NAMES = list('ABCDEFGH')
# (up, down) of each compound; the fourth has no name at all, as 7,865 compounds of the TF database.
COMPOUNDS = [('AB', 'C'), ('CD', 'AB'), ('E', 'FG'), ('', ''), ('ACE', 'BDF')]
# Random queries as the null tables draw them: some share no name with a compound, one is empty.
RANDOM = [('A', 'B'), ('CDE', 'F'), ('H', ''), ('', ''), ('BG', 'AC'), ('F', 'E'), ('ABCD', 'EFGH')]
QUERIES = [('AB', 'CD'), ('C', 'AB'), ('EFG', ''), ('', 'H'), ('ABE', 'ACF')]


def marks(names):
    return np.array([1 if name in names else 0 for name in NAMES])


def database():
    """The database as CLUEreg stores it, and with its two halves added."""
    stored = np.zeros((2 * len(NAMES), len(COMPOUNDS)))
    for j, (up, down) in enumerate(COMPOUNDS):
        stored[:len(NAMES), j] = marks(up)
        stored[len(NAMES):, j] = -marks(down)
    stored = scipy.sparse.csc_matrix(stored)
    return stored, stored[:len(NAMES), :] + stored[len(NAMES):, :]


def randoms():
    queries = scipy.sparse.csr_matrix(np.array([marks(up) - marks(down) for up, down in RANDOM], dtype=np.float64))
    return queries, owncompound.sizes(queries)


def buildScript():
    """nulls.py, the script that writes the null tables and the random queries."""
    path = os.path.join(settings.BASE_DIR, 'src', 'builddbDf', 'drugs', 'lincs', 'nulls.py')
    spec = importlib.util.spec_from_file_location('nulls', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def scored(up, down, query, pvalues=None, overlaps=None, withRandoms=True):
    stored, profiles = database()
    queryUp, queryDown = marks(query[0]), marks(query[1])
    if overlaps is None:
        overlaps = views.overlapAndCosine(queryUp, queryDown, stored, profiles)[0]
    return owncompound.score(marks(up), marks(down), queryUp, queryDown, profiles, randoms() if withRandoms else None,
                             overlaps, pvalues or {}, views.overlapAndCosine)


class TheNumbersOfARow(SimpleTestCase):
    def test_a_compound_is_stored_as_the_database_stores_one(self):
        stored = database()[0]
        for j, (up, down) in enumerate(COMPOUNDS):
            column = owncompound.column(marks(up), marks(down))
            self.assertEqual(column.shape, (16, 1))
            self.assertTrue(np.array_equal(column.toarray().ravel(), stored[:, [j]].toarray().ravel()), j)

    def test_overlap_and_cosine_of_a_compound_of_the_database(self):
        stored, profiles = database()
        for query in QUERIES:
            overlaps, cosines = views.overlapAndCosine(marks(query[0]), marks(query[1]), stored, profiles)
            for j, (up, down) in enumerate(COMPOUNDS):
                found = scored(up, down, query)
                self.assertEqual(found['overlap'], overlaps[j], (query, j))
                self.assertEqual(found['cosine'], round(cosines[j], 4), (query, j))

    def test_overlap_and_cosine_by_hand(self):
        # Query up A B, down C D; compound up C D E, down A.  Moved the other way: A, C and D (3);
        # the same way: none.  Cosine: -(1 + 1 + 1) / (2 * 2), the sizes being sqrt(4) and sqrt(4).
        found = scored('CDE', 'A', ('AB', 'CD'))
        self.assertEqual((found['overlap'], found['cosine']), (3.0, -0.75))
        self.assertEqual((found['up'], found['down'], found['names']), (3, 1, 4))
        # The same compound against the query turned round resembles it as much.
        found = scored('CDE', 'A', ('CD', 'AB'))
        self.assertEqual((found['overlap'], found['cosine']), (-3.0, 0.75))

    def test_the_null_values_are_those_of_the_null_tables(self):
        nulls = buildScript()
        stored, profiles = database()
        C = np.asarray(profiles.todense(), dtype=np.float32)                    # as nulls.load has it
        Q = np.array([marks(up) - marks(down) for up, down in RANDOM], dtype=np.int8)
        table, tauTable = nulls.cosine(Q, C), nulls.cosine(C.T, C)              # [query, compound]
        queries, size = randoms()
        for j in range(len(COMPOUNDS)):
            profile = C[:, j].astype(np.float64)
            self.assertTrue(np.array_equal(owncompound.cosines(queries, size, profile), table[:, j]), j)
            self.assertTrue(np.array_equal(owncompound.cosines(*owncompound.signatures(profiles), profile), tauTable[:, j]), j)
        # And the rows nulls.py writes are those columns, sorted.
        self.assertTrue(np.array_equal(nulls.random_table(C, Q), np.sort(table.T, axis=1)))
        self.assertTrue(np.array_equal(nulls.tau_table(C, NAMES), np.sort(tauTable.T, axis=1)))

    def test_p_value_and_tau_of_a_compound_of_the_database(self):
        nulls = buildScript()
        stored, profiles = database()
        C = np.asarray(profiles.todense(), dtype=np.float32)
        Q = np.array([marks(up) - marks(down) for up, down in RANDOM], dtype=np.int8)
        rows, tauRows = nulls.random_table(C, Q), nulls.tau_table(C, NAMES)     # what the two tables hold
        for query in QUERIES:
            cosines = views.overlapAndCosine(marks(query[0]), marks(query[1]), stored, profiles)[1]
            for j, (up, down) in enumerate(COMPOUNDS):
                found, cosine = scored(up, down, query), round(cosines[j], 4)
                # As views.clueregResults computes them for the rows of its two tables.
                self.assertEqual(found['similar']['pval'], np.sum(rows[j] >= cosine) / rows.shape[1])
                self.assertEqual(found['reverse']['pval'], np.sum(rows[j] <= cosine) / rows.shape[1])
                self.assertEqual(found['similar']['tval'], round(np.sum(tauRows[j] >= cosine) / tauRows.shape[1], 4))
                self.assertEqual(found['reverse']['tval'], round(np.sum(tauRows[j] <= cosine) / tauRows.shape[1], 4))

    def test_p_value_and_tau_by_hand(self):
        # Compound up C D E, down A against the seven random queries: A|B gives -1/(sqrt(2)*2),
        # CDE|F 3/(2*2), H 0, the empty one 0, BG|AC 0, F|E -1/(sqrt(2)*2), ABCD|EFGH 0.
        queries, size = randoms()
        null = owncompound.cosines(queries, size, marks('CDE') - marks('A'))
        self.assertTrue(np.allclose(null, [-0.35355339, 0.75, 0, 0, 0, -0.35355339, 0]))
        found = scored('CDE', 'A', ('AB', 'CD'))                                  # cosine -0.75
        self.assertEqual(found['reverse']['pval'], 0.0)                           # no random query reaches -0.75
        self.assertEqual(found['similar']['pval'], 1.0)
        found = scored('CDE', 'A', ('CD', 'AB'))                                  # cosine 0.75
        self.assertEqual(found['similar']['pval'], 1 / 7)                         # CDE|F ties it
        self.assertEqual(found['reverse']['pval'], 1.0)
        # Tau: the five compounds as queries score -2/(sqrt(3)*2), 3/(2*2), 1/(sqrt(3)*2), 0 and 0 against
        # it; the second, up C D and down A B, is this query, and ties it.
        null = owncompound.cosines(*owncompound.signatures(database()[1]), marks('CDE') - marks('A'))
        self.assertTrue(np.allclose(null, [-0.57735027, 0.75, 0.28867513, 0, 0]))
        self.assertEqual(found['similar']['tval'], 0.2)
        self.assertEqual(found['reverse']['tval'], 1.0)

    def test_a_name_in_both_lists_counts_for_neither(self):
        for query in QUERIES:
            plain, doubled = scored('CD', 'A', query), scored('CDG', 'AG', query)
            for key in ('overlap', 'cosine', 'reverse', 'similar', 'names'):
                self.assertEqual(plain[key], doubled[key], (query, key))
            self.assertEqual((doubled['up'], doubled['down']), (3, 2))

    def test_a_compound_without_a_name_of_the_database(self):
        found = scored('', '', ('AB', 'CD'))
        self.assertEqual((found['names'], found['overlap'], found['cosine']), (0, 0.0, 0.0))
        self.assertEqual((found['reverse']['pval'], found['similar']['pval']), (1.0, 1.0))


class AmongTheCompoundsSearched(SimpleTestCase):
    def test_rank(self):
        overlaps = [5, 3, 3, 0, -2, -2, -2, -7]
        for overlap, reverse, similar in ((6, (1, 0), (9, 0)), (5, (1, 1), (8, 1)), (4, (2, 0), (8, 0)), (3, (2, 2), (6, 2)),
                                          (-2, (5, 3), (2, 3)), (-7, (8, 1), (1, 1)), (-9, (9, 0), (1, 0))):
            self.assertEqual(owncompound.place(overlaps, overlap, 'reverse'), reverse, overlap)
            self.assertEqual(owncompound.place(overlaps, overlap, 'similar'), similar, overlap)

    def test_rank_in_the_answer(self):
        # Query up A B, down C D: the five compounds have overlaps -3, 4, 0, 0 and 0.
        found = scored('CDE', 'A', ('AB', 'CD'))                                  # overlap 3
        self.assertEqual(found['searched'], 5)
        self.assertEqual((found['reverse']['rank'], found['reverse']['tied']), (2, 0))
        self.assertEqual((found['similar']['rank'], found['similar']['tied']), (5, 0))
        found = scored('E', 'FG', ('AB', 'CD'))                                   # overlap 0, as three compounds
        self.assertEqual((found['reverse']['rank'], found['reverse']['tied']), (2, 3))
        self.assertEqual((found['similar']['rank'], found['similar']['tied']), (2, 3))

    def test_the_rank_is_among_the_compounds_searched(self):
        # As when the BRD- compounds are left out: fewer overlaps, the whole database for tau.
        every, fewer = scored('CDE', 'A', ('AB', 'CD')), scored('CDE', 'A', ('AB', 'CD'), overlaps=np.array([-3.0, 0.0]))
        self.assertEqual((fewer['searched'], fewer['reverse']['rank'], fewer['similar']['rank']), (2, 1, 3))
        self.assertEqual(fewer['reverse']['tval'], every['reverse']['tval'])
        self.assertEqual(fewer['reverse']['pval'], every['reverse']['pval'])

    def test_q_value(self):
        # Four tests: 0.01, 0.02, 0.03 and the compound's 0.04, each times 4 over its rank, is 0.04.
        self.assertAlmostEqual(owncompound.corrected([0.01, 0.02, 0.03], 0.04), 0.04)
        self.assertAlmostEqual(owncompound.corrected([0.5, 0.9, 1.0], 0.001), 0.004)
        pvalues = np.random.default_rng(3).random(500)
        for pvalue in (0.0, 0.0004, 0.2, 1.0):
            together = multitest.fdrcorrection(np.append(pvalues, pvalue))[1]
            self.assertEqual(owncompound.corrected(pvalues, pvalue), together[-1])

    def test_q_value_in_the_answer(self):
        found = scored('CDE', 'A', ('CD', 'AB'), pvalues={'similar': [0.5, 0.5, 1, 1, 1], 'reverse': None})
        self.assertEqual(found['similar']['qval'], round(6 * (1 / 7) / 1, 4))   # the smallest of six p-values
        self.assertIsNone(found['reverse']['qval'])

    def test_without_the_random_queries_there_is_no_p_value(self):
        found = scored('CDE', 'A', ('CD', 'AB'), pvalues={'similar': [0.5] * 5, 'reverse': [0.5] * 5}, withRandoms=False)
        for sense in owncompound.SENSES:
            self.assertIsNone(found[sense]['pval'])
            self.assertIsNone(found[sense]['qval'])
            self.assertIsNotNone(found[sense]['tval'])
        self.assertEqual(found['overlap'], -3.0)
        json.dumps(found)                                                      # it is stored and sent as JSON


class TheRandomQueries(SimpleTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        patch = mock.patch.object(owncompound, 'FOLDER', self.folder)
        patch.start()
        self.addCleanup(patch.stop)
        owncompound._randomQueries.clear()

    def write(self, gene, table):
        path = os.path.join(self.folder, owncompound.QUERIES[gene])
        buildScript().write_queries(np.array(table, dtype=np.int8), path)
        return path

    def test_as_the_build_script_writes_them(self):
        self.write(0, [[1, 0, -1, 0], [0, 0, 0, 0], [1, 1, -1, -1]])
        queries, size = owncompound.randomQueries(0, 4)
        self.assertTrue(np.array_equal(queries.toarray(), [[1, 0, -1, 0], [0, 0, 0, 0], [1, 1, -1, -1]]))
        self.assertTrue(np.array_equal(size, [np.sqrt(2), 1, 2]))                # an empty query has size 1
        self.assertEqual(queries.dtype, np.float64)

    def test_missing_or_over_other_names(self):
        self.assertIsNone(owncompound.randomQueries(1, 4))
        self.write(1, [[1, 0, -1, 0]])
        self.assertIsNone(owncompound.randomQueries(1, 5))
        self.assertIsNotNone(owncompound.randomQueries(1, 4))

    def test_a_new_file_is_read_again(self):
        path = self.write(0, [[1, 0, -1, 0]])
        self.assertEqual(owncompound.randomQueries(0, 4)[0].shape[0], 1)
        self.write(0, [[1, 0, -1, 0], [0, 1, 0, 0]])
        os.utime(path, ns=(1, 1))                                                # whatever the clock's step
        self.assertEqual(owncompound.randomQueries(0, 4)[0].shape[0], 2)


class ThePagesAndTheEndpoint(SimpleTestCase):
    def own(self, **more):
        found = scored('CDE', 'A', ('AB', 'CD'), pvalues={'similar': [0.5] * 5, 'reverse': [0.5] * 5})
        found.update(upin=4, downin=1, name='My compound')
        found.update(more)
        return found

    def params(self, own):
        row = mock.Mock(own=own)
        return mock.Mock(first=lambda: row)

    def test_the_form_takes_a_query_with_or_without_a_compound(self):
        query = {'contentup': 'MYC', 'tfgene': 'TF targeting', 'ngenes': '100'}
        form = GeneForm(query)
        self.assertTrue(form.is_valid())
        self.assertEqual((form.cleaned_data['ownup'], form.cleaned_data['owndown'], form.cleaned_data['ownname']), ('', '', ''))
        form = GeneForm(dict(query, ownup='MAX\r\nMYOD1', owndown='', ownname='x' * 100))
        self.assertTrue(form.is_valid())
        self.assertFalse(GeneForm(dict(query, ownname='x' * 101)).is_valid())

    def test_what_a_result_page_is_given(self):
        stored = json.dumps(self.own())
        reverse, similar = views._ownCompound(self.params(stored), 'reverse'), views._ownCompound(self.params(stored), 'similar')
        self.assertEqual(reverse['stats'], reverse['reverse'])
        self.assertEqual(similar['stats'], similar['similar'])
        self.assertEqual(reverse['name'], 'My compound')
        for nothing in ('', 'not json'):
            self.assertIsNone(views._ownCompound(self.params(nothing), 'reverse'))
        self.assertIsNone(views._ownCompound(mock.Mock(first=lambda: None), 'reverse'))    # no such result

    def test_the_card_of_a_result_page(self):
        own = views._ownCompound(self.params(json.dumps(self.own())), 'reverse')
        page = render_to_string('partials/own_compound.html', {'own': own, 'sense': 'reverse'})
        text = ' '.join(page.split())
        self.assertIn('<strong>My compound</strong>', text)
        self.assertIn('<td>3.0</td> <td>-0.75</td> <td>0.0</td>', text)
        self.assertIn('2 of 6', text)                                           # five compounds and itself
        self.assertIn('3/4 entries are valid gene IDs in its up set. 1/1 entries are valid gene IDs in its down set.', text)
        self.assertIn('test whether the compound reverses the query', text)
        own = views._ownCompound(self.params(json.dumps(self.own(name=''))), 'similar')
        text = ' '.join(render_to_string('partials/own_compound.html', {'own': own, 'sense': 'similar'}).split())
        self.assertIn('<strong>Your compound</strong>', text)
        self.assertIn('5 of 6', text)
        self.assertIn('test whether the compound resembles the query', text)

    def test_the_card_names_what_is_missing(self):
        found = scored('E', 'FG', ('AB', 'CD'), withRandoms=False)
        found.update(upin=1, downin=2, name='<b>x</b>', stats=found['reverse'])
        text = ' '.join(render_to_string('partials/own_compound.html', {'own': found, 'sense': 'reverse'}).split())
        self.assertIn('&lt;b&gt;x&lt;/b&gt;', text)                              # a name is shown as text
        self.assertEqual(text.count('not available'), 3)                        # p-value, q-value and z, all three from the random lists
        self.assertIn('(3 compounds with the same overlap)', text)
        found = scored('', '', ('AB', 'CD'))
        found.update(upin=2, downin=0, name='', stats=found['reverse'])
        text = ' '.join(render_to_string('partials/own_compound.html', {'own': found, 'sense': 'reverse'}).split())
        self.assertIn('None of the names of this compound is in the database', text)
        self.assertNotIn('<table', text)
        self.assertIn('0/2 entries are valid gene IDs in its up set.', text)

    def test_the_pages_point_to_a_help_section_that_exists(self):
        folder = os.path.join(settings.BASE_DIR, 'grandapp', 'templates')
        def page(name):
            with open(os.path.join(folder, name)) as template:
                return template.read()
        self.assertIn('id="owncompound"', page('help.html'))
        for name in ('analysis.html', os.path.join('partials', 'own_compound.html')):
            self.assertIn('/help/#owncompound', page(name), name)
        for name in ('drugresult.html', 'drugresultsimilar.html'):                # both tabs show the card
            self.assertIn("{% if own %}", page(name), name)
            self.assertIn("{% include 'partials/own_compound.html' %}", page(name), name)
        self.assertIn('href="/cluereg/signature.py"', page('help.html'))

    def test_the_script_of_the_help_page_can_be_downloaded(self):
        self.assertIs(resolve('/cluereg/signature.py').func, views.clueregSignature)
        response = views.clueregSignature(RequestFactory().get('/cluereg/signature.py'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Disposition'], 'attachment; filename="signature.py"')
        with open(os.path.join(settings.BASE_DIR, 'src', 'cluereg', 'lib', 'signature.py'), 'rb') as script:
            self.assertEqual(b''.join(response.streaming_content), script.read())

    def test_the_name_of_a_compound(self):
        self.assertEqual(api_views._name(' My compound ', 'own_name'), 'My compound')
        self.assertIsNone(api_views._name(None, 'own_name'))
        self.assertIsNone(api_views._name('  ', 'own_name'))
        for value in (5, ['a'], 'x' * (api_views.MAX_NAME + 1)):
            with self.assertRaises(api_views.BadRequest):
                api_views._name(value, 'own_name')

    def test_a_compound_the_endpoint_cannot_read_is_refused_before_any_data_is_read(self):
        cache.clear()
        view = api_views.ClueregAPI.as_view()
        for more in ({'own_name': 'x' * 101}, {'own_up': 5}, {'own_down': {'a': 'MYC'}}):
            body = dict({'targeting': 'tf', 'up': ['MYC']}, **more)
            with mock.patch.object(views, 'drugDatabase', side_effect=AssertionError('read the database')):
                response = view(RequestFactory().post('/api/v1/cluereg/', json.dumps(body), content_type='application/json'))
            self.assertEqual(response.status_code, 400, more)
            self.assertIn('own_', response.data['detail'])

    def test_the_endpoint_describes_the_compound(self):
        self.assertIn('own_up', api_views._CLUEREG_DESCRIPTION)
        self.assertIn('own_compound', api_views._CLUEREG_ANSWER.properties)
        for sense in owncompound.SENSES:
            self.assertEqual(sorted(api_views._CLUEREG_ANSWER.properties['own_compound'].properties[sense].properties),
                             ['p_value', 'q_value', 'rank', 'tau', 'tied'])


def signatureScript():
    """src/cluereg/lib/signature.py, which makes a profile from a visitor's networks."""
    path = os.path.join(settings.BASE_DIR, 'src', 'cluereg', 'lib', 'signature.py')
    spec = importlib.util.spec_from_file_location('signature', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AProfileFromNetworks(SimpleTestCase):
    """Twelve TFs and twelve genes.  In the control network every edge weighs 1; under the compound
    the edges of T1 weigh 0.5 more and those of T2 0.5 less, the edges that reach G3 1 more and those
    that reach G4 1 less.  So the targeting of T1 rises by 6 and that of T2 falls by 6, that of G3
    rises by 12 and that of G4 falls by 12, and nothing else moves: 2.3 standard deviations each."""
    TFS, GENES = ['T%d' % i for i in range(1, 13)], ['G%d' % i for i in range(1, 13)]

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.script = signatureScript()
        self.control = pd.DataFrame(1.0, index=self.TFS, columns=self.GENES)
        self.treated = self.control.copy()
        self.treated.loc['T1'] += 0.5
        self.treated.loc['T2'] -= 0.5
        self.treated['G3'] += 1
        self.treated['G4'] -= 1
        quiet = mock.patch('builtins.print')        # the script says what it read
        quiet.start()
        self.addCleanup(quiet.stop)

    def written(self, network, name, layout):
        path = os.path.join(self.folder, name)
        edges = network.stack().reset_index()
        edges.columns = ['tf', 'gene', 'force']
        if layout == 'matrix':                      # as GRAND's "Adj" files
            network.to_csv(path)
        elif layout == 'panda':                     # as netZooPy saves PANDA: TF, gene, motif, force; no header
            edges.insert(2, 'motif', 1.0)
            edges.to_csv(path, sep=' ', header=False, index=False)
        elif layout == 'tabs':                      # three columns under a header
            edges.to_csv(path, sep='\t', index=False)
        return path

    def test_the_three_layouts_give_the_same_targeting(self):
        for layout, name in (('matrix', 'net.csv'), ('panda', 'net.txt'), ('tabs', 'net.tsv')):
            tfs, genes = self.script.read_network(self.written(self.treated, name, layout))
            self.assertEqual(dict(tfs), dict(self.treated.sum(axis=1)), layout)
            self.assertEqual(dict(genes), dict(self.treated.sum(axis=0)), layout)
        self.assertEqual(tfs['T1'], 18.0)           # twelve edges of 1.5
        self.assertEqual(genes['G3'], 24.0)         # ten of 2, one of 2.5 (T1), one of 1.5 (T2)

    def test_files_as_r_writes_them(self):
        """Names in quotes, a gene named by a number on the first lines, and for a matrix a first
        line one cell shorter than the others."""
        renamed = self.treated.rename(columns={'G1': '41157'})
        path = os.path.join(self.folder, 'edges.txt')
        with open(path, 'w') as f:
            f.write(''.join('"%s" "%s" %s\n' % (tf, gene, float(weight)) for (tf, gene), weight in renamed.stack().items()))
        tfs, genes = self.script.read_network(path)
        self.assertEqual(dict(tfs), dict(self.treated.sum(axis=1)))
        self.assertEqual(genes['41157'], self.treated['G1'].sum())
        self.assertEqual(len(genes), 12)
        path = os.path.join(self.folder, 'matrix.txt')
        with open(path, 'w') as f:
            f.write(' '.join('"%s"' % gene for gene in self.GENES) + '\n')
            f.write(''.join('"%s" %s\n' % (tf, ' '.join(str(float(weight)) for weight in row)) for tf, row in self.treated.iterrows()))
        tfs, genes = self.script.read_network(path)
        self.assertEqual(dict(tfs), dict(self.treated.sum(axis=1)))
        self.assertEqual(dict(genes), dict(self.treated.sum(axis=0)))

    def test_a_long_list_of_edges_is_read_in_parts(self):
        path = self.written(self.treated, 'net.txt', 'panda')
        with mock.patch.object(self.script, 'LINES', 5):
            tfs, genes = self.script.read_network(path)
        self.assertEqual(dict(tfs), dict(self.treated.sum(axis=1)))
        self.assertEqual(dict(genes), dict(self.treated.sum(axis=0)))

    def test_a_name_listed_twice_counts_once_with_all_its_edges(self):
        twice = pd.concat([self.treated, self.treated.loc[['T5']]])
        tfs, genes = self.script.read_network(self.written(twice, 'twice.csv', 'matrix'))
        self.assertEqual(len(tfs), 12)
        self.assertEqual(tfs['T5'], 2 * self.treated.loc['T5'].sum())
        tfs, genes = self.script.read_network(self.written(twice, 'twice.txt', 'panda'))
        self.assertEqual(len(tfs), 12)
        self.assertEqual(tfs['T5'], 2 * self.treated.loc['T5'].sum())

    def test_a_file_it_cannot_use_is_refused_with_the_reason(self):
        def file(name, text):
            path = os.path.join(self.folder, name)
            with open(path, 'w') as f:
                f.write(text)
            return path
        samples = ''.join('%s %s 1.0 2.0 3.0 4.0\n' % (tf, gene) for tf in self.TFS for gene in self.GENES)
        bare    = '\n'.join(' '.join(str(float(weight)) for weight in row) for row in self.treated.values) + '\n'
        for path, layout, reason in ((file('bare.txt', bare), 'auto', 'does not name its rows'),
                                     (file('samples.txt', samples), 'auto', 'not all its cells are numbers'),
                                     (file('samples.txt', samples), 'edges', 'this file has 6 columns'),
                                     (file('words.txt', 'T1 G1 high\nT1 G2 low\nT2 G1 low\n'), 'auto', 'not all numbers'),
                                     (file('line.txt', 'T1 G1 1.0\n'), 'auto', 'no network in this file'),
                                     (file('empty.txt', ''), 'auto', 'no network in this file')):
            with self.assertRaises(SystemExit, msg=path) as refused:
                self.script.read_network(path, layout)
            self.assertIn(reason, str(refused.exception))

    def test_the_lists(self):
        treated = self.script.side([self.written(self.treated, 'treated.csv', 'matrix')])
        control = self.script.side([self.written(self.control, 'control.txt', 'panda')])
        for kind, up, down, change in ((0, 'T1', 'T2', 6.0), (1, 'G3', 'G4', 12.0)):
            table = self.script.profile(treated[kind], control[kind])
            self.assertEqual(table.loc[up, 'difference'], change)
            self.assertAlmostEqual(table.loc[up, 'z'], 11 / np.sqrt(22))       # change / sqrt(2 * change^2 / 11)
            self.assertAlmostEqual(table.loc[down, 'z'], -11 / np.sqrt(22))
            self.assertEqual(self.script.lists(table), ([up], [down]))
            self.assertEqual(self.script.lists(table, cutoff=3), ([], []))

    def test_several_networks_on_a_side_are_averaged(self):
        stronger = self.control + 2 * (self.treated - self.control)
        tfs, genes = self.script.side([self.written(self.control, 'a.csv', 'matrix'), self.written(stronger, 'b.csv', 'matrix')])
        self.assertEqual(dict(tfs), dict(self.treated.sum(axis=1)))
        self.assertEqual(dict(genes), dict(self.treated.sum(axis=0)))

    def test_only_the_names_of_both_sides_count(self):
        treated = self.script.side([self.written(self.treated.drop(index='T12', columns='G12'), 'treated.csv', 'matrix')])
        control = self.script.side([self.written(self.control, 'control.csv', 'matrix')])
        table = self.script.profile(treated[0], control[0])
        self.assertEqual(len(table), 11)
        self.assertNotIn('T12', table.index)

    def test_networks_that_do_not_differ_give_no_list(self):
        same = self.script.side([self.written(self.control, 'control.csv', 'matrix')])
        self.assertEqual(self.script.lists(self.script.profile(same[0], same[0])), ([], []))

    def test_the_files_it_writes(self):
        out = os.path.join(self.folder, 'mine')
        with mock.patch('builtins.print'):
            self.script.main(['--treated', self.written(self.treated, 'treated.csv', 'matrix'),
                              '--control', self.written(self.control, 'control.tsv', 'tabs'), '--out', out])
        read = lambda name: open(out + name).read()
        self.assertEqual((read('_TF_up.txt'), read('_TF_down.txt')), ('T1\n', 'T2\n'))
        self.assertEqual((read('_gene_up.txt'), read('_gene_down.txt')), ('G3\n', 'G4\n'))
        scores = pd.read_csv(out + '_TF_scores.csv', index_col=0)
        self.assertEqual(list(scores.columns), ['treated', 'control', 'difference', 'z'])
        self.assertEqual((scores.index.name, len(scores)), ('TF', 12))
