"""Tests of the CCLE map (/cclemap/) that need neither the databases nor the map's table:
how a gene is found in the map, which edges are chosen and how they are drawn.

    python manage.py test grandapp
"""
import json
import os
import tempfile
from unittest import mock

import pandas as pd
from django.test import RequestFactory, SimpleTestCase

from . import cclemap, forms, views

# A small map with the eight pairs of layers of the real one.  AAA and BBB are an expression node
# and a dependency node under the same name, as 1,038 genes of the real map are.
EDGES = pd.DataFrame(
    [('cnv_AAA (1)',   'AAA (1)',  0.90, 'cnv',    'exp'),
     ('cnv_AAA (1)',   'BBB (2)', -0.20, 'cnv',    'exp'),
     ('AAA_1_100_200', 'AAA (1)', -0.80, 'methyl', 'exp'),
     ('BBB_X_5_9',     'CCC (3)',  0.30, 'methyl', 'exp'),
     ('H3K4me1',       'BBB (2)',  0.40, 'hm',     'exp'),
     ('hsa-miR-21',    'AAA (1)', -0.50, 'mir',    'exp'),
     ('hsa-miR-210',   'CCC (3)',  0.10, 'mir',    'exp'),
     ('AAA (1)',       'AAA',      0.70, 'exp',    'prot'),
     ('BBB (2)',       'DDD',     -0.60, 'exp',    'prot'),
     ('CCC (3)',       'DDD',      0.05, 'exp',    'prot'),
     ('AAA',           'C32:1 PC', 0.02, 'prot',   'met'),
     ('DDD',           'aspirin', -0.03, 'prot',   'drugs'),
     ('AAA',           'AAA (1)',  0.01, 'prot',   'dep'),
     ('DDD',           'BBB (2)', -0.04, 'prot',   'dep')],
    columns=['source', 'target', 'value', 'sourcegroup', 'targetgroup'], index=range(100, 114))

# The same map with scores.  The values of the pairs below protein are on a much smaller scale
# than the others, as in the real map; the scores are on one scale.
SCORED = EDGES.assign(score=[9.0, -2.0, -8.0, 3.0, 4.0, -5.0, 1.0, 7.0, -6.0, 0.5, 20.0, -30.0, 10.0, -40.0])


def pairs(edges):
    return sorted(zip(edges['source'], edges['target']))


class GeneNames(SimpleTestCase):
    def test_the_gene_of_a_node(self):
        self.assertEqual(cclemap.geneOf('cnv_TP53 (7157)', 'cnv'), 'TP53')
        self.assertEqual(cclemap.geneOf('TP53 (7157)', 'exp'), 'TP53')
        self.assertEqual(cclemap.geneOf('TP53 (7157)', 'dep'), 'TP53')
        self.assertEqual(cclemap.geneOf('TP53_17_7578811_7579811', 'methyl'), 'TP53')
        self.assertEqual(cclemap.geneOf('RB1-DT_13_48877797_48878797', 'methyl'), 'RB1-DT')
        self.assertEqual(cclemap.geneOf('MAGEA4_X_151081366_151082366', 'methyl'), 'MAGEA4')
        self.assertEqual(cclemap.geneOf('KRAS', 'prot'), 'KRAS')

    def test_the_other_layers_have_no_gene(self):
        for name, layer in (('hsa-miR-21', 'mir'), ('H3K4me1', 'hm'), ('methionine', 'met'), ('rosuvastatin', 'drugs')):
            self.assertIsNone(cclemap.geneOf(name, layer))


