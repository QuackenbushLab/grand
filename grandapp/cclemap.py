"""
The CCLE map (/cclemap/): a network that links nine kinds of measurements of the cancer cell
lines (its "layers"), drawn from partial correlations computed with DRAGON.

The map is one table of edges, data/finalMatEdges.csv, which is on the server only (data/ is
not in git).  Its columns are source, target, value, sourcegroup, targetgroup and score.  It
links eight pairs of layers,

    copy number, methylation, histone marks, miRNA  ->  expression  ->  protein  ->
    metabolite, drug, dependency

and holds, for each pair, the 2,000 largest and the 2,000 smallest partial correlations
(32,000 edges between 20,093 nodes).  Two edges are compared by their score: the partial
correlation divided by the standard deviation of all the partial correlations between the two
layers of the edge, because the eight pairs of layers are not on one scale.

A node is a name in a layer.  A name alone does not tell two nodes apart: 1,038 genes are in the
map as an expression node and as a dependency node of the same name.

In five layers a node stands for a gene and its name holds the gene's symbol:

    copy number   cnv_TP53 (7157)
    methylation   TP53_17_7578811_7579811    (symbol, chromosome, start and end of the region)
    expression    TP53 (7157)
    protein       KRAS
    dependency    TP53 (7157)

so a search for a gene finds its node in each of these layers.  The nodes of the other four
layers (histone marks, miRNAs, metabolites, drugs) are found by their whole name.
"""
import json
import os
import re

import numpy as np
import pandas as pd
from django.conf import settings

FILE = os.path.join(settings.BASE_DIR, 'data', 'finalMatEdges.csv')

# What the page says about the map: when its table was built, and with what.
BUILT = 'December 2026'
TOOL = 'DRAGON (netZooPy 0.11.0)'
TOOL_LINK = 'https://github.com/netZoo/netZooPy/releases'

# The layers, from genotype to phenotype, and how the page names them.
LAYERS = {'cnv': 'copy number', 'methyl': 'methylation', 'hm': 'histone marks', 'mir': 'miRNA',
          'exp': 'expression', 'prot': 'protein', 'met': 'metabolite', 'drugs': 'drug',
          'dep': 'dependency'}
UPSTREAM = ('cnv', 'methyl', 'hm', 'mir')     # the layers that point at expression
# The layers of the "Layers" boxes, in the order their edges are put together.
BOXES = ('cnv', 'methyl', 'mir', 'exp', 'prot', 'hm')
# The starting layers of "Genotype to phenotype", as the form names them.
STARTS = {'Histone': 'hm', 'CNV': 'cnv', 'Methylation': 'methyl', 'miRNA': 'mir', 'mRNA': 'exp',
          'Protein': 'prot', 'Metabolism': 'met', 'Drugs': 'drugs', 'Dependency': 'dep'}

MOST_NAMES = 30    # names searched at a time
MOST_CLOSE = 5     # names offered in place of one that is not in the map


def geneOf(name, layer):
    """The symbol of the gene a node stands for; None in the layers whose nodes are not genes."""
    if layer == 'cnv' and name.startswith('cnv_'):
        name = name[4:]
    if layer in ('cnv', 'exp', 'dep'):
        return re.sub(r' \(\d+\)$', '', name)
    if layer == 'methyl':
        return re.sub(r'_[^_]+_\d+_\d+$', '', name)
    if layer == 'prot':
        return name
    return None


def _key(names, layers):
    """What tells a node apart: its name and its layer.  A tab sorts before any character of a
    name, so nodes in the order of their keys are in the order of their names."""
    return names.astype(str) + '\t' + layers.astype(str)