class Search(SimpleTestCase):
    def setUp(self):
        self.map = cclemap.Map(EDGES)

    def test_the_map_is_counted_by_node_and_not_by_name(self):
        # 13 names, of which AAA (1) and BBB (2) are each two nodes
        self.assertEqual(self.map.about()['edges'], 14)
        self.assertEqual(len(set(EDGES['source']) | set(EDGES['target'])), 13)
        self.assertEqual(self.map.about()['nodes'], 15)

    def test_names_as_typed(self):
        self.assertEqual(self.map.typed(' aaa, BBB ;ccc\r\nDDD\tAAA '), ['aaa', 'BBB', 'ccc', 'DDD', 'AAA'])
        self.assertEqual(self.map.typed('AAA BBB'), ['AAA', 'BBB'])
        self.assertEqual(self.map.typed('AAA, AAA'), ['AAA'])
        self.assertEqual(self.map.typed('"AAA", \'BBB\''), ['AAA', 'BBB'])
        self.assertEqual(self.map.typed(''), [])
        self.assertEqual(self.map.typed(None), [])

    def test_a_name_of_two_words_stays_whole(self):
        self.assertEqual(self.map.typed('c32:1  pc, aspirin'), ['c32:1 pc', 'aspirin'])
        self.assertEqual(self.map.typed('AAA (1)'), ['AAA (1)'])

    def test_a_gene_is_found_in_every_layer_that_has_it(self):
        found, nodes, names, left = self.map.search('aaa')
        self.assertEqual(set(nodes), {'AAA (1)\tdep', 'AAA (1)\texp', 'AAA\tprot', 'AAA_1_100_200\tmethyl', 'cnv_AAA (1)\tcnv'})
        self.assertEqual(names, [{'name': 'AAA', 'edges': 7, 'close': [], 'layers': [
            {'layer': 'copy number', 'edges': 2}, {'layer': 'methylation', 'edges': 1}, {'layer': 'expression', 'edges': 4},
            {'layer': 'protein', 'edges': 3}, {'layer': 'dependency', 'edges': 1}]}])
        self.assertEqual(left, 0)
        self.assertEqual(sorted(found.index), [100, 101, 102, 105, 107, 110, 112])
        # an edge between two nodes of the gene (expression to protein, protein to dependency)
        # is at both nodes and is one edge
        self.assertEqual(len(found), 7)

    def test_the_edges_counted_are_those_found(self):
        for text in ('AAA', 'BBB', 'CCC, DDD', 'aspirin'):
            found, nodes, names, left = self.map.search(text)
            self.assertGreaterEqual(sum(name['edges'] for name in names), len(found))
            self.assertTrue((found['sourcenode'].isin(nodes) | found['targetnode'].isin(nodes)).all())

    def test_a_gene_is_not_found_inside_another_name(self):
        # BBB is not the methylation region BBB_X_5_9's neighbour CCC, nor part of any other name
        found, nodes, names, left = self.map.search('BB')
        self.assertEqual((len(found), nodes), (0, []))
        self.assertEqual(names[0]['edges'], 0)

    def test_the_other_layers_are_found_by_name(self):
        for text, layer, edges in (('HSA-MIR-21', 'miRNA', 1), ('h3k4me1', 'histone marks', 1), ('Aspirin', 'drug', 1), ('C32:1 PC', 'metabolite', 1)):
            found, nodes, names, left = self.map.search(text)
            self.assertEqual(names[0]['layers'], [{'layer': layer, 'edges': edges}])
            self.assertEqual(len(found), edges)

    def test_a_whole_name_finds_the_nodes_of_that_name(self):
        found, nodes, names, left = self.map.search('AAA (1)')
        self.assertEqual(set(nodes), {'AAA (1)\tdep', 'AAA (1)\texp'})
        self.assertEqual(names[0]['name'], 'AAA (1)')

    def test_names_that_are_not_in_the_map(self):
        found, nodes, names, left = self.map.search('ZZZ, AAA')
        self.assertEqual([(name['name'], name['edges']) for name in names], [('ZZZ', 0), ('AAA', 7)])
        self.assertEqual(len(found), 7)
        found, nodes, names, left = self.map.search('zzz')
        self.assertEqual((len(found), nodes, names), (0, [], [{'name': 'zzz', 'edges': 0, 'layers': [], 'close': []}]))

    def test_close_names_are_offered(self):
        self.assertEqual(self.map.close('mir-21'), ['hsa-miR-21', 'hsa-miR-210'])     # names that hold it
        self.assertEqual(self.map.close('hsa'), ['hsa-miR-21', 'hsa-miR-210'])        # names that begin like it
        self.assertEqual(self.map.close('H3K'), ['H3K4me1'])
        self.assertEqual(self.map.close('AA'), [])                                    # too short to tell
        self.assertEqual(self.map.close('cnv'), [])                                   # a gene is offered by its symbol,
        self.assertEqual(self.map.close('AAA_'), [])                                  # not by the whole names of its nodes
        self.assertEqual(self.map.close('R-2'), [])                                   # three letters inside a name are not enough
        self.assertEqual(self.map.close('iR-2'), ['hsa-miR-21', 'hsa-miR-210'])
        self.assertEqual(self.map.search('mir-21')[2][0]['close'], ['hsa-miR-21', 'hsa-miR-210'])

    def test_no_more_names_than_the_page_takes(self):
        text = ', '.join(['AAA'] + ['N%d' % i for i in range(cclemap.MOST_NAMES + 4)])
        found, nodes, names, left = self.map.search(text)
        self.assertEqual((len(names), left), (cclemap.MOST_NAMES, 5))


class Selection(SimpleTestCase):
    def setUp(self):
        self.map = cclemap.Map(EDGES)
        self.edges = self.map.edges

    def test_the_strongest_edges(self):
        self.assertEqual(list(cclemap.strongest(self.edges, 2, True, False).index), [107, 100])
        self.assertEqual(list(cclemap.strongest(self.edges, 2, False, False).index), [102, 108])
        self.assertEqual(list(cclemap.strongest(self.edges, 2, True, True).index), [102, 100])
        self.assertEqual(list(cclemap.strongest(self.edges, 2, False, True).index), [112, 110])
        self.assertEqual(len(cclemap.strongest(self.edges, 500, True, False)), 14)
        self.assertEqual(len(cclemap.strongest(self.edges, 500, False, True)), 14)
        self.assertEqual(len(cclemap.strongest(self.edges.iloc[:0], 5, True, True)), 0)

    def test_all_layers_together(self):
        self.assertEqual(list(cclemap.choose(self.edges, 3).index), [104, 107, 100])

    def test_the_layers_ticked(self):
        chosen = cclemap.choose(self.edges, 1, boxes=['mir', 'cnv'])
        self.assertEqual(list(chosen.index), [100, 106])                 # copy number first, then miRNA
        chosen = cclemap.choose(self.edges, 1, largest=False, boxes=cclemap.BOXES)
        self.assertEqual(list(chosen.index), [101, 102, 105, 108, 113, 104])

    def test_a_path_from_a_layer_above_expression(self):
        # miRNA -> the expression nodes they reach -> the proteins these reach -> what the proteins point at
        chosen = cclemap.choose(self.edges, 10, start='mir')
        self.assertEqual(pairs(chosen), pairs(self.edges.loc[[105, 106, 107, 109, 110, 111, 112, 113]]))
        chosen = cclemap.choose(self.edges, 1, start='mir')
        self.assertEqual(list(chosen.index), [106, 109, 111])

    def test_a_path_from_expression_and_from_protein(self):
        chosen = cclemap.choose(self.edges, 1, start='exp')
        self.assertEqual(list(chosen.index), [110, 100, 107])            # below the protein reached, into expression, out of it
        chosen = cclemap.choose(self.edges, 1, start='prot')
        self.assertEqual(list(chosen.index), [100, 107, 110])            # above the expression node, into protein, out of it

    def test_a_path_back_from_a_phenotype(self):
        chosen = cclemap.choose(self.edges, 10, start='drugs')
        self.assertEqual(pairs(chosen), pairs(self.edges.loc[[111, 108, 109, 101, 104, 103, 106]]))

    def test_a_path_does_not_pass_from_a_node_to_its_namesake_in_another_layer(self):
        # Back from dependency: the proteins, the expression nodes that point at them, and the
        # edges into these expression nodes -- not the edges into the dependency nodes that are
        # named like them.
        parts = cclemap.path(self.edges, 'dep', lambda edges: edges)
        self.assertEqual(sorted(parts[2].index), [112, 113])
        self.assertEqual(sorted(parts[1].index), [107, 108, 109])
        self.assertEqual(sorted(parts[0].index), [100, 101, 102, 103, 104, 105, 106])
        self.assertEqual(set(parts[0]['targetgroup']), {'exp'})
        # and forward from expression: the edges that leave the proteins, not those that leave
        # an expression node named like a dependency node the proteins point at
        self.assertEqual(sorted(cclemap.after(self.edges.loc[[112, 113]], self.edges).index), [])

    def test_the_choice_among_the_edges_of_a_search(self):
        found = self.map.search('BBB')[0]
        self.assertEqual(sorted(found.index), [101, 103, 104, 108, 113])
        self.assertEqual(list(cclemap.choose(self.edges, 2, first=found).index), [103, 104])
        self.assertEqual(list(cclemap.choose(self.edges, 5, boxes=['hm', 'exp'], first=found).index), [108, 104])
        self.assertEqual(len(cclemap.choose(self.edges, 5, boxes=['mir'], first=found)), 0)

    def test_a_path_starts_with_the_edges_of_a_search_and_goes_on_through_the_map(self):
        found = self.map.search('BBB')[0]
        chosen = cclemap.choose(self.edges, 10, start='methyl', first=found)
        # BBB's methylation edge, then expression CCC -> protein DDD, then DDD's edges
        self.assertEqual(list(chosen.index), [103, 109, 113, 111])
        self.assertEqual(len(cclemap.choose(self.edges, 10, start='mir', first=found)), 0)