class Map:
    """The table of edges, and the names its nodes are found by."""

    def __init__(self, edges):
        edges = edges.copy()
        # What two edges are compared by: their score, which is on one scale for the eight pairs
        # of layers.  A table made before the scores is compared by value.
        edges['strength'] = edges['score'] if 'score' in edges.columns else edges['value']
        edges['absvalue'] = np.abs(edges['strength'])
        edges['sourcenode'] = _key(edges['source'], edges['sourcegroup'])
        edges['targetnode'] = _key(edges['target'], edges['targetgroup'])
        self.edges = edges
        self.nodes = sorted(set(edges['sourcenode']) | set(edges['targetnode']))
        self.found = {}     # a name in capitals -> the nodes it finds
        self.shown = {}     # a name in capitals -> the name as the map writes it
        self.short = set()  # the names to offer: a gene's symbol, not the whole names of its nodes
        for node in self.nodes:
            name, layer = node.split('\t')
            gene = geneOf(name, layer)
            self.short.add((gene or name).upper())
            for spelling in dict.fromkeys((gene, name)):
                if spelling:
                    self.found.setdefault(spelling.upper(), []).append(node)
                    self.shown.setdefault(spelling.upper(), spelling)

    def typed(self, text):
        """The names typed in the search box, each once.  Commas, semicolons and line breaks
        separate names, and so do spaces, unless the words between two separators are together
        the name of a node (some metabolites have a name of two words)."""
        names = []
        for piece in re.split(r'[,;\n\r\t]+', (text or '').replace('"', ' ').replace("'", ' ')):
            piece = ' '.join(piece.split())
            names += [piece] if piece.upper() in self.found else piece.split()
        return list(dict.fromkeys(names))

    def close(self, name):
        """Names of the map that begin like a name that is not in it, the shortest first; when
        none does, those that hold it.  A few letters are too little to go by."""
        typed = name.upper()
        keys = [key for key in self.short if key.startswith(typed)] if len(typed) >= 3 else []
        if not keys and len(typed) >= 4:
            keys = [key for key in self.short if typed in key]
        return [self.shown[key] for key in sorted(keys, key=lambda key: (len(key), key))[:MOST_CLOSE]]

    def search(self, text):
        """What the map holds for the names typed in the search box.

        Returns the edges that touch a node of one of these names, the nodes of these names,
        one entry per name for the page ({'name', 'edges', 'layers', 'close'}; 'layers' lists
        each layer that has a node of this name with the number of edges at that node), and how
        many names were left out because more than MOST_NAMES were typed."""
        names = self.typed(text)
        left, names = max(0, len(names) - MOST_NAMES), names[:MOST_NAMES]
        edges, entries, nodes = self.edges, [], []
        for name in names:
            mine = self.found.get(name.upper(), [])
            layers = []
            for layer in LAYERS:
                here = [node for node in mine if node.endswith('\t' + layer)]
                if here:
                    count = int((edges['sourcenode'].isin(here) | edges['targetnode'].isin(here)).sum())
                    layers.append({'layer': LAYERS[layer], 'edges': count})
            touched = edges['sourcenode'].isin(mine) | edges['targetnode'].isin(mine)
            entries.append({'name': self.shown.get(name.upper(), name), 'edges': int(touched.sum()),
                            'layers': layers, 'close': [] if mine else self.close(name)})
            nodes += mine
        found = edges[edges['sourcenode'].isin(nodes) | edges['targetnode'].isin(nodes)]
        return found, nodes, entries, left

    def about(self):
        """The lines of the page about the map itself."""
        return {'built': BUILT, 'tool': TOOL, 'toolLink': TOOL_LINK,
                'edges': len(self.edges), 'nodes': len(self.nodes)}


_kept = {}

def load(path=None):
    """The map, read once and again when its file changes."""
    path = path or FILE
    stamp = (path, os.path.getmtime(path), os.path.getsize(path))
    if _kept.get('stamp') != stamp:
        # the names are read as they are written: one that reads like a missing value ("NA") stays a name
        _kept['map'] = Map(pd.read_csv(path, index_col=0, keep_default_na=False,
                                       na_values={'value': [''], 'score': ['']}))
        _kept['stamp'] = stamp
    return _kept['map']


def about():
    """What the page says about the map; without the counts when the table is not there."""
    try:
        return load().about()
    except OSError:
        return {'built': BUILT, 'tool': TOOL, 'toolLink': TOOL_LINK}


# ---------------------------------------------------------------------------------------------
# Choosing the edges to draw
# ---------------------------------------------------------------------------------------------
def strongest(edges, nedges, largest=True, absolute=False):
    """The largest or the smallest edges of a table, by score or by absolute score."""
    edges = edges.sort_values(by=['absvalue' if absolute else 'strength'])
    return edges.iloc[max(0, len(edges) - nedges):] if largest else edges.iloc[:nedges]