class Drawing(SimpleTestCase):
    def setUp(self):
        self.map = cclemap.Map(EDGES)

    def draw(self, edges, marked=()):
        nodes, edges = cclemap.drawing(edges, marked)
        return json.loads(nodes), json.loads(edges)

    def test_a_name_in_two_layers_is_two_nodes(self):
        nodes, edges = self.draw(self.map.edges)
        self.assertEqual(len(nodes), 15)
        self.assertEqual([node['id'] for node in nodes], list(range(15)))
        named = [(node['label'], node['group']) for node in nodes if node['label'] == 'AAA (1)']
        self.assertEqual(named, [('AAA (1)', 'dep'), ('AAA (1)', 'exp')])
        group = {node['id']: node['group'] for node in nodes}
        for edge in edges:
            self.assertEqual((group[edge['from']], group[edge['to']]), (edge['sourcegroup'], edge['targetgroup']))

    def test_nodes_are_in_the_order_of_their_names(self):
        nodes, edges = self.draw(self.map.edges.loc[[105, 106, 111]])
        self.assertEqual([node['label'] for node in nodes], ['AAA (1)', 'CCC (3)', 'DDD', 'aspirin', 'hsa-miR-21', 'hsa-miR-210'])

    def test_an_edge_is_drawn_by_its_size_and_coloured_by_its_sign(self):
        nodes, edges = self.draw(self.map.edges.loc[[100, 102]])
        self.assertEqual([(edge['value'], edge['color'], edge['arrows']) for edge in edges], [(0.9, 'green', 'to'), (0.8, 'red', 'to')])
        self.assertEqual(list(edges[0]), ['value', 'sourcegroup', 'targetgroup', 'from', 'to', 'arrows', 'color'])

    def test_the_nodes_searched_for_are_marked(self):
        found, marked, names, left = self.map.search('DDD')
        nodes, edges = self.draw(found, marked)
        self.assertEqual([node['label'] for node in nodes if 'borderWidth' in node], ['DDD'])
        self.assertEqual([sorted(node) for node in nodes if 'borderWidth' not in node][0], ['group', 'id', 'label'])

    def test_the_rows_of_the_table(self):
        rows = cclemap.rows(self.map.edges.loc[[112, 102, 111]])
        self.assertEqual(rows[0], {'sourcelayer': 'methylation', 'source': 'AAA_1_100_200', 'targetlayer': 'expression',
                                   'target': 'AAA (1)', 'value': -0.8, 'score': None})
        self.assertEqual([row['value'] for row in rows], [-0.8, -0.03, 0.01])


class Scores(SimpleTestCase):
    """A table with scores: edges are compared, drawn and listed by score, not by value."""

    def setUp(self):
        self.map = cclemap.Map(SCORED)

    def test_the_strongest_edges_are_those_of_the_largest_scores(self):
        self.assertEqual(list(cclemap.strongest(self.map.edges, 2).index), [112, 110])
        self.assertEqual(list(cclemap.strongest(self.map.edges, 2, largest=False).index), [113, 111])
        self.assertEqual(list(cclemap.strongest(self.map.edges, 2, absolute=True).index), [111, 113])
        # by value these would be the copy number and the expression edge
        self.assertEqual(list(cclemap.strongest(cclemap.Map(EDGES).edges, 2).index), [107, 100])

    def test_all_layers_together_are_compared_by_score(self):
        self.assertEqual(pairs(cclemap.choose(self.map.edges, 3, absolute=True)),
                         [('AAA', 'C32:1 PC'), ('DDD', 'BBB (2)'), ('DDD', 'aspirin')])

    def test_an_edge_is_drawn_by_its_score_and_coloured_by_its_sign(self):
        nodes, edges = cclemap.drawing(self.map.edges.loc[[100, 111]])
        self.assertEqual([(edge['value'], edge['color']) for edge in json.loads(edges)], [(9.0, 'green'), (30.0, 'red')])

    def test_the_rows_give_the_value_and_the_score(self):
        rows = cclemap.rows(self.map.edges.loc[[100, 111]])
        self.assertEqual([(row['value'], row['score']) for row in rows], [(-0.03, -30.0), (0.9, 9.0)])

    def test_the_page_shows_the_scores_of_a_table_that_has_them(self):
        ask = lambda: views.babelomic(RequestFactory().post('/cclemap/', {'topbottom': 'Largest', 'nedges': '70', 'connex': 'Histone',
                                                                          'agg': 'on', 'genes': 'DDD'})).content.decode()
        with mock.patch.object(forms.BabelForm, 'save', lambda self, *args, **kwargs: None):
            with mock.patch.object(cclemap, 'load', lambda path=None: self.map):
                html = ask()
                self.assertIn('<th scope="col">Score</th>', html)
                self.assertIn('>-40</td>', html)
            with mock.patch.object(cclemap, 'load', lambda path=None: cclemap.Map(EDGES)):
                self.assertNotIn('<th scope="col">Score</th>', ask())


class TheTable(SimpleTestCase):
    def test_the_table_is_read_once_and_again_when_it_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'map.csv')
            EDGES.to_csv(path)
            first = cclemap.load(path)
            self.assertEqual(len(first.edges), 14)
            self.assertEqual(list(first.edges.index), list(EDGES.index))
            self.assertIs(cclemap.load(path), first)
            EDGES.iloc[:5].to_csv(path)
            os.utime(path, (1, 1))
            self.assertEqual(len(cclemap.load(path).edges), 5)
        cclemap._kept.clear()

    def test_a_name_that_reads_like_a_missing_value_stays_a_name(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'map.csv')
            named = SCORED.copy()
            named.loc[111, 'target'], named.loc[110, 'target'] = 'NA', 'nan'
            named.to_csv(path)
            edges = cclemap.load(path).edges
            self.assertEqual(list(edges.loc[[110, 111], 'target']), ['nan', 'NA'])
            self.assertEqual(str(edges['score'].dtype), 'float64')
        cclemap._kept.clear()

    def test_the_page_opens_without_the_table(self):
        with mock.patch.object(cclemap, 'FILE', os.path.join(tempfile.gettempdir(), 'no-such-map.csv')):
            cclemap._kept.clear()
            self.assertEqual(cclemap.about(), {'built': cclemap.BUILT, 'tool': cclemap.TOOL, 'toolLink': cclemap.TOOL_LINK})