def after(edges, table):
    """The edges of a table that leave the nodes these edges arrive at."""
    return table[table['sourcenode'].isin(edges['targetnode'].unique())]


def before(edges, table):
    """The edges of a table that arrive at the nodes these edges leave."""
    return table[table['targetnode'].isin(edges['sourcenode'].unique())]


def path(table, start, pick, first=None):
    """The "Genotype to phenotype" selection: the strongest edges of the starting layer, then
    the strongest edges at the nodes these reach in the next layer, and so on through
    expression and protein.  `pick` keeps the strongest edges of a table.  `first` holds the
    edges the path may start with (those of the names searched for) when not all are."""
    first = table if first is None else first
    if start in UPSTREAM:
        a = pick(first[first['sourcegroup'] == start])
        b = pick(after(a, table))
        return [a, b, pick(after(b, table))]
    if start == 'exp':
        into = pick(first[first['targetgroup'] == 'exp'])
        out = pick(first[first['sourcegroup'] == 'exp'])
        return [pick(after(out, table)), into, out]
    if start == 'prot':
        out = pick(first[first['sourcegroup'] == 'prot'])
        into = pick(first[first['targetgroup'] == 'prot'])
        return [pick(before(into, table)), into, out]
    last = pick(first[first['targetgroup'] == start])
    middle = pick(before(last, table))
    return [pick(before(middle, table)), middle, last]


def choose(table, nedges, largest=True, absolute=False, start=None, boxes=(), first=None):
    """The edges to draw: a path from a starting layer (`start`), the strongest edges of each
    layer ticked (`boxes`, by the layer an edge leaves), or the strongest edges of all layers
    together.  With `first`, the edges of the names searched for, the choice is made among
    these; a path starts with them and goes on through the whole map."""
    pick = lambda edges: strongest(edges, nedges, largest, absolute)
    some = table if first is None else first
    if start:
        parts = path(table, start, pick, first)
    elif boxes:
        parts = [pick(some[some['sourcegroup'] == layer]) for layer in BOXES if layer in boxes]
    else:
        parts = [pick(some)]
    return pd.concat(parts)


# ---------------------------------------------------------------------------------------------
# The drawing
# ---------------------------------------------------------------------------------------------
def drawing(edges, marked=()):
    """Nodes and edges as the page draws them (two JSON texts).  The nodes `marked` (those of
    the names searched for) get a thicker border and a larger label."""
    keys, place = np.unique(np.concatenate((edges['sourcenode'].to_numpy(dtype=str),
                                            edges['targetnode'].to_numpy(dtype=str))), return_inverse=True)
    nodes = pd.DataFrame({'label': [key.split('\t')[0] for key in keys], 'id': range(len(keys)),
                          'group': [key.split('\t')[1] for key in keys]})
    drawn = pd.DataFrame({'value': np.abs(edges['strength'].to_numpy()),
                          'sourcegroup': edges['sourcegroup'].to_numpy(),
                          'targetgroup': edges['targetgroup'].to_numpy(),
                          'from': place[:len(edges)], 'to': place[len(edges):], 'arrows': 'to',
                          'color': np.where(edges['value'].to_numpy() < 0, 'red', 'green')})
    nodes = nodes.to_dict(orient='records')
    marked = set(marked)
    for node, key in zip(nodes, keys):
        if key in marked:
            node.update({'borderWidth': 3, 'font': {'size': 14}})
    return json.dumps(nodes, separators=(',', ':')), drawn.to_json(orient='records')


def rows(edges):
    """The edges drawn as the rows of the table under the drawing, the strongest first."""
    edges = edges.sort_values(by=['absvalue'], ascending=False)
    scores = edges['score'] if 'score' in edges.columns else [None] * len(edges)
    return [{'sourcelayer': LAYERS.get(sourcegroup, sourcegroup), 'source': source,
             'targetlayer': LAYERS.get(targetgroup, targetgroup), 'target': target, 'value': value,
             'score': score}
            for source, target, value, sourcegroup, targetgroup, score
            in zip(edges['source'], edges['target'], edges['value'], edges['sourcegroup'], edges['targetgroup'], scores)]