class ThePage(SimpleTestCase):
    """The view, with the small map in place of the real one and without the table of selections."""

    def setUp(self):
        small = cclemap.Map(EDGES)
        for patch in (mock.patch.object(cclemap, 'load', lambda path=None: small),
                      mock.patch.object(forms.BabelForm, 'save', lambda self, *args, **kwargs: None)):
            patch.start()
            self.addCleanup(patch.stop)

    def ask(self, **posted):
        posted = dict({'topbottom': 'Largest', 'nedges': '70', 'connex': 'Histone'}, **posted)
        with mock.patch.object(views, 'render', lambda request, template, page: page):
            page = views.babelomic(RequestFactory().post('/cclemap/', posted))
        page['nodes'], page['edges'] = json.loads(page['nodes']), json.loads(page['edges'])
        return page

    def test_the_page_as_it_opens(self):
        with mock.patch.object(views, 'render', lambda request, template, page: page):
            page = views.babelomic(RequestFactory().get('/cclemap/'))
        self.assertEqual(len(json.loads(page['nodes'])), 9)
        self.assertEqual(page['map']['nodes'], 15)
        self.assertNotIn('search', page)
        self.assertNotIn('problem', page)

    def test_without_a_search_the_strongest_edges_are_drawn(self):
        page = self.ask(agg='on')
        self.assertEqual(len(page['edges']), 14)
        self.assertNotIn('search', page)
        self.assertNotIn('rows', page)
        self.assertEqual(len(self.ask(mir='on')['edges']), 2)
        self.assertEqual(len(self.ask(gp='on', connex='miRNA')['edges']), 8)

    def test_a_search(self):
        page = self.ask(agg='on', genes='ccc')
        self.assertEqual(page['search']['names'][0]['name'], 'CCC')
        self.assertEqual(page['search']['told'], 'Drawn: 3 of their 3 edges.')
        self.assertFalse(page['search']['missing'])
        self.assertEqual(len(page['edges']), 3)
        self.assertEqual([row['source'] for row in page['rows']], ['BBB_X_5_9', 'hsa-miR-210', 'CCC (3)'])
        self.assertEqual([node['label'] for node in page['nodes'] if 'borderWidth' in node], ['CCC (3)'])

    def test_a_search_within_the_layers_ticked(self):
        page = self.ask(mir='on', genes='CCC')
        self.assertEqual(page['search']['told'], 'Drawn: 1 of their 3 edges.')
        self.assertEqual([row['source'] for row in page['rows']], ['hsa-miR-210'])

    def test_a_search_with_no_edge_in_the_layers_ticked_is_drawn_from_all_layers(self):
        page = self.ask(mir='on', genes='BBB')
        self.assertEqual(page['search']['told'], 'Drawn: 5 of their 5 edges, from all layers (none is in the layers ticked).')
        self.assertEqual(len(page['edges']), 5)

    def test_a_path_from_a_search(self):
        page = self.ask(gp='on', connex='Methylation', genes='BBB')
        self.assertEqual(page['search']['told'], 'Drawn: the path that starts with their edges in the methylation layer (4 edges).')
        self.assertEqual(len(page['edges']), 4)
        page = self.ask(gp='on', connex='miRNA', genes='BBB')
        self.assertEqual(page['search']['told'], 'Drawn: 5 of their 5 edges (none starts a path from the miRNA layer).')

    def test_a_name_that_is_not_in_the_map(self):
        page = self.ask(agg='on', genes='ZZZ, hsa-mir')
        self.assertEqual(page['search']['told'], 'None of these names is in the map.')
        self.assertTrue(page['search']['missing'])
        self.assertEqual(page['search']['names'][1]['close'], ['hsa-miR-21', 'hsa-miR-210'])
        self.assertEqual(len(page['nodes']), 9)                              # the page as it opens
        self.assertEqual(page['rows'], [])
        self.assertNotIn('problem', page)

    def test_separators_alone_are_no_search(self):
        page = self.ask(agg='on', genes=' , ;')
        self.assertNotIn('search', page)
        self.assertEqual(len(page['edges']), 14)

    def test_one_name_in_the_map_and_one_not(self):
        page = self.ask(agg='on', genes='ZZZ CCC')
        self.assertTrue(page['search']['missing'])
        self.assertEqual(page['search']['told'], 'Drawn: 3 of their 3 edges.')

    def test_a_form_that_cannot_be_read_is_answered(self):
        with mock.patch.object(views, 'render', lambda request, template, page: page):
            page = views.babelomic(RequestFactory().post('/cclemap/', {'topbottom': 'Largest', 'connex': 'Histone'}))
        self.assertIn('could not be read', page['problem'])
        self.assertEqual(len(json.loads(page['nodes'])), 9)
        page = self.ask(agg='on', genes='A' * 1001)
        self.assertIn('genes', page['problem'])

    def test_no_more_edges_than_the_slider_goes_to(self):
        many = pd.DataFrame({'source': ['hsa-miR-%d' % i for i in range(400)], 'target': ['G%d (%d)' % (i % 7, i % 7) for i in range(400)],
                             'value': [i / 1000 for i in range(400)], 'sourcegroup': 'mir', 'targetgroup': 'exp'})
        large = cclemap.Map(many)
        with mock.patch.object(cclemap, 'load', lambda path=None: large):
            self.assertEqual(len(self.ask(agg='on', nedges='100000')['edges']), views.MOST_EDGES)
            self.assertEqual(len(self.ask(agg='on', nedges='60', genes='G1')['edges']), 57)        # all of G1's
            self.assertEqual(len(self.ask(agg='on', nedges='50', genes='G1')['edges']), 50)

    def test_the_boxes_that_have_no_say_come_back_switched_off(self):
        off = lambda page: sorted(name for name, field in page['netform'].fields.items() if field.widget.attrs.get('disabled'))
        layers = ['cnv', 'dep', 'exp', 'hm', 'met', 'methyl', 'mir', 'prot']
        self.assertEqual(off(self.ask(gp='on')), sorted(layers + ['agg', 'allay']))
        self.assertEqual(off(self.ask(agg='on')), sorted(layers + ['allay']))
        self.assertEqual(off(self.ask()), sorted(layers + ['allay']))            # no box: all layers together
        self.assertEqual(self.ask()['netform'].fields['agg'].widget.attrs.get('checked'), 'checked')
        self.assertEqual(off(self.ask(mir='on')), [])
        self.assertEqual(off(self.ask(allay='on')), ['agg'])

    def test_the_page_is_written_out(self):
        request = RequestFactory().post('/cclemap/', {'topbottom': 'Largest', 'nedges': '70', 'connex': 'Histone', 'agg': 'on',
                                                      'genes': 'AAA, <b>zzz</b>'})
        html = views.babelomic(request).content.decode()
        self.assertIn('<strong>AAA</strong>', html)
        self.assertIn('7 edges in the map', html)
        self.assertIn('copy number 2, methylation 1, expression 4, protein 3, dependency 1', html)
        self.assertIn('&lt;b&gt;zzz&lt;/b&gt;', html)                           # what was typed is shown as text
        self.assertNotIn('<b>zzz</b>', html)
        self.assertIn('id="maptable"', html)
        self.assertIn('Map version: %s' % cclemap.BUILT, html)
        self.assertIn('name="genes"', html)
        html = views.babelomic(RequestFactory().get('/cclemap/')).content.decode()
        self.assertIn('name="genes"', html)
        self.assertNotIn('id="maptable"', html)
        self.assertNotIn('id="searchresult"', html)
