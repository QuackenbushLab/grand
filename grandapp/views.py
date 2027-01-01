from django.shortcuts import render, redirect, get_object_or_404
from django.core.exceptions import ObjectDoesNotExist
from django.http import FileResponse, HttpResponse, HttpResponseRedirect, JsonResponse
from django.http import Http404, QueryDict
from django.core.paginator import Paginator
from django.core import serializers
from .models import Cell, Disease, Cancer
from .models import Druglanding, DrugResultUp, DrugResultDown, Params, Tcgasample, Geosample, Genelanding
from .models import Tissue, Gwas, TissueEx, TissueTar, Tissuelanding, Tissuesample, Cancerlanding, Drugsample
from .models import Drugdesc, Breastsample, Cervixsample, Liversample, Ggbmd1sample, Ggbmd2sample, Ggnsample
from .models import Pancreassample, Drugcombsup, Drugcombsdown, Gobp, Cellpage, Celllanding, Cellsample, Gse197sample
from .models import Gobpbygene, Gwascata, Gwascatabygene, Pandaac, Dragonac, Tissueac, Cancerpheno
from .models import Enrichtfs, Enrichgenes, Otterac, Egret, Tissuesampleegret, Tissuesamplethy
from django.core.mail import BadHeaderError
from .forms import GeneForm, DiseaseForm, NetForm, BabelForm, TarForm, ClueForm, DocumentForm, CompForm, DiffTarForm
from . import compounds, genenames, lungsets, netcache, neighbourhood, networks, priors, profiles, results, signatures, uploads, usage, identifiers, targeting
from django.conf import settings
from django.db import transaction
import collections
import csv
import functools
import hashlib
import re
import json
import os
import tempfile
import urllib.parse
import time
from django.core import serializers

# To expand queryset
from itertools import chain

# file upload
from django.urls import reverse
from django.views.decorators.http import require_safe
from django.template import RequestContext

# for enrich disease
import pandas as pd
import scipy.stats as stats
import numpy as  np
import requests
from statsmodels.stats import multitest # for fdr correction

# to fetch single-sample network
from io import StringIO, BytesIO # python3; python2: BytesIO 
import boto3
from botocore import UNSIGNED
from botocore.config import Config

# for enrich drug
import scipy as sp # for sparse matrices
import scipy.sparse
import sys # for arguments
from sklearn.metrics.pairwise import cosine_similarity
from scipy.sparse.linalg import inv
import statsmodels
import math

# for gene conversion
import mygene
import networkx as nx #for network analysis
mg = mygene.MyGeneInfo()

# the CCLE map
from . import cclemap
# a visitor's own compound in CLUEreg
from . import owncompound

def _set_first_column_name(df, name):
    """Rename the first column of df, whatever its current name."""
    df.columns = [name] + list(df.columns[1:])

def _add_edge_labels(nodes, edges):
    """Add the labels of each edge's source and target nodes (one-element lists, shown on hover)."""
    labels = dict(zip(nodes['id'], nodes['label']))
    edges['sourcelabel'] = pd.Series([[labels[i]] for i in edges['from']], index=edges.index, dtype=object)
    edges['targetlabel'] = pd.Series([[labels[i]] for i in edges['to']], index=edges.index, dtype=object)

# ---------------------------------------------------------------------------------------------
# What the pages that draw a network share: the networks of the database, "Upload your network"
# and "Network comparison"
# ---------------------------------------------------------------------------------------------
COMPARISON_MOTIF = 'tissues/motif/tissues_motif.txt'   # the motif "Network comparison" marks edges with
MOST_EDGES  = 150   # where the "Number of edges" slider ends
MOST_SCORES = 250   # where the sliders of the targeting tab end
MOST_NAMES_CHECKED = 2000   # the most names the Validate button of a form looks up at once
NO_UPLOAD   = 'There is no network to work on yet: please upload one in the first tab.'
NO_EDGES    = 'No edge is left to draw with this selection.'

def _gone():
    kept = ' (uploads are kept for %d days)' % settings.GRAND_UPLOAD_DAYS if settings.GRAND_UPLOAD_DAYS else ''
    return 'This uploaded network is not on the server any more%s. Please upload it again.' % kept

def _formProblem(form):
    """What a form that cannot be used got wrong, in a sentence for the visitor."""
    wrong = ['%s: %s' % (field, ' '.join(str(error) for error in errors)) for field, errors in form.errors.items()]
    return 'The form could not be read (%s). Please set its options again and submit.' % ('; '.join(wrong) or 'the number of edges is missing')

def _usable(form):
    """Whether a network form came in complete.  The number of edges is optional to the form, and the
    table that records the options of each drawing needs it."""
    return form.is_valid() and form.cleaned_data.get('nedges') is not None

def _count(posted, most, usual=100):
    """A number of edges or of scores as a form sent it, kept between 1 and the end of its slider."""
    try:
        return max(1, min(int(posted), most))
    except (TypeError, ValueError):
        return usual

def _mirna(slug):
    """Whether the regulators of the network a page is about are miRNAs, going by the page's id."""
    parts = slug.split('_')
    return parts[-1] == 'PUMA' or slug == 'mirnadragon' or (len(parts) > 2 and parts[2] == 'bonobo')

def _placeholderNetwork(mirna=False):
    """The two-node drawing a page shows before a network is asked for (nodes and edges as JSON)."""
    regulator, group = ('miRNA', 'mir') if mirna else ('TF', 'tf')
    nodes = pd.DataFrame({'label': [regulator, 'Gene'], 'id': [0, 1], 'group': [group, 'exp']})
    edges = pd.DataFrame({'value': [0.5], 'sourcelabel': [regulator], 'targetlabel': ['gene'], 'from': [0], 'to': [1],
                          'arrows': ['to'], 'dispval': [1]})
    return nodes.to_json(orient='records'), edges.to_json(orient='records')

def _placeholderScores(regulator='TF'):
    """The one-row tables a page shows before targeting scores are asked for (regulators and genes as JSON)."""
    tfs   = pd.DataFrame({'TF': [regulator], 'tar': [1]})
    genes = pd.DataFrame({'index': ['Gene'], 'tar': [1]})
    return tfs.to_json(orient='records'), genes.to_json(orient='records')

def _extremeEdges(df, nedges, topbottom, absval):
    """The `nedges` edges of a network with the largest weights, or with the smallest when topbottom
    is 'Smallest'; by absolute weight when absval is 'on'.  df has regulators in the rows and genes
    in the columns; the answer lists source, target and value, smallest first, without the edges
    that have no weight.  Edges of equal weight are taken in the order of the table.

    Works on the numbers themselves: listing and sorting every edge of a network of 600 regulators
    by 30,000 genes takes seconds, finding the 100 extreme ones takes a fraction of one."""
    values = df.to_numpy(dtype='float64')
    flat   = values.ravel()
    keys   = np.abs(flat) if absval == 'on' else flat
    known  = np.flatnonzero(~np.isnan(keys))
    keys   = keys[known]
    if nedges < keys.size and topbottom == 'Smallest':
        limit  = np.partition(keys, nedges - 1)[nedges - 1]
        under  = np.flatnonzero(keys < limit)
        equal  = np.flatnonzero(keys == limit)
        chosen = np.sort(np.concatenate((under, equal[:nedges - under.size])))
    elif nedges < keys.size:
        limit  = np.partition(keys, keys.size - nedges)[keys.size - nedges]
        over   = np.flatnonzero(keys > limit)
        equal  = np.flatnonzero(keys == limit)
        chosen = np.sort(np.concatenate((over, equal[equal.size - (nedges - over.size):])))
    else:
        chosen = np.arange(keys.size)
    chosen = chosen[np.argsort(keys[chosen], kind='stable')]
    rows, columns = np.divmod(known[chosen], max(values.shape[1], 1))
    return pd.DataFrame({'source': df.index.to_numpy()[rows], 'target': df.columns.to_numpy()[columns],
                         'value': flat[known[chosen]]})

def _hoverTitles(labels, regulators):
    """What a node shows on hover: its name and, when the databases have them, its GO terms and GWAS
    traits.  The first `regulators` labels are regulators, the others genes."""
    def terms(model):
        found = {}
        for gene, termlist in model.objects.filter(gene__in=set(labels)).values_list('gene', 'termlist'):
            found.setdefault(gene, []).append(termlist)
        return {gene: lists[0] for gene, lists in found.items() if len(lists) == 1}
    go, gwas = terms(Gobpbygene), terms(Gwascatabygene)
    titles = []
    for i, label in enumerate(labels):
        title = ('Regulator name: ' if i < regulators else 'Gene name: ') + label
        if label in go:
            title += '\nGO terms:' + go[label]
        if label in gwas:
            title += '\nGWAS traits:' + gwas[label]
        titles.append(title)
    return titles

def _drawing(df, nedges, topbottom, absval, brd, dt, sizes=None, motif=None, regulators='tf'):
    """Nodes and edges as vis-network draws them, for the edges of a network picked by the options
    of the "Network" tab.  sizes: what the nodes are sized by, when they are: the targeting scores
    of all regulators and of all genes (dt 'dtt'), or the mean expression of each gene and that of
    all genes together (dt 'dee').  motif: the edges a motif supports (a netcache.Support), to mark
    them.  (None, None) when the selection leaves no edge."""
    edges = _extremeEdges(df, nedges, topbottom, absval)
    if edges.empty:
        return None, None
    if motif is not None:
        # The motif is looked up for the edges drawn, not for every edge of the network.  vis-network
        # draws a dashed line for every value of `dashes` but false itself: an edge without support
        # gets false, not 0, which drew all the edges of a comparison dashed.
        edges['dashes'] = pd.Series(motif.values(edges['source'], edges['target']), index=edges.index).astype(object).fillna(False)
    if absval == 'on':
        edges['sigval'] = edges['value']
        edges['value']  = np.abs(edges['value'])
    b1, c1 = np.unique(edges.source, return_inverse=True)
    b2, c2 = np.unique(edges.target, return_inverse=True)
    nodes = pd.DataFrame(data=np.concatenate((b1, b2)))
    nodes['id'] = list(range(0, len(b1) + len(b2)))
    nodes.columns = ['label', 'id']
    nodes['group'] = [regulators] * len(b1) + ['exp'] * len(b2)
    if dt == 'dee':
        expression, everywhere = sizes
        nodes['value'] = everywhere         # for the nodes the expression table does not name
        known1 = np.intersect1d(b1, expression.index)
        known2 = np.intersect1d(b2, expression.index)
        named  = np.isin(nodes['label'], np.concatenate((known1, known2)))
        nodes.loc[named, 'value'] = np.concatenate((expression[known1], expression[known2]))
    if dt == 'dtt':
        tftar, genetar = sizes
        tff = (tftar[b1] - np.min(tftar[b1])) / (np.max(tftar[b1]) - np.min(tftar[b1]))
        gff = (genetar[b2] - np.min(genetar[b2])) / (np.max(genetar[b2]) - np.min(genetar[b2]))
        nodes['value'] = np.concatenate((tff * 100, gff * 100))
    edges['from']  = c1
    edges['to']    = len(b1) + c2
    edges['color'] = 'green'
    if absval == 'on':
        edges.loc[(edges.sigval < 0).to_numpy(), 'color'] = 'red'
        edges['dispval'] = edges['sigval']
    elif absval == False:
        edges.loc[(edges.value < 0).to_numpy(), 'color'] = 'red'
        edges['dispval'] = edges['value']
    if brd == False:
        edges['dispval'] = 1
        edges['title']   = 1
        del edges['value']
    elif brd == 'on': # brd is weighted edges
        edges.value    = np.abs(edges.value)
        edges['title'] = edges['dispval']
    if dt == 'bc':
        # scale nodes by centrality
        nodes = buildNxGraph(nodes, edges, brd)
    edges['arrows'] = 'to'
    del edges['source']
    del edges['target']
    # convert genes
    if nodes['label'].iloc[-1][0:4] == 'ENSG':
        nodes['label'] = geneSymbols(nodes['label'])
    nodes['title'] = _hoverTitles(list(nodes['label']), len(b1))
    _add_edge_labels(nodes, edges)
    return nodes, edges

def _askSymbols(names):
    """What mygene.info gives as the symbol of each name, an Ensembl id or a symbol itself: None
    where it has none, and the first one where it has several."""
    found = mg.querymany(names, scopes=["ensemblgene", "symbol"], fields='symbol', species='human', as_dataframe=True, returnall=True)['out']
    found = found[~found.index.duplicated(keep='first')]
    symbols = found['symbol'].to_dict() if 'symbol' in found.columns else {}
    return [symbols[name] if isinstance(symbols.get(name), str) else None for name in names]

def geneSymbols(labels):
    """The names of the nodes of a drawing, or of the genes of a list of scores, with the symbol of
    each one mygene.info has a symbol for.  The server keeps the answers (genenames.py), and asks
    mygene.info only for the names it has none for yet.  While mygene.info cannot be reached, a
    name without an answer on the server stays as the network spells it."""
    labels = [str(label) for label in labels]
    try:
        symbols = genenames.symbols(labels, _askSymbols)
    except Exception as problem:                 # a drawing must not fail because mygene.info is down
        print('GRAND: could not ask mygene.info for gene symbols: ' + str(problem)[:300], file=sys.stderr)
        symbols = genenames.kept(labels)
    return [symbol or label for label, symbol in zip(labels, symbols)]

def _sendto(tftarscore, genetarscore):
    """The names the "TFs" and "CLUEreg" buttons of a targeting page hand to the enrichment analysis
    and to CLUEreg.  They travel in the page that shows the scores, one name per line, so each
    visitor sends the lists of the page in front of them."""
    def names(scores):
        return '\n'.join(str(name) for name in scores.iloc[:, 0].values)
    return {'tfs':       names(tftarscore),
            'genesup':   names(genetarscore[genetarscore['tar'] > 0]),
            'genesdown': names(genetarscore[genetarscore['tar'] < 0]),
            'tfsup':     names(tftarscore[tftarscore['tar'] > 0]),
            'tfsdown':   names(tftarscore[tftarscore['tar'] < 0])}

def _sent(request, field):
    """A list of names a "send to" button posted, as the form it fills in expects it."""
    return '\n'.join(line.strip() for line in request.POST.get(field, '').splitlines() if line.strip())

def _ownnetPage(slug, **shown):
    """What ownnet.html needs, as on a page where nothing has been asked for yet; `shown` is what a
    request worked out."""
    nodes, edges = _placeholderNetwork()
    tftarscore, genetarscore = _placeholderScores()
    page = {'netform': NetForm({'dt':'no','topbottom':'Largest','nedges':100,'tfgenesel':'nosel'}),
            'tarform': TarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100,'tfgeneseltar':'nosel','tfseltar':'nosel'}),
            'clueform': ClueForm({'tfgeneselclue':'by gene'}), 'docform': DocumentForm(),
            'nodes': nodes, 'edges': edges, 'tftarscore': tftarscore, 'genetarscore': genetarscore,
            'slug': slug, 'document': uploads.find(slug), 'activetab': 'uptab', 'tfgeneseltar': 'nosel',
            'found': '', 'ngenesfound': 0, 'ngwas': 0, 'problem': '', 'sendto': {},
            'upload_days': settings.GRAND_UPLOAD_DAYS}
    page.update(shown)
    return page

def _networkPage(slug, where, **shown):
    """What networksagg.html needs, as on a page where nothing has been asked for yet; `where` is
    what mapObjectkey says of the network and `shown` is what a request worked out."""
    object_key, ssagg, categorynet, regnetdisp, backpage, attr1, attr2, attr3, attr4, attr11, attr12, attr13, attr14, mid, fid = where
    regulator = 'miRNA' if _mirna(slug) else 'TF'
    nodes, edges = _placeholderNetwork(mirna=_mirna(slug))
    tftarscore, genetarscore = _placeholderScores(regulator)
    bysex = lungsets.ofPage(slug) or {}
    page = {'netform': NetForm({'dt':'no','topbottom':'Largest','nedges':100,'tfgenesel':'nosel'}),
            'tarform': TarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100,'tfgeneseltar':'nosel','tfseltar':'nosel'}),
            'clueform': ClueForm({'tfgeneselclue':'by gene'}),
            'nodes': nodes, 'edges': edges, 'tftarscore': tftarscore, 'genetarscore': genetarscore,
            'slug': slug, 'regulator': regulator, 'regulatorplural': regulator + 's',
            'activetab': '', 'tfgeneseltar': 'nosel',
            'found': '', 'ngenesfound': 0, 'ngwas': 0, 'problem': '', 'sendto': {},
            'ssagg': ssagg, 'categorynet': categorynet, 'regnetdisp': regnetdisp, 'backpage': backpage,
            'attr1': attr1, 'attr2': attr2, 'attr3': attr3, 'attr4': attr4,
            'attr11': attr11, 'attr12': attr12, 'attr13': attr13, 'attr14': attr14,
            'firstgene': bysex.get('firstgene', ''), 'network': networks.ofPage(slug)}
    page.update(shown)
    if motifKey(slug, where) is None:       # nothing to mark prior edges with
        page['netform'].fields['edgetargeting'].widget.attrs['disabled'] = 'disabled'
    return page

def _netcompPage(slug, **shown):
    """What netcomp.html needs, as on a page where nothing has been asked for yet; `shown` is what a
    request worked out."""
    nodes, edges = _placeholderNetwork()
    tftarscore, genetarscore = _placeholderScores()
    page = {'netform': CompForm({'dt':'no','topbottom':'Largest','nedges':100,'tfgenesel':'nosel'}),
            'tarform': DiffTarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100,'tfgeneseltar':'nosel','tfseltar':'nosel'}),
            'clueform': ClueForm({'tfgeneselclue':'by gene'}),
            'nodes': nodes, 'edges': edges, 'tftarscore': tftarscore, 'genetarscore': genetarscore,
            'slug': slug, 'activetab': '', 'tfgeneseltar': 'nosel',
            'found': '', 'ngenesfound': 0, 'ngwas': 0, 'problem': '', 'sendto': {}}
    page.update(shown)
    return page

def comparedNetwork(name, cancerFirst=False, withKey=False):
    """An aggregate network of the comparison lists, by the name the lists give it: a tissue's
    (Liver) or a cancer's (LIHC).  It is looked up among the tissues first, or among the cancers
    first, the way each list of the form is ordered.  With `withKey`, the object key it was read
    from comes with it, which says which networks it is one of."""
    keys = ['tissues/networks/' + name + '.csv', 'cancer/aggnets/networks/panda_' + name + '.csv']
    try:
        key = keys[cancerFirst]
        df = fetchNetwork(key, keep=True)
    except Exception:
        key = keys[not cancerFirst]
        df = fetchNetwork(key, keep=True)
    return (df, key) if withKey else df

def _comparedNetworks(first, second, apart=False):
    """The second aggregate network minus the first, on the genes both have; with `apart`, the two
    networks and their object keys as well, for the plot that measures each against its own kind."""
    df1, key1 = comparedNetwork(first, withKey=True)
    df2, key2 = comparedNetwork(second, cancerFirst=True, withKey=True)
    intergenes = np.intersect1d(df1.columns, df2.columns)
    difference = df2[intergenes] - df1[intergenes]
    return (difference, df1, key1, df2, key2) if apart else difference

def motifEdges(object_key):
    """The edges a motif file gives a value above zero, as a netcache.Support, which says for the
    edges of a drawing which ones the motif supports.  The server keeps them, as it keeps the
    networks (netcache.py), and asks the bucket each time whether its file is still the one they
    were read from."""
    client, bucket = bucketOf(object_key)
    version = netcache.version(client.head_object(Bucket=bucket, Key=object_key))
    motif   = netcache.readSupport(object_key, version)
    if motif is None:
        edges = fetchNetwork(object_key, how='motif')
        motif = netcache.Support.of(edges[edges['value'] > 0])
        netcache.writeSupport(object_key, version, motif)
    return motif

NO_MOTIF = 'No motif is on record for this network, so no edge is marked as a prior edge.'

def motifKey(slug, where):
    """The motif file of a network page; None for a network without a motif on record, which
    mapObjectkey shows by answering with the network's own file."""
    key = mapObjectkey(slug, modality='motif', sex=where[6])[0]
    return None if key == where[0] else key

# The expression table of the DRAGON miRNA network is the only one with a cell line in each row and
# a gene or a miRNA in each column.  Read as the others are, with a gene in each row, it gave a
# mean for each cell line, no node was found in it, and every node was drawn at one size.
CELL_LINES_IN_ROWS = 'cells/expression/merged_gene_mirna.csv'

def pageExpression(slug, regulators=()):
    """What the nodes of a network page are sized by under "expression": the mean expression of
    each gene in the table mapObjectkey names for the page, and the mean of the whole table.  For
    the networks made for one sex, the samples of that sex.

    The table of the DRAGON miRNA network holds two measures: its genes are log2(TPM + 1), and
    its miRNAs, the `regulators` of the network, are levels that are not on a log scale, the
    largest mean 10,000 times the smallest.  Sized by such means, a drawing has one or two large
    nodes and every other node as small as the smallest.  A miRNA is therefore sized by
    log2(mean + 1): for the size of a node only, the table and the network are as they are."""
    where   = mapObjectkey(slug, modality='expression')
    if where[0] == CELL_LINES_IN_ROWS:
        means  = expressionMeans(where[0], samplesInRows=True)[0].copy()
        mirnas = means.index.isin([str(name) for name in regulators])
        means[mirnas] = np.log2(means[mirnas].clip(lower=0) + 1)
        return means, float(means.mean())
    samples = where[13] if where[6] == 'MALE' else where[14] if where[6] == 'FEMALE' else []
    return expressionMeans(where[0], samples)

def expressionMeans(object_key, samples=(), samplesInRows=False):
    """The mean of each row of an expression table of the bucket and the mean of all its values,
    over the columns numbered in `samples` when some are.  samplesInRows: the table has a sample in
    each row and a gene in each column, and the means are those of its columns.  The server keeps
    both once worked out, as it keeps the networks (netcache.py): reading a table of 30,000 genes by
    hundreds of samples for two hundred numbers took most of the time of such a drawing."""
    client, bucket = bucketOf(object_key)
    version = netcache.version(client.head_object(Bucket=bucket, Key=object_key))
    part    = 'all' if len(samples) == 0 else hashlib.sha1(np.asarray(samples, dtype='int64').tobytes()).hexdigest()[:12]
    if samplesInRows:
        part = 'columns'        # not 'all': a server may hold the means of the rows of this very file
    means   = netcache.readMeans(object_key, part, version)
    if means is None:
        table = fetchNetwork(object_key, sexind=[] if samplesInRows else samples)
        # A table may leave values out: the genes of the Y chromosome have none for the women of the
        # lung networks built by sex.  Such a gene has a mean of zero, and the mean of the table
        # is that of the values it has.
        rows  = table.mean(axis=0 if samplesInRows else 1).fillna(0.0)
        means = pd.Series(rows.to_numpy(dtype='float64'), index=pd.Index([str(name) for name in rows.index])), float(np.nanmean(table.to_numpy(dtype='float64')))
        netcache.writeMeans(object_key, part, version, *means)
    return means

# For monitoring in Aviator
def aviator_api(request):
    if "input" in request.GET:
        return HttpResponse(sum(int(e) for e in request.GET["input"]), content_type="text/plain")
    return HttpResponse()

_databaseAliases = {}

def databaseAliases(path,names):
    """Other names for the names a database uses, so that a query may give the current symbol of a
    gene the database still lists under an older one: THAP12 for CLUEreg's PRKRIR, BMAL1 for ARNTL.

    Asked of mygene.info for the names in path, and inverted. Left out: a name the database itself
    uses, one that two of its names both claim, and one that is the current symbol of a different
    gene, which would quietly answer a query about that gene with this one. Kept in the worker and
    in <path>.aliases.json, so only the first query after the database changes waits for it. An
    empty map if mygene.info cannot be reached, and then it is asked again on the next query."""
    stat = os.stat(path)
    if _databaseAliases.get(path, (None,))[0] == stat.st_mtime_ns:
        return _databaseAliases[path][1]
    cache = path + '.aliases.json'
    try:
        with open(cache) as f:
            saved = json.load(f)
        if saved['size'] == stat.st_size and saved['mtime_ns'] == stat.st_mtime_ns:
            _databaseAliases[path] = (stat.st_mtime_ns, saved['aliases'])
            return saved['aliases']
    except (FileNotFoundError, ValueError, KeyError):
        pass
    names = [str(n) for n in names]
    try:
        found = mg.querymany(names, scopes=['symbol','alias'], fields='symbol,alias,entrezgene',
                             species='human', as_dataframe=True, returnall=True, verbose=False)['out']
        found = found[~found.index.duplicated(keep='first')]
        aliases, gene = {}, {}
        own = set(names)
        for name in names:
            if name not in found.index:
                continue
            row  = found.loc[name]
            gene[name] = row['entrezgene'] if 'entrezgene' in found.columns else None
            other = []
            for field in ('symbol', 'alias'):
                if field not in found.columns:
                    continue
                v = row[field]
                other.extend(v if isinstance(v, list) else ([v] if isinstance(v, str) else []))
            for alt in other:
                if alt in own or alt == name:          # the database's own names stay as they are
                    continue
                aliases[alt] = name if aliases.get(alt, name) == name else None
        aliases = {alt: name for alt, name in aliases.items() if name is not None}
        # Drop any that another gene goes by today, unless that gene is this one under a new name.
        if aliases:
            symbols = mg.querymany(list(aliases), scopes='symbol', fields='entrezgene', species='human',
                                   as_dataframe=True, returnall=True, verbose=False)['out']
            symbols = symbols[~symbols.index.duplicated(keep='first')]
            taken   = symbols['entrezgene'] if 'entrezgene' in symbols.columns else None
            if taken is not None:
                aliases = {alt: name for alt, name in aliases.items()
                           if alt not in taken.index or pd.isna(taken[alt]) or taken[alt] == gene.get(name)}
    except Exception as e:                       # a query must not fail because mygene.info is down
        print('GRAND: could not ask mygene.info for the names in ' + path + ': ' + str(e), file=sys.stderr)
        return {}
    _databaseAliases[path] = (stat.st_mtime_ns, aliases)
    try:
        tmp = cache + '.tmp'
        with open(tmp, 'w') as f:
            json.dump({'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns, 'aliases': aliases}, f)
        os.replace(tmp, cache)
    except OSError as e:
        print('GRAND: could not write ' + cache + ': ' + str(e), file=sys.stderr)
    print('GRAND: %d other names for the %d names in %s' % (len(aliases), len(names), path))
    return aliases

def askMygene(names, how):
    """What mygene.info has for each name: the symbols of the gene, or its Ensembl gene ids, the best
    fitting one first.  The name may be written in any of the formats identifiers.SCOPES lists."""
    field = 'ensembl.gene' if how == 'ens' else 'symbol'
    found = mg.querymany(names, scopes=identifiers.SCOPES, fields=field, species='human', verbose=False)
    answers = {}
    for hit in found:
        if hit.get('notfound'):
            continue
        if how == 'ens':
            ensembl = hit.get('ensembl') or {}
            values  = [part.get('gene') for part in (ensembl if isinstance(ensembl, list) else [ensembl])]
        else:
            values  = [hit.get('symbol')]
        answers.setdefault(hit['query'], []).extend(value for value in values if value)
    return answers


def convertNames(names, how='sym', known=None, aliases=None):
    """A visitor's list as the database spells it, with what was made of each name: an
    identifiers.Conversion.  The names may be symbols of today or of years ago, Ensembl ids,
    transcripts, proteins, Entrez or HGNC numbers, UniProt accessions, RefSeq numbers, probes, or
    the dates a spreadsheet made of a gene name."""
    return identifiers.convert(names, how=how, known=known or (), aliases=aliases, ask=askMygene)


def convertGenelist(geneform,how='sym',mod='notfound',known=None,aliases=None):
    """The submitted names as the databases spell them (identifiers.py through mygene.info).

    known: the names a database uses.  A name already among them is kept as it is typed, so a
    database that still has a symbol mygene.info has since renamed (PRKRIR, now THAP12) keeps
    matching, and a gene mygene.info gives several Ensembl IDs for is given the one that database
    holds instead of being dropped.
    aliases: from databaseAliases, other names for those names, so that the query may also give
    the current symbol of a gene the database lists under an older one."""
    if len(geneform) == 0:
        return geneform
    return np.array(convertNames(geneform, how=how, known=known, aliases=aliases).converted)


# What the two tools call their lists, for the Validate button.
CHECKED = {'cluereg-gene': 'genes', 'cluereg-tf': 'transcription factors', 'enrichment': 'transcription factors'}


def checkNames(request):
    """What the Validate button of CLUEreg and of the enrichment analysis answers: how many of the
    names of a list the database holds, which were read under another name, and which are not in it.
    Nothing is kept and nothing is counted: it is the same conversion the query itself does."""
    if request.method != 'POST':
        return JsonResponse({'told': 'Send the names in a POST request.'}, status=405)
    which = request.POST.get('list', 'enrichment')
    names = [name for name in re.split(r'[\s,;]+', request.POST.get('names', '')) if name]
    if which not in CHECKED:
        return JsonResponse({'told': 'Unknown list.'}, status=400)
    if not names:
        return JsonResponse({'told': 'The list is empty.', 'names': [], 'found': 0, 'submitted': 0})
    if len(names) > MOST_NAMES_CHECKED:
        return JsonResponse({'told': 'At most %d names can be checked at a time.' % MOST_NAMES_CHECKED}, status=400)
    try:
        if which == 'enrichment':
            known   = enrichmentTfNames()
            found   = convertNames(names, known=known, aliases=databaseAliases(ENRICHMENT_TFS, known))
        else:
            gene    = 1 if which == 'cluereg-gene' else 0
            known   = clueregNames(gene)
            aliases = databaseAliases('src/cluereg/data/tfNames.csv', known) if gene == 0 else None
            found   = convertNames(names, how='ens' if gene else 'sym', known=known, aliases=aliases)
    except Exception as problem:            # mygene.info is asked about every name the database does not list
        print('GRAND: could not check names: ' + str(problem)[:300], file=sys.stderr)
        return JsonResponse({'told': 'The names could not be looked up at mygene.info just now. The query itself '
                                     'will try again.'}, status=503)
    return JsonResponse({'told': found.told(), 'submitted': len(found.names), 'found': len(found.converted),
                         'names': [name.told() for name in found.names]})


def home(request):
    return render(request, 'home.html')

def help(request):
    pandaac = Pandaac.objects.all()
    data = serializers.serialize("json", pandaac)
    dragonac = Dragonac.objects.all()
    datadrag = serializers.serialize("json", dragonac)
    return render(request, 'help.html',{'data':data,'datadrag':datadrag})

def download(request):
    return render(request, 'download.html')

def downloads(request):
    return render(request, 'downloads.html')

@functools.lru_cache(maxsize=1)
def _priorUse():
    """{prior: {source of the data: number of networks}}: what was built from each prior.  The database changes only with a
    new version of the site, so each server process counts once."""
    use = collections.defaultdict(collections.Counter)
    for network in networks.everything():
        for address in (network.motif_file, network.ppi_file):
            if address:
                use[priors.prior(address)][network.data] += 1
    for field in ('motif', 'ppi'):
        for address in Druglanding.objects.values_list(field, flat=True):
            use[priors.prior(address)]['Connectivity Map'] += 1         # small molecules
    return use

def _named(files):
    """[(name, address)] of the places of a prior, each name once: two folders can have the file under the same name."""
    return list({file.rsplit('/', 1)[1]: priors.address(file) for file in reversed(files)}.items())[::-1]

def priorslist(request):
    """The motif priors and the PPI networks of the database: one entry for each, which opens its earlier versions.  The entry has
    the networks that were built from any of them."""
    def row(record, others=()):
        return {'prior': record, 'files': _named(record.files), 'source': priors.sourceName(record.source), 'anchor': priors.anchor(record),
                'use': [(data, number, one.version if one in others else None) for one in (record, *others) for data, number in _priorUse()[one].most_common()]}
    def entries(records):
        for last, *earlier in (priors.versions(record)[::-1] for record in records if record.version == 1):
            yield [row(last, earlier)] + [row(one) for one in earlier]
    return render(request, 'priors.html', {'motifs': entries(priors.MOTIFS), 'targets': entries(priors.TARGETS), 'ppis': entries(priors.PPIS)})

def cell(request):
    cells = Cell.objects.all()
    cellspage = Cellpage.objects.all()
    data = serializers.serialize("json", cells)
    return render(request, 'cell.html', {'cells': cells,'data':data,'cellspage':cellspage})

def genes(request):
    geneslanding = Genelanding.objects.all()
    return render(request, 'genes.html',{'geneslanding':geneslanding})


# ------------------------------------------------------------- the page of one gene or one regulator

@functools.lru_cache(maxsize=4096)
def askedName(typed, how):
    """What mygene.info makes of one name, kept so that the pages do not ask it twice for the same
    name.  Empty when it cannot be reached or does not know the name."""
    try:
        return tuple(convertNames([typed], how=how).converted)
    except Exception as trouble:                 # a page must not fail because mygene.info is down
        print('GRAND: could not ask mygene.info for ' + typed + ': ' + str(trouble)[:300], file=sys.stderr)
        return ()


def profileName(typed, which):
    """One name as the tables of profiles.py spell it: an Ensembl gene id for a gene, a symbol for a
    regulator.  A name the tables already hold is taken as it is typed; anything else goes to
    mygene.info, which reads symbols of years ago, transcripts, proteins, Entrez, HGNC, UniProt and
    RefSeq numbers, probes and the dates a spreadsheet makes of a gene name.  None when neither knows
    it, or when its gene is not in the networks."""
    known = profiles.everyName(which)
    typed = identifiers.tidy(typed)
    for spelling in (typed, typed.upper()):
        if spelling in known:
            return spelling
    return next((name for name in askedName(typed, 'ens' if which == 'gene' else 'sym') if name in known), None)


def profileCompounds(name, which):
    """The compounds whose signature has this gene or this regulator among the ones they target more,
    and those that target it less, from the database of CLUEreg.  Each is linked to its own page where
    it has one; the compounds LINCS measured without naming keep their BRD- identifier and no link."""
    try:
        matrix, _, databaseNames, drugs = drugDatabase(1 if which == 'gene' else 0)
        found = profiles.compounds(matrix, list(databaseNames[0]), list(drugs['pert_iname']), name)
    except Exception as trouble:                 # the page is worth showing without them
        print('GRAND: no compounds for ' + str(name) + ': ' + str(trouble)[:300], file=sys.stderr)
        return None
    if found is None:
        return None
    hasPage = pageCompounds()
    for side in found.values():
        # the compounds with a page of their own in GRAND come first: those are the ones a visitor is
        # likeliest to know, and every compound leads to its targeting profile
        listed = sorted(side['compounds'], key=lambda one: (one not in hasPage, one.lower()))
        side['compounds'] = [{'name': compound,
                              'page': '/cluereg/compound/%s/' % urllib.parse.quote(compound, safe='')}
                             for compound in listed[:profiles.MOST_COMPOUNDS]]
        side['more'] = max(0, side['count'] - len(side['compounds']))
    return found


def profilePage(request, typed, which):
    """The page of one gene, or of one regulator: where it is targeted most over the tissues and the
    cancers, where its gene is expressed most, which regulators or targets it sits with, and which
    compounds change its targeting."""
    typed = (typed or '').strip()
    name = profileName(typed, which)
    symbol = ensembl = None
    if name is not None and which == 'gene':
        ensembl, symbol = name, geneSymbols([name])[0]
    elif name is not None:
        symbol = name
        ensembl = profileName(name, 'gene')
    page = profiles.profile(name, which, symbol=symbol, ensembl=ensembl,
                            compoundsFound=profileCompounds(name, which) if name else None) \
        if name is not None else {'name': None, 'which': which, 'found': False, 'sets': [],
                                  'built': profiles.built(), 'symbol': None, 'ensembl': None,
                                  'compounds': None}
    profileSymbols(page)
    page['typed'] = typed
    page['alsoRegulator'] = bool(symbol) and which == 'gene' and symbol in profiles.everyName('tf')
    page['alsoGene'] = bool(ensembl) and which == 'tf' and ensembl in profiles.everyName('gene')
    page['charts'] = profileCharts(page)
    return render(request, 'profile.html', page)


def profileSymbols(page):
    """The names in the tables of regulators and of targets: a regulator is named by symbol already,
    while the genes a regulator targets are Ensembl ids, which are shown by symbol and linked by id."""
    for part in page.get('sets', ()):
        names = [partner['name'] for partner in part['partners']]
        shown = geneSymbols(names) if page.get('which') == 'tf' and names else names
        for partner, symbol in zip(part['partners'], shown):
            partner['link'], partner['name'] = partner['name'], symbol


def profileCharts(page):
    """What the charts of the page draw: for each set of networks the targeting of the name, and the
    expression of its gene, the largest first and at most profiles.MOST_DRAWN of them."""
    drawn = []
    for which, title in (('targeting', 'Targeting'), ('expression', 'Expression')):
        for part in page.get('sets', ()):
            rows = part[which][:profiles.MOST_DRAWN]
            if rows:
                drawn.append({'canvas': '%s-%s' % (which, part['family']),
                              'title': '%s in %s' % (title, part['about']),
                              'labels': [row['name'] for row in rows],
                              'values': [row['value'] for row in rows],
                              'pages': [row['page'] for row in rows],
                              'kind': which})
    return drawn


def geneProfile(request, typed):
    return profilePage(request, typed, 'gene')


def tfProfile(request, typed):
    return profilePage(request, typed, 'tf')


def profileSearch(request):
    """Where a visitor looks a gene or a regulator up: the form, and the regulators the networks have."""
    typed = (request.GET.get('name') or '').strip()
    which = 'tf' if request.GET.get('which') == 'tf' else 'gene'
    if typed:
        # the name is quoted whole, so that a name with a slash or a dot in it cannot make another address
        return redirect('/%s/%s/' % ('tf' if which == 'tf' else 'gene', urllib.parse.quote(typed, safe='')))
    return render(request, 'profilesearch.html',
                  {'regulators': sorted(profiles.everyName('tf')), 'built': profiles.built()})


# ------------------------------------------------------------- the targeting profile of one compound

@functools.lru_cache(maxsize=1)
def compoundPlaces():
    """Where each compound of CLUEreg sits in its database, by name and by Broad identifier."""
    return signatures.lookup(drugDatabase(1)[3])


def askedOf(request):
    """The query a visitor came from, if the address names one: its kept names, and where to go back to.

    A result page sends `from`, the number in its own address, and `sense`, which of its two tables the
    compound was in."""
    came = (request.GET.get('from') or '').strip()
    if not came.isdigit():
        return '', None
    kept = Params.objects.filter(query=int(came)).values_list('asked', flat=True).first()
    sense = 'similar' if request.GET.get('sense') == 'similar' else 'reverse'
    return (kept or ''), '/drugresult/%s/%s/' % (came, sense)


def compoundProfile(request, typed, asFile=False):
    """The page of one compound of CLUEreg: the genes and the TFs whose targeting it raises, and those
    whose targeting it lowers, which is what a query of CLUEreg is compared with."""
    at = signatures.place(compoundPlaces(), typed)
    if at is None:
        return render(request, 'compound.html', {'typed': typed, 'found': False, 'cluereg': CLUEREG}, status=404)
    geneMatrix, _, geneNames, drugs = drugDatabase(1)
    tfMatrix, _, tfNames, _ = drugDatabase(0)
    genesHigh, genesLow = signatures.profile(geneMatrix, geneNames.iloc[:, 0], at, half=GENE_NAMES)
    tfsHigh, tfsLow = signatures.profile(tfMatrix, tfNames.iloc[:, 0], at, half=TF_NAMES)
    shown = geneSymbols(genesHigh + genesLow)
    named = dict(zip(genesHigh + genesLow, shown))
    def genes(listed):
        return [{'name': name, 'shown': named.get(name, name)} for name in listed]
    def regulators(listed):
        return [{'name': name, 'shown': name} for name in listed]
    row = drugs.iloc[at]
    name = str(row.iloc[0])
    if asFile:
        parts = (('gene', [(one['name'], one['shown']) for one in genes(genesHigh)],
                  [(one['name'], one['shown']) for one in genes(genesLow)]),
                 ('tf', [(name_, name_) for name_ in tfsHigh], [(name_, name_) for name_ in tfsLow]))
        answer = HttpResponse(signatures.asFile(name, parts), content_type='text/csv')
        answer['Content-Disposition'] = ('attachment; filename="%s_cluereg_profile.csv"'
                                        % re.sub(r'[^A-Za-z0-9._-]+', '_', name))
        return answer
    facts = compoundFacts(drugs, at, name)
    # The names of the query the visitor came from are marked in the profile: that overlap is what the
    # result table scored.
    kept, back = askedOf(request)
    geneUp, geneDown = signatures.marks(kept, 'gene')
    tfUp, tfDown = signatures.marks(kept, 'tf')
    lists, from_, opposite = {}, {}, 0
    for key, listed, up, down in (('genesHigh', genes(genesHigh), geneUp, geneDown),
                                  ('genesLow', genes(genesLow), geneUp, geneDown),
                                  ('tfsHigh', regulators(tfsHigh), tfUp, tfDown),
                                  ('tfsLow', regulators(tfsLow), tfUp, tfDown)):
        lists[key], from_[key], theOtherWay = signatures.mark(listed, up, down, high=key.endswith('High'))
        opposite += theOtherWay
    # The chart of the page: the four lists as bars, with the names of the query marked off in them.
    order = (('genesHigh', 'Genes, high-targeted'), ('genesLow', 'Genes, low-targeted'),
             ('tfsHigh', 'TFs, high-targeted'), ('tfsLow', 'TFs, low-targeted'))
    chart = {'labels': [title for key, title in order],
             'mine': [from_[key] for key, title in order] if back and sum(from_.values()) else None,
             'rest': [len(lists[key]) - (from_[key] if back else 0) for key, title in order]}
    return render(request, 'compound.html', dict(lists, chart=chart, **{
        'found': True, 'typed': typed, 'name': name, 'shown': name[0].upper() + name[1:],
        'page': '/drugs/%s_drug/' % name if name in pageCompounds() else None,
        'facts': facts, 'profiles': _said(row, 'n_profiles'), 'cells': _said(row, 'n_cell_lines'),
        'cluereg': CLUEREG, 'back': back, 'fromQuery': from_, 'marked': sum(from_.values()),
        'opposite': opposite, 'same': sum(from_.values()) - opposite,
        'overlap': 2 * opposite - sum(from_.values())}))


def _said(row, column):
    """A count of the compound table as a page says it, or None where CLUE has none."""
    value = compounds.shown(row[column] if column in row.index else None)
    return value.split('.')[0] if value else None


def compoundProfileFile(request, typed):
    return compoundProfile(request, typed, asFile=True)


def compoundSearch(request):
    """Where a visitor looks a compound up by name or by Broad identifier."""
    typed = (request.GET.get('name') or '').strip()
    if typed:
        return redirect('/cluereg/compound/%s/' % urllib.parse.quote(typed, safe=''))
    return redirect('/cluereg/')


def pathways(request):
    gobp = Gobp.objects.all()
    return render(request, 'pathways.html',{'gobp':gobp})

def gwascatalog(request):
    return render(request, 'gwas.html')

def networksagg(request,slug):
    where = mapObjectkey(slug)
    if request.method != 'POST':
        return render(request, 'networksagg.html', _networkPage(slug, where))
    form = NetForm(request.POST, auto_id=True)
    page = {'netform': form}
    if not _usable(form):
        page['problem'] = _formProblem(form)
    else:
        nedges     = _count(request.POST.get('nedges'), MOST_EDGES)
        topbottom  = request.POST['topbottom']
        dt         = request.POST.get('dt', False)
        brd        = request.POST.get('brd', False)
        absval     = request.POST.get('absval', False)
        tfgenesel  = request.POST.get('tfgenesel', False)
        geneform   = request.POST.get('geneform', False)
        tfform     = request.POST.get('tfform', False)
        goform     = request.POST.get('goform', False)
        gwasform   = request.POST.get('gwasform', False)
        edgetargeting = request.POST.get('edgetargeting', False)
        df = fetchNetwork(where[0], keep=True)
        sizes = None
        if dt=='dtt':
            sizes = (df.sum(axis=1), df.sum(axis=0))
        elif dt=='dee':
            sizes = pageExpression(slug, df.index)
        df,found,ngwas,ngenesfound=selectgenes(df,tfgenesel,geneform,tfform,goform,gwasform,radius=neighbourhood.asked(request.POST.get('radius')))
        motif = None
        if edgetargeting == 'on':
            motif_key = motifKey(slug, where)
            if motif_key is None:
                page['problem'] = NO_MOTIF
            else:
                motif = motifEdges(motif_key)
        nodes, edges = _drawing(df, nedges, topbottom, absval, brd, dt, sizes=sizes, motif=motif,
                                regulators='mir' if _mirna(slug) else 'tf')
        if nodes is None:
            page['problem'] = NO_EDGES
        else:
            page.update(nodes=nodes.to_json(orient='records'), edges=edges.to_json(orient='records'))
        page.update(tfgeneseltar=tfgenesel, found=found, ngenesfound=ngenesfound, ngwas=ngwas)
        form.save()
    return render(request, 'networksagg.html', _networkPage(slug, where, **page))

def netcomp(request,slug):
    if request.method != 'POST':
        return render(request, 'netcomp.html', _netcompPage(slug))
    form = CompForm(request.POST, auto_id=True)
    page = {'netform': form}
    if not _usable(form):
        page['problem'] = _formProblem(form)
    else:
        nedges     = _count(request.POST.get('nedges'), MOST_EDGES)
        topbottom  = request.POST['topbottom']
        dt         = request.POST.get('dt', False)
        brd        = request.POST.get('brd', False)
        absval     = request.POST.get('absval', False)
        tfgenesel  = request.POST.get('tfgenesel', False)
        geneform   = request.POST.get('geneform', False)
        tfform     = request.POST.get('tfform', False)
        goform     = request.POST.get('goform', False)
        gwasform   = request.POST.get('gwasform', False)
        comp1      = request.POST.get('comp1', False)
        comp2      = request.POST.get('comp2', False)
        edgetargeting = request.POST.get('edgetargeting', False)
        # compute differential network
        df = _comparedNetworks(comp1, comp2)
        sizes = (df.sum(axis=1), df.sum(axis=0)) if dt=='dtt' else None
        df,found,ngwas,ngenesfound=selectgenes(df,tfgenesel,geneform,tfform,goform,gwasform,radius=neighbourhood.asked(request.POST.get('radius')))
        # The edges a motif supports are looked up for the edges drawn, not for every edge of the network.
        motif = motifEdges(COMPARISON_MOTIF) if edgetargeting == 'on' else None
        # miRNA networks
        regulators = 'mir' if (slug.split('_')[-1] == 'PUMA') | (slug == 'mirnadragon') else 'tf'
        nodes, edges = _drawing(df, nedges, topbottom, absval, brd, dt, sizes=sizes, motif=motif, regulators=regulators)
        if nodes is None:
            page['problem'] = NO_EDGES
        else:
            page.update(nodes=nodes.to_json(orient='records'), edges=edges.to_json(orient='records'))
        page.update(tfgeneseltar=tfgenesel, found=found, ngenesfound=ngenesfound, ngwas=ngwas)
        form.save()
    return render(request, 'netcomp.html', _netcompPage(slug, **page))

def upload(request):
    if request.method != 'POST':
        # The upload form lives on the "Upload your network" page.
        return redirect('/ownnet/1/')
    docform = DocumentForm(request.POST, request.FILES)
    if docform.is_valid():
        sent = request.FILES['docfile']
        try:
            record = uploads.keep(uploads.parse(sent.file, sent.size), sent.name)
        except uploads.BadNetwork as problem:
            docform.add_error('docfile', str(problem))
        else:
            return redirect('/ownnet/%d/' % record.idd)
    return render(request, 'ownnet.html', _ownnetPage('1', docform=docform))

def ownnet(request,slug):
    record = uploads.find(slug)
    if request.method != 'POST':
        if record is None and slug != '1':      # /ownnet/1/ is the page before any upload
            return render(request, 'ownnet.html', _ownnetPage(slug, problem=_gone()), status=404)
        return render(request, 'ownnet.html', _ownnetPage(slug))
    form = NetForm(request.POST, auto_id=True)
    page = {'netform': form, 'activetab': 'nettab'}
    if record is None:
        page.update(problem=NO_UPLOAD if slug == '1' else _gone(), activetab='uptab')
    elif not _usable(form):
        page['problem'] = _formProblem(form)
    else:
        nedges     = _count(request.POST.get('nedges'), MOST_EDGES)
        topbottom  = request.POST['topbottom']
        dt         = request.POST.get('dt', False)
        brd        = request.POST.get('brd', False)
        absval     = request.POST.get('absval', False)
        tfgenesel  = request.POST.get('tfgenesel', False)
        geneform   = request.POST.get('geneform', False)
        tfform     = request.POST.get('tfform', False)
        goform     = request.POST.get('goform', False)
        gwasform   = request.POST.get('gwasform', False)
        try:
            df = uploads.table(record)
        except uploads.BadNetwork as problem:
            page.update(problem=str(problem), activetab='uptab')
        else:
            sizes = (df.sum(axis=1), df.sum(axis=0)) if dt=='dtt' else None
            df,found,ngwas,ngenesfound=selectgenes(df,tfgenesel,geneform,tfform,goform,gwasform,radius=neighbourhood.asked(request.POST.get('radius')))
            nodes, edges = _drawing(df, nedges, topbottom, absval, brd, dt, sizes=sizes)
            if nodes is None:
                page['problem'] = NO_EDGES
            else:
                page.update(nodes=nodes.to_json(orient='records'), edges=edges.to_json(orient='records'))
            page.update(tfgeneseltar=tfgenesel, found=found, ngenesfound=ngenesfound, ngwas=ngwas)
            form.save()
    return render(request, 'ownnet.html', _ownnetPage(slug, **page))


def cluesubmit(request,slug):
    # analysis.html always renders geneform, so a GET (a refresh or a bookmarked link)
    # needs an empty one just as much as a POST does
    form     = GeneForm({'contentup':'','contentdown':'','tfgene':'Gene targeting'}, auto_id=True)
    if request.method == 'GET':
        form2     = TarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100})
        netform  = NetForm({'dt':'no','topbottom':'Largest','nedges':100,'tfgenesel':'nosel'})
        clueform = ClueForm({'tfgeneselclue':'by gene'})
    else:
        clueform = ClueForm(request.POST, auto_id=True)
        form2     = TarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100})
        netform  = NetForm({'dt':'no','topbottom':'Largest','nedges':100,'tfgenesel':'nosel'})
        if clueform.is_valid():
            topbottom  = request.POST['tfgeneselclue']
            up,down='',''
            # The lists come with the request, from the page that shows the scores (_sendto).
            if topbottom=='by gene':
                tarsense='Gene targeting'
                up, down = _sent(request, 'genesup'), _sent(request, 'genesdown')
            elif topbottom=='by tf':   
                tarsense='TF targeting'
                up, down = _sent(request, 'tfsup'), _sent(request, 'tfsdown')
            form = GeneForm({'contentup':up,'contentdown':down,'tfgene':tarsense}, auto_id=True)
    cancerType=slug[:(len(slug)-8)].capitalize()
    try:
        if int(slug[len(slug)-1])==1:
            dataset='TCGA'
        elif int(slug[len(slug)-1])==2:
            dataset='GEO'
        else:
            dataset=''
    except:
        dataset=''
    outputDict = {'cancerType': cancerType, 'dataset':dataset, 'netform':netform, 'tarform':form2, 'clueform':clueform, 'geneform':form,
                  'analyses_count': usage.get_count(usage.GENE_SETS_ANALYZED)}   # the counter at the top of the page
    return render(request,'analysis.html',outputDict)

def drugtarg(request,slug):
    activetab='tar'
    sendto = {}
    if request.method == 'GET':
        form = TarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100,'tfgeneseltar':'nosel','tfseltar':'nosel'})
        clueform = ClueForm({'tfgeneselclue':'by gene'})
        tfgeneseltar,found, ngwas, ngenesfound='nosel','',0,0
        tfseltar,tffound,ntfsasked,ntfsfound='nosel','',0,0
        object_keytf,ssagg,categorynet,regnetdisp,backpage,attr1,attr2,attr3,attr4,attr11,attr12,attr13,attr14,_,_=mapObjectkey(slug,how='tf')
        slug2=backpage[1]
        backpage=backpage[0]
        d = {'TF': ['TF'], 'tar': [1]}
        tftarscore = pd.DataFrame(data=d)
        d = {'index': ['Gene'], 'tar': [1]}
        genetarscore = pd.DataFrame(data=d)
        genetarscore=genetarscore.to_json(orient='records')
        tftarscore=tftarscore.to_json(orient='records')
    else:
        form = TarForm(request.POST, auto_id=True)
        clueform = ClueForm({'tfgeneselclue':'by gene'})
        tfgeneseltar  = request.POST.get('tfgeneseltar', False)
        geneformtar   = request.POST.get('geneformtar', False)
        goformtar     = request.POST.get('goformtar', False)
        gwasformtar   = request.POST.get('gwasformtar', False)
        tfseltar      = request.POST.get('tfseltar', 'nosel')
        tfformtar     = request.POST.get('tfformtar', '') or ''
        if form.is_valid():
            absvaltar      = request.POST.get('absvaltar', False)
            absvaltartf    = request.POST.get('absvaltartf', False)
            topbottomtar   = request.POST['topbottomtar']
            topbottomtartf = request.POST['topbottomtartf']
            nedgestar      = int(request.POST['nedgestar'])
            nedgestartf    = int(request.POST['nedgestartf'])
            # fetch network
            object_keytf,ssagg,categorynet,regnetdisp,backpage,attr1,attr2,attr3,attr4,attr11,attr12,attr13,attr14,_,_=mapObjectkey(slug,how='tf')
            slug2=backpage[1]
            backpage=backpage[0]
            dftf=fetchNetwork(object_keytf, how='sig')
            object_keygene,ssaggss,categorynetss,regnetdispss,backpagess,attr1,attr2,attr3,attr4,attr11,attr12,attr13,attr14,_,_=mapObjectkey(slug,how='gene')
            dfgene=fetchNetwork(object_keygene, how='sig')
            genetarscore, found, ngwas, ngenesfound        = computetargeting(dfgene,absvaltar,topbottomtar,nedgestar,'gene',tfgeneseltar,geneformtar,goformtar,gwasformtar,modality='precompute')
            tftarscore, tffound, ntfsasked, ntfsfound  = computetargeting(dftf,absvaltartf,topbottomtartf,nedgestartf,'tf',tfgeneseltar,geneformtar,goformtar,gwasformtar,modality='precompute',tfsel=tfseltar,tfform=tfformtar)
            _set_first_column_name(tftarscore, 'TF')
            _set_first_column_name(genetarscore, 'index')
            # what the enrichment and CLUEreg buttons send
            sendto = _sendto(tftarscore, genetarscore)
            # trasnform df to json
            tftarscore=tftarscore.to_json(orient='records')
            genetarscore=genetarscore.to_json(orient='records')
        else:
            print('invalid form!')
    cancerType=slug[:(len(slug)-8)].capitalize()
    try:
        if int(slug[len(slug)-1])==1:
            dataset='TCGA'
        elif int(slug[len(slug)-1])==2:
            dataset='GEO'
        else:
            dataset=''
    except:
        dataset=''
    print('slug is')
    #slug=int(slug)
    outputDict = {'cancerType': cancerType, 'dataset':dataset, 'tarform':form,'activetab':activetab, 'tftarscore':tftarscore, 'genetarscore':genetarscore, 'clueform':clueform, 'slug':slug, 'tfgeneseltar':tfgeneseltar, 'found':found, 'ngenesfound':ngenesfound, 'ngwas':ngwas,
                  'tfseltar':tfseltar, 'tffound':tffound, 'ntfsfound':ntfsfound, 'ntfsasked':ntfsasked, 'ssagg':ssagg, 'categorynet':categorynet,'regnetdisp':regnetdisp, 'backpage':backpage, 'slug2':slug2, 'attr1':attr1,'attr2':attr2,'attr3':attr3,'attr4':attr4,'attr11':attr11,'attr12':attr12,'attr13':attr13,'attr14':attr14, 'sendto':sendto}
    page='drugtarg.html'
    return render(request, page, outputDict)

def taragg(request,slug):
    if request.method != 'POST':  # results of the Targeting form; send a refresh/bookmark back to the form
        return redirect('/networks/aggregate/%s/' % slug)
    where = mapObjectkey(slug)
    form = TarForm(request.POST, auto_id=True)
    page = {'tarform': form, 'activetab': 'tar'}
    if not form.is_valid():
        page['problem'] = _formProblem(form)
    else:
        tfgeneseltar   = request.POST.get('tfgeneseltar', False)
        geneformtar    = request.POST.get('geneformtar', False)
        goformtar      = request.POST.get('goformtar', False)
        gwasformtar    = request.POST.get('gwasformtar', False)
        tfseltar       = request.POST.get('tfseltar', 'nosel')
        tfformtar      = request.POST.get('tfformtar', '') or ''
        absvaltar      = request.POST.get('absvaltar', False)
        absvaltartf    = request.POST.get('absvaltartf', False)
        topbottomtar   = request.POST['topbottomtar']
        topbottomtartf = request.POST['topbottomtartf']
        nedgestar      = _count(request.POST.get('nedgestar'), MOST_SCORES)
        nedgestartf    = _count(request.POST.get('nedgestartf'), MOST_SCORES)
        # fetch network
        df = fetchNetwork(where[0], keep=True)
        genetarscore, found, ngwas, ngenesfound = computetargeting(df,absvaltar,topbottomtar,nedgestar,'gene',tfgeneseltar,geneformtar,goformtar,gwasformtar)
        tftarscore, foundslug, ngwasslug, negensfoundslug    = computetargeting(df,absvaltartf,topbottomtartf,nedgestartf,'tf',tfgeneseltar,geneformtar,goformtar,gwasformtar,tfsel=tfseltar,tfform=tfformtar)
        _set_first_column_name(tftarscore, 'TF')
        _set_first_column_name(genetarscore, 'index')
        # what the enrichment and CLUEreg buttons send
        page['sendto'] = _sendto(tftarscore, genetarscore)
        # convert genes
        if len(genetarscore) and genetarscore['index'].iloc[0][0:4] == 'ENSG':
            genetarscore['index'] = geneSymbols(genetarscore['index'])
        page.update(tftarscore=tftarscore.to_json(orient='records'), genetarscore=genetarscore.to_json(orient='records'),
                    tfgeneseltar=tfgeneseltar, found=found, ngenesfound=ngenesfound, ngwas=ngwas,
                    tfseltar=tfseltar, tffound=foundslug, ntfsfound=negensfoundslug, ntfsasked=ngwasslug)
        page.update(volcanoes(df, where[0]))
    return render(request, 'networksagg.html', _networkPage(slug, where, **page))

def difftaragg(request,slug):
    if request.method != 'POST':
        return render(request, 'netcomp.html', _netcompPage(slug, activetab='tar'))
    form = DiffTarForm(request.POST, auto_id=True)
    page = {'tarform': form, 'activetab': 'tar'}
    if not form.is_valid():
        page['problem'] = _formProblem(form)
    else:
        tfgeneseltar   = request.POST.get('tfgeneseltar', False)
        geneformtar    = request.POST.get('geneformtar', False)
        goformtar      = request.POST.get('goformtar', False)
        gwasformtar    = request.POST.get('gwasformtar', False)
        tfseltar       = request.POST.get('tfseltar', 'nosel')
        tfformtar      = request.POST.get('tfformtar', '') or ''
        absvaltar      = request.POST.get('absvaltar', False)
        absvaltartf    = request.POST.get('absvaltartf', False)
        topbottomtar   = request.POST['topbottomtar']
        topbottomtartf = request.POST['topbottomtartf']
        nedgestar      = _count(request.POST.get('nedgestar'), MOST_SCORES)
        nedgestartf    = _count(request.POST.get('nedgestartf'), MOST_SCORES)
        comp1          = request.POST.get('comp11', False)
        comp2          = request.POST.get('comp22', False)
        # fetch network
        df, df1, key1, df2, key2 = _comparedNetworks(comp1, comp2, apart=True)
        genetarscore, found, ngwas, ngenesfound = computetargeting(df,absvaltar,topbottomtar,nedgestar,'gene',tfgeneseltar,geneformtar,goformtar,gwasformtar)
        tftarscore, foundslug, ngwasslug, negensfoundslug    = computetargeting(df,absvaltartf,topbottomtartf,nedgestartf,'tf',tfgeneseltar,geneformtar,goformtar,gwasformtar,tfsel=tfseltar,tfform=tfformtar)
        _set_first_column_name(tftarscore, 'TF')
        _set_first_column_name(genetarscore, 'index')
        # what the enrichment and CLUEreg buttons send
        page['sendto'] = _sendto(tftarscore, genetarscore)
        # convert genes
        if len(genetarscore) and genetarscore['index'].iloc[0][0:4] == 'ENSG':
            genetarscore['index'] = geneSymbols(genetarscore['index'])
        page.update(tftarscore=tftarscore.to_json(orient='records'), genetarscore=genetarscore.to_json(orient='records'),
                    tfgeneseltar=tfgeneseltar, found=found, ngenesfound=ngenesfound, ngwas=ngwas,
                    tfseltar=tfseltar, tffound=foundslug, ntfsfound=negensfoundslug, ntfsasked=ngwasslug)
        page.update(volcanoes(df1, key1, other=(df2, key2)))
    return render(request, 'netcomp.html', _netcompPage(slug, **page))

def owntaragg(request,slug):
    if request.method != 'POST':  # results of the Targeting form; send a refresh/bookmark back to the form
        return redirect('/ownnet/%s/' % slug)
    record = uploads.find(slug)
    form = TarForm(request.POST, auto_id=True)
    page = {'tarform': form, 'activetab': 'tar'}
    if record is None:
        page.update(problem=NO_UPLOAD if slug == '1' else _gone(), activetab='uptab')
    elif not form.is_valid():
        page['problem'] = _formProblem(form)
    else:
        tfgeneseltar   = request.POST.get('tfgeneseltar', False)
        geneformtar    = request.POST.get('geneformtar', False)
        goformtar      = request.POST.get('goformtar', False)
        gwasformtar    = request.POST.get('gwasformtar', False)
        tfseltar       = request.POST.get('tfseltar', 'nosel')
        tfformtar      = request.POST.get('tfformtar', '') or ''
        absvaltar      = request.POST.get('absvaltar', False)
        absvaltartf    = request.POST.get('absvaltartf', False)
        topbottomtar   = request.POST['topbottomtar']
        topbottomtartf = request.POST['topbottomtartf']
        nedgestar      = _count(request.POST.get('nedgestar'), MOST_SCORES)
        nedgestartf    = _count(request.POST.get('nedgestartf'), MOST_SCORES)
        try:
            df = uploads.table(record)
        except uploads.BadNetwork as problem:
            page.update(problem=str(problem), activetab='uptab')
        else:
            genetarscore, found, ngwas, ngenesfound = computetargeting(df,absvaltar,topbottomtar,nedgestar,'gene',tfgeneseltar,geneformtar,goformtar,gwasformtar)
            tftarscore, foundslug, ngwasslug, ngenesfoundslug  = computetargeting(df,absvaltartf,topbottomtartf,nedgestartf,'tf',tfgeneseltar,geneformtar,goformtar,gwasformtar,tfsel=tfseltar,tfform=tfformtar)
            _set_first_column_name(tftarscore, 'TF')
            _set_first_column_name(genetarscore, 'index')
            # what the enrichment and CLUEreg buttons send
            page['sendto'] = _sendto(tftarscore, genetarscore)
            page.update(tftarscore=tftarscore.to_json(orient='records'), genetarscore=genetarscore.to_json(orient='records'),
                        tfgeneseltar=tfgeneseltar, found=found, ngenesfound=ngenesfound, ngwas=ngwas,
                    tfseltar=tfseltar, tffound=foundslug, ntfsfound=ngenesfoundslug, ntfsasked=ngwasslug)
    return render(request, 'ownnet.html', _ownnetPage(slug, **page))

def drug(request):
    drugslanding = Druglanding.objects.all()
    data = serializers.serialize("json", drugslanding, fields=('drug', 'nsamples', 'avgtftar', 'avggenetar'))  # for the chart
    return render(request, 'drugs.html', {'data':data})

def druglanding(request):
    drugslanding = Druglanding.objects.all()
    drugsample   = Drugsample.objects.all()
    query=request.path_info[7:-6]
    # the name comes straight from the URL: an unknown one is a missing page, not an error
    drugdesc     = get_object_or_404(Drugdesc, pert_iname=query)
    if "/" in query:
        query2=query.replace("/", "")
        drugdesc.image_name=query2
    else:
        drugdesc.image_name=query
    drugslanding = drugslanding.filter(drug=query)
    drugsample   = list(drugsample.filter(pert_iname=query))
    # infl rounded on the objects in memory, from which the table and the data of the charts are both made.
    # Nothing is saved, so a page view writes nothing to the database.
    for dd in drugsample:
        try:
            dd.infl = str(round(float(dd.infl),4))
        except:
            print('conversion failed')
    data = serializers.serialize("json", drugsample[1:]) # remove 'All' from display
    return render(request, 'drugslanding.html', {'drugslanding': drugslanding,'drugsample':drugsample,'drugdesc':drugdesc,'data':data})

def disease(request):
    if request.method == 'GET':
         form = DiseaseForm()
    elif request.POST.get('sent') == 'tfs':
         # The "TFs" button of a targeting page (_sendto): show the form filled in with its list.
         form = DiseaseForm({'content':_sent(request, 'tfs')})
    else:
         form = DiseaseForm(request.POST, auto_id=True)
         if form.is_valid():
             content   = request.POST['content']
             # One name a line is what the page asks for; a list separated by commas, semicolons or
             # blanks is read as well.
             data = [name for name in re.split(r'[\s,;]+', content) if name]
             tfNames = enrichmentTfNames()
             data = convertGenelist(data,known=tfNames,aliases=databaseAliases(ENRICHMENT_TFS, tfNames))
             contentdf = pd.DataFrame(data, columns = ['Gene'])
             try:
                 result  = tfEnrichmentResults(contentdf)
                 max_display=100
                 def tested(found, **named):
                     """A row of a result table: the numbers of a test, as the pages show them, and what it is about."""
                     pval = round(found['pval'],5)
                     return dict(named, count=found['count'], intersect=found['intersect'], pval=pval,
                                 qval=round(found['qval'],5), logpval=logPvalue(pval))
                 accessKey = results.keep({
                     Disease:   [tested(found, disease=found['disease'], hpoId='https://hpo.jax.org/app/browse/term/' + str(found['hpoId']))
                                 for found in result['phenotypes'][:max_display]],
                     Gwas:      [tested(found, disease=gwasName(found)) for found in result['gwas']],
                     TissueEx:  [tested(found, tissue=found['tissue'], tissueLink=found['tissueLink'])
                                 for found in result['tissue_expression']],
                     TissueTar: [tested(found, tissue=found['tissue'], tissueLink=found['tissueLink'])
                                 for found in result['tissue_targeting']]},
                     genesupin=result['submitted'], genesdownin=result['recognized'])
                 usage.increment(usage.GENE_SETS_ANALYZED)
             except BadHeaderError: #find a better exception
                 return HttpResponse('Invalid header found.')
             return redirect('/diseaseresult/'+str(accessKey)+'/gwas/')
    # The same counter CLUEreg shows: both tools add to it, so both name both tools.
    analyses_count = usage.get_count(usage.GENE_SETS_ANALYZED)
    return render(request, 'disease.html', {'diseaseform':form, 'analyses_count':analyses_count})

def tissue(request):
    tissues = Tissue.objects.all()
    tissuesfil = Tissue.objects.filter(tool3='LIONESS')
    data = serializers.serialize("json", tissuesfil)
    tissueac = Tissueac.objects.all()
    datadrag = serializers.serialize("json", tissueac)
    print(tissueac)
    return render(request, 'tissues.html', {'tissues': tissues, 'data': data, 'datadrag':datadrag})

def _mapPlaceholder():
    """What the CCLE map page draws before a selection is made: its nine layers and the pairs
    of layers the map links (nodes and edges as JSON)."""
    nodes = pd.DataFrame(data=['CNV','Methylation','Histone marks','miRNA','Gene','Protein','Metabolite','Drug','Dependency'])
    nodes['id']    = [0,1,2,3,4,5,6,7,8]
    nodes.columns  = ['label','id']
    nodes['group'] = ['cnv','methyl','hm','mir','exp','prot','met','drugs','dep']
    edges= pd.DataFrame(data=[0.5,0.5,0.5,0.5,0.5,0.5,0.5,0.5])
    edges.columns  = ['value']
    edges['from']  = [0,1,2,3,4,5,5,5]
    edges['to']    = [4,4,4,4,5,6,7,8]
    edges['arrows']= 'to'
    return nodes.to_json(orient='records'), edges.to_json(orient='records')

def _mapSearchTold(found, drawn, start=None, elsewhere=False):
    """The sentence of the CCLE map page on what is drawn for the names searched for: `drawn`
    edges, of the `found` edges these names have in the map.  `start` is the layer a path was
    asked from; `elsewhere` says that none of the edges was in the selection made, so that
    they were drawn without it."""
    count = lambda n: '%d edge%s' % (n, '' if n == 1 else 's')
    if not found:
        return 'None of these names is in the map.'
    if elsewhere and start:
        return ('Drawn: %d of their %s (none starts a path from the %s layer).'
                % (drawn, count(found), cclemap.LAYERS[start]))
    if elsewhere:
        return 'Drawn: %d of their %s, from all layers (none is in the layers ticked).' % (drawn, count(found))
    if start:
        return 'Drawn: the path that starts with their edges in the %s layer (%s).' % (cclemap.LAYERS[start], count(drawn))
    return 'Drawn: %d of their %s.' % (drawn, count(found))

def babelomic(request):
    """The CCLE map.  Draws the strongest edges of the whole map, of the layers ticked, or of a
    path from a starting layer ("Genotype to phenotype"); with names in the search box, the
    choice is made among the edges of these genes (grandapp/cclemap.py)."""
    page = {'map': cclemap.about()}
    nodes, edges = _mapPlaceholder()
    if request.method == 'GET':
        form = BabelForm({'topbottom':'Largest','nedges':70,'mir':'on'})
    else:
        form = BabelForm(request.POST, auto_id=True)
        if not _usable(form):
            page['problem'] = _formProblem(form)
        else:
            asked   = form.cleaned_data
            ccle    = cclemap.load()
            nedges  = _count(asked['nedges'], MOST_EDGES)
            largest = asked['topbottom'] == 'Largest'
            # A path from a layer, the layers ticked, or all layers together (which is also what
            # is drawn when no box is ticked).
            start = cclemap.STARTS[asked['connex']] if asked['gp'] else None
            boxes = []
            if not start and not asked['agg']:
                boxes = [layer for layer in cclemap.BOXES if asked['allay'] or asked[layer]]
            # The boxes that have no say in this selection come back switched off.
            layerBoxes = ['mir', 'exp', 'methyl', 'prot', 'met', 'hm', 'cnv', 'dep']
            if start:
                unused = layerBoxes + ['agg', 'allay']
            elif not boxes:
                unused = layerBoxes + ['allay']
                if not asked['agg']:
                    form.fields['agg'].widget.attrs['checked'] = 'checked'
            else:
                unused = ['agg'] if asked['allay'] else []
            for field in unused:
                form.fields[field].widget.attrs['disabled'] = 'disabled'
            # The names searched for: the choice is made among their edges.
            found, marked = None, ()
            if asked['genes']:
                found, marked, names, left = ccle.search(asked['genes'])
                if not names:           # nothing but separators was typed
                    found = None
            chosen = cclemap.choose(ccle.edges, nedges, largest, asked['absval'], start, boxes, found)
            if found is not None:
                # Names that have edges, none of them in the selection made, are drawn without it.
                elsewhere = chosen.empty and not found.empty
                if elsewhere:
                    chosen = cclemap.choose(ccle.edges, nedges, largest, asked['absval'], first=found)
                page['search'] = {'names': names, 'left': left, 'most': cclemap.MOST_NAMES,
                                  'missing': any(not name['edges'] for name in names),
                                  'told': _mapSearchTold(len(found), len(chosen), start, elsewhere)}
                page['rows'] = cclemap.rows(chosen)
            if not chosen.empty:
                nodes, edges = cclemap.drawing(chosen, marked)
            elif found is None:
                page['problem'] = NO_EDGES
            form.save()
    page.update({'netform': form, 'nodes': nodes, 'edges': edges})
    return render(request, 'babelomic.html', page)

def tissuelanding(request,slug):
    slug2=slug.replace('_',' ')[:-7]
    tissuesamplethy=''
    tissuelanding  = Tissuelanding.objects.filter(tissue=slug2)
    if slug=='Skeletal_muscle_tissue':
        slug='Muscle_skeletal_tissue'
    tissuesample   = Tissuesample.objects.filter(grdid=slug) 
    tissuelanding2 = Tissuelanding.objects.filter(tissue=slug2)
    if slug=='Thyroid_tissue':
        tissuesamplethy = Tissuesamplethy.objects.all()
    nsamples = 0
    if slug=='Thyroid_tissue':
        nsamples=653
    else:
        # every entry of sample networks counts: the lung has four
        for model in tissuelanding2:
            if model.tool=='PANDA-LIONESS':
                nsamples += model.samples
    ndata,nagg=1,3
    lungshown = lungsets.shown(slug)
    if lungshown:
        ndata = len(set(model.dataset for model in tissuelanding2))
        nagg  = sum(1 for model in tissuelanding2 if model.tool not in ('PANDA-LIONESS', 'BONOBO-PANDA'))
    data = serialize_samples(tissuesample)
    datathy = serialize_samples(tissuesamplethy)
    name= 'yes'
    if slug in TISSUES_WITHOUT_SAMPLE_NETWORKS:
        name='no'
    return render(request, "tissueslanding.html", {'datathy': datathy, 'tissuesamplethy': tissuesamplethy,'tissuelanding': tissuelanding, 'slug':slug,'tissuesample':tissuesample, 'name':name, 'data':data, 'ndata':ndata, 'nagg':nagg, 'nsamples':nsamples, 'slug2':slug2, 'unavailable_downloads': UNAVAILABLE_DOWNLOADS, 'lungsets': lungshown})

# Tissues with an aggregate network but no single-sample (LIONESS) networks.
TISSUES_WITHOUT_SAMPLE_NETWORKS = {
    'Lymphoblastoid_cell_line_tissue', 'Fibroblast_cell_line_tissue', 'Kidney_cortex_tissue',
    'Minor_salivary_gland_tissue', 'Ovary_tissue', 'Prostate_tissue', 'Testis_tissue',
    'Uterus_tissue', 'Vagina_tissue',
}

# Bulk files that are missing from S3: shown as "Unavailable" instead of a link that returns 403.
UNAVAILABLE_DOWNLOADS = set()

# GTEx sample variables that the open-access GTEx annotation files do not publish.
# Kept out of the phenotype tables, the CSV and the JSON embedded in the page alike:
# dropping the table column alone would still have shipped the values to every visitor.
NON_PUBLIC_SAMPLE_FIELDS = ('smtstptref',)


def serialize_samples(queryset):
    """serializers.serialize("json", queryset) without the variables above. The page's
    charts read .fields.age, .fields.gender and .fields.smrin, none of which are dropped.
    A no-op for models that do not have any of these fields, and for the empty string
    the views pass when a page has no samples of that kind."""
    model = getattr(queryset, 'model', None)
    if model is None:
        return serializers.serialize("json", queryset)
    names = [f.name for f in model._meta.fields if f.name != 'id']
    kept = [n for n in names if n not in NON_PUBLIC_SAMPLE_FIELDS]
    if len(kept) == len(names):
        return serializers.serialize("json", queryset)
    return serializers.serialize("json", queryset, fields=kept)


# GTEx v6 sample phenotypes as CSV (GitHub issue #13). Column names follow the GTEx
# sample/subject attribute names so the file can be joined with other GTEx data.
# Only variables that GTEx itself publishes openly: SMTSTPTREF (actual or presumed
# death) is left out because it is not in the open-access GTEx annotation files.
PHENOTYPE_COLUMNS = [
    ('SAMPID', 'sampleid'), ('SUBJID', 'subjectid'), ('SEX', 'gender'), ('AGE', 'age'),
    ('DTHHRDY', 'dthhrdy'), ('SMATSSCR', 'smatsscr'), ('SMRIN', 'smrin'), ('SMTS', 'smts'),
    ('SMTSD', 'smtsd'), ('SMUBRID', 'smubrid'), ('SMTSISCH', 'smtsisch'),
    ('SMMNCPB', 'smmncpb'), ('SMGNSDTC', 'smgnsdtc'),
    ('GRAND_TISSUE', 'grdid'), ('NETWORK_URL', 'link'), ('NETWORK_SIZE', 'size'),
]

def tissue_phenotypes_csv(request, slug=None):
    samples = Tissuesample.objects.exclude(sampleid='All')  # 'All' rows describe the bulk network file
    if slug is None:
        filename = 'GRAND_GTEx_phenotypes_all_tissues.csv'
    else:
        if slug == 'Skeletal_muscle_tissue':
            slug = 'Muscle_skeletal_tissue'
        samples = samples.filter(grdid=slug)
        if not samples.exists():
            raise Http404('Unknown tissue')
        filename = 'GRAND_GTEx_phenotypes_%s.csv' % slug
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="%s"' % filename
    writer = csv.writer(response)
    writer.writerow([column for column, _ in PHENOTYPE_COLUMNS])
    fields = [field for _, field in PHENOTYPE_COLUMNS]
    network_columns = [fields.index('link'), fields.index('size')]
    tissue_column = fields.index('grdid')
    for row in samples.order_by('grdid', 'sampleid').values_list(*fields):
        row = ['' if value in (None, '-') else value for value in row]
        if row[tissue_column] in TISSUES_WITHOUT_SAMPLE_NETWORKS:
            for i in network_columns:
                row[i] = ''
        writer.writerow(row)
    return response

def cancer(request):
    cancer = Cancer.objects.all()
    data = serializers.serialize("json", cancer)
    return render(request, 'cancer.html', {'cancer': cancer,'data':data})

def cancerlanding(request,slug):
    cancerlanding = Cancerlanding.objects.filter(tcgacode=str.split(slug,'_')[0])
    data=''
    geo,tool,tcgasample,geosample='no','','',''
    #initialize data variables
    nsamples,ndata,nagg=0,0,0
    if slug in ['CESC_cancer','LIHC_cancer','BRCA_cancer']:
        otterac = Otterac.objects.all()
        data = serializers.serialize("json", otterac)
        tool,data4tfs,data4genes='','',''
    else:
        slugbis     = str.split(slug,'_')[0]
        enrichtfs   = Enrichtfs.objects.filter(cell=slugbis)
        enrichgenes = Enrichgenes.objects.filter(cell=slugbis)
        data4tfs    = serializers.serialize("json", enrichtfs)
        data4genes  = serializers.serialize("json", enrichgenes)
        dictsample = {'LUAD_cancer': 512, 'LUSC_cancer':497, 'KIRC_cancer':520, 'PRAD_cancer':496, 'SKCM_cancer':451, 'STAD_cancer':419}
        if slug in ['LUAD_cancer','LUSC_cancer','KIRC_cancer', 'PRAD_cancer', 'SKCM_cancer', 'STAD_cancer']:
            nsamples = dictsample[slug]
            tool = 'lionessh5'
        else:
            nsamples = 0
            tool = 'panda'
        ndata,nagg=1,1
        slugclean   = str.split(slug,'_')[0]
        tcgasample  = Cancerpheno.objects.filter(tumorID=slugclean)
        data        = serializers.serialize("json", tcgasample)
    if slug == 'CESC_cancer':
        tcgasample = Cervixsample.objects.all()
        nsamples,ndata,nagg,tool=0,1,1,'otter'
    elif slug == 'BRCA_cancer':
        tcgasample = Breastsample.objects.all()
        geosample    = Gse197sample.objects.all()
        nsamples,ndata,nagg,tool,geo=1182,1,2,'otter','yes'
    elif slug == 'LIHC_cancer':
        tcgasample = Liversample.objects.all()
        nsamples,ndata,nagg,tool=369,1,2,'otter'
    lungshown = lungsets.shown(slug)
    if lungshown:
        # lung adenocarcinoma: the sets built separately for men and for women, next to the TCGA set of 2024
        nsamples += sum(shown['count'] for shown in lungshown)
        ndata     = len(set(model.dataset for model in cancerlanding))
        nagg      = sum(1 for model in cancerlanding if model.tool == 'PANDA')
    returntupl = {'cancerlanding': cancerlanding, 'slug':slug[0:(len(slug)-7)], 'geo':geo, 'tool':tool, 
                  'geosample':geosample,'tcgasample':tcgasample, 'nsamples':nsamples,'ndata':ndata, 'nagg':nagg, 'data':data, 'data4tfs':data4tfs, 'data4genes':data4genes,
                  'lungsets': lungshown}
    if slug == 'COAD_cancer':
        tcgasample   = Tcgasample.objects.all()
        geosample    = Geosample.objects.all()
        for sample in tcgasample:
            sample.sampleclean = 'COAD_1_' + str.replace(sample.sample,'-','_')
        for sample in geosample:
            sample.sampleclean = 'COAD_2_' + str.replace(sample.sample,'-','_')
        geo,tool='yes','lioness'
        nsamples,ndata,nagg=2082,2,3
        returntupl   = {'cancerlanding': cancerlanding, 'slug':slug[0:(len(slug)-7)], 'tcgasample':tcgasample,
                        'geosample':geosample,'geo':geo,'tool':tool, 'nsamples':nsamples,'ndata':ndata, 'nagg':nagg}
    if slug == 'GBM_cancer':
        ggbmd1sample   = Ggbmd1sample.objects.all()
        ggbmd2sample   = Ggbmd2sample.objects.all()
        ggnsample      = Ggnsample.objects.all()
        for sample in ggbmd1sample:
            sample.submitter_id_clean = 'GBM_1_' + str.replace(sample.submitter_id,'-','_')
        for sample in ggbmd2sample:
            sample.submitter_id_clean = 'GBM_2_' + str.replace(sample.submitter_id,'-','_')
        for sample in ggnsample:
            sample.sampleclean = 'GBM_3_' + str.replace(sample.sample,'-','_')
        geo,tool='yes','lioness'
        nsamples,ndata,nagg=1023,3,3
        returntupl   = {'cancerlanding': cancerlanding, 'slug':slug[0:(len(slug)-7)], 'ggbmd1sample':ggbmd1sample,
                        'geosample':ggnsample,'geo':geo,'tool':tool, 'nsamples':nsamples,'ndata':ndata, 'nagg':nagg, 
                        'ggbmd2sample':ggbmd2sample,}
    if slug == 'PAAD_cancer':
        pancreassample   = Pancreassample.objects.all()
        for sample in pancreassample:
            sample.sampleclean = 'PAAD_1_' + str.replace(sample.sample,'-','_')
        geo,tool='no','lioness'
        nsamples,ndata,nagg=328,1,1
        returntupl   = {'cancerlanding': cancerlanding, 'slug':slug[0:(len(slug)-7)], 'tcgasample':pancreassample,
                        'geo':geo,'tool':tool, 'nsamples':nsamples,'ndata':ndata, 'nagg':nagg}
    return render(request, "cancerlanding.html", returntupl)

def celllanding(request,slug):
    tooldrag=''
    cellsampleegret=''
    data3=''
    if slug == 'k562':
        slug     = 'k562'
        slugname = 'K562 cell'
        slug2    = 'k562'
        celllanding = Celllanding.objects.filter(cancerref=slug)
        cellsample  = Tissuesampleegret.objects.all() 
        nsamples,ndata,nagg=0,1,1
        data = serialize_samples(cellsample)
        name,tool,slug='yes','','k562'
    elif slug == 'gm12878':
        slug     = 'gm12878'
        slugname = 'GM12878 cell'
        slug2='gm12878'
        celllanding = Celllanding.objects.filter(cancerref=slug)
        cellsample  = Tissuesampleegret.objects.all() 
        nsamples,ndata,nagg=0,1,1
        data = serialize_samples(cellsample)
        name,tool,slug='yes','','gm12878'
    elif slug == 'lcl':
        slug     = 'Lymphoblastoid_cell_line_tissue'
        slugname = 'Lymphoblastoid cell line'
        slug2='lcl'
        celllanding3 = Tissuelanding.objects.filter(tissue=slug.replace('_',' ')[:-7])
        cellsample  = Tissuesample.objects.filter(grdid=slug) 
        celllanding2 = Celllanding.objects.filter(cancerref='lcl')
        celllanding = chain(celllanding3, celllanding2)
        #print(celllanding3.all().values())
        #print(list(celllanding))
        cellsampleegret  = Egret.objects.filter(net=slug2)
        nsamples,ndata,nagg=0,1,3
        data  = serialize_samples(cellsample)
        data3 = serialize_samples(cellsampleegret)
        name,tool,slug='no','puma','lcl'
    elif slug == 'fibroblast_gtex':
        slug='Fibroblast_cell_line_tissue'
        slugname = 'Fibroblast cell line'
        slug2='lcl'
        celllanding = Tissuelanding.objects.filter(tissue=slug.replace('_',' ')[:-7])
        cellsample  = Tissuesample.objects.filter(grdid=slug) 
        print(cellsample)
        nsamples,ndata,nagg=0,1,3
        data = serialize_samples(cellsample)
        name,tool,slug='no','puma','fibroblast_gtex'
    else:
        slug2=''
        if len(slug.split('_')) > 1:
            slugname=slug.replace('_',' ')[:-7] + ' cancer'
        else:
            slugname=slug + ' cancer'
        tool=''
        name='yes'
        if slug == 'mirna':
            slugname='miRNA aggregate cancer'
            celllanding = Celllanding.objects.filter(tool='DRAGON')
            cellsample  = Cellsample.objects.filter(isdragon='dragon')
            print(celllanding)
            nsamples,ndata,nagg=0,1,1
            tooldrag,name='yes','no'
        elif (slug == 'ipsc') or (slug == 'cm'):
            if (slug == 'ipsc'):
                slugname='IPSC'
            elif (slug == 'cm'):
                slugname='IPSC-Cardiomyocyte'
            celllanding = Celllanding.objects.filter(cancerref=slug)
            nsamples,ndata,nagg=119,1,1
            cellsample  = Egret.objects.filter(net=slug)
            cellsampleEgret  = Egret.objects.filter(net=slug).filter(presexp=1)
        else:
            obj = get_object_or_404(Celllanding, cancerref=slug)
            #initialize data variables
            nsamples,ndata,nagg=obj.samples,1,0
            print(slug)
            celllanding = Celllanding.objects.filter(cancerref=slug)
            slug2 = obj.cancer
            print(slug2)
            cellsample = Cellsample.objects.filter(disease=slug2).filter(presexp=1)
            print(cellsample)
        # The four variables of the scatter charts as numbers, 'NA' where there is none: on the objects in memory,
        # from which the page is made. Nothing is saved, so a page view writes nothing to the database.
        for cells in cellsample:
            try:
                cells.age=float(cells.age)
            except:
                cells.age='NA'
            try:
                cells.cas9act=float(cells.cas9act)
            except:
                cells.cas9act='NA'
            try:
                cells.mutrate=float(cells.mutrate)
            except:
                cells.mutrate='NA'
            try:
                cells.doublt=float(cells.doublt)
            except:
                cells.doublt='NA'
        if (slug == 'ipsc') or (slug == 'cm'):
            data = serialize_samples(cellsampleEgret)
        else:
            data = serialize_samples(cellsample)
    returntupl = {'celllanding': celllanding, 'slug':slug, 'slug2':slug2,
                  'nsamples':nsamples,'ndata':ndata, 'nagg':nagg, 'data':data, 'cellsample':cellsample, 'name':name, 'tool':tool, 'tooldrag':tooldrag, 'slugname':slugname, 'cellsampleegret':cellsampleegret, 'data3':data3}
    return render(request, "celllanding.html", returntupl)

def _ownCompound(params, sense):
    """The visitor's own compound of a CLUEreg result, for the result page of one sense ('reverse'
    or 'similar'): what clueregResults found, with 'stats', the numbers of that sense.  None if the
    query had no compound of the visitor's."""
    param = params.first()
    try:
        own = json.loads(param.own) if param is not None and param.own else None
    except ValueError:
        return None
    if own:
        own['stats'] = own[sense]
    return own

def clueregSignature(request):
    """src/cluereg/lib/signature.py as a download: the script the help page gives for making the
    targeting profile of a compound from one's own networks."""
    path = os.path.join(settings.BASE_DIR, 'src', 'cluereg', 'lib', 'signature.py')
    return FileResponse(open(path, 'rb'), as_attachment=True, filename='signature.py', content_type='text/x-python')

def analysisMoved(request):
    """CLUEreg's address until December 2026.  A link goes on to the page; so does a form sent from a page that was
    open at the time (308, with everything that was filled in: a 301 would lose it)."""
    query = request.META.get('QUERY_STRING')
    return redirect(reverse('analysis') + ('?' + query if query else ''), permanent=True,
                    preserve_request=request.method == 'POST')

def search(request):
    """The search among all networks (networks.py): by sex, age, tissue, cancer and more. A request with `part` gets only
    the filters and the results, for js/networksearch.js."""
    problem = ''
    try:
        found = networks.Search(request.GET)
    except networks.NoSuchValue as e:
        problem, found = str(e), networks.Search(QueryDict())
    listed = Paginator(found.networks, 25).get_page(request.GET.get('page'))
    types  = networks.typeBars(found)
    return render(request, 'partials/networksearch.html' if 'part' in request.GET else 'search.html', {
        'problem': problem, 'query': networks.query(found.wanted), 'count': len(found.networks), 'size': networks.said(found.size_mb),
        'facets': [networks.facet(found, name) for name in ('sex', 'group')], 'types': networks.typeChoices(found),
        'more': [networks.facet(found, name) for name in networks.MORE], 'moreused': any(name in found.wanted for name in networks.MORE),
        'age_from': found.wanted.get('age_from', [''])[0], 'age_to': found.wanted.get('age_to', [''])[0],
        'sample': found.wanted.get('sample', [''])[0], 'typebars': types[:12], 'othertypebars': types[12:], 'agebars': networks.ageBars(found),
        'listed': listed, 'pages': listed.paginator.get_elided_page_range(listed.number, on_each_side=1, on_ends=1),
        'api': request.build_absolute_uri(reverse('api-networks'))})

def analysis(request):
    if request.method == 'GET':
        form = GeneForm({'tfgene':''}, auto_id=True)
        combin = False
    else:
         form = GeneForm(request.POST, auto_id=True)
         if form.is_valid():
             contentup   = request.POST['contentup']
             contentdown = request.POST['contentdown']
             tfgene      = request.POST['tfgene']
             brd         = request.POST.get('brd', False)
             combin      = request.POST.get('combin', False)
             max_display = int(request.POST['ngenes'])
             gene       = 1 if tfgene=='Gene targeting' else 0
             how        = 'ens' if gene==1 else 'sym'
             dbNames    = set(drugDatabase(gene)[2].iloc[:,0])
             # The TF database lists symbols, some of them since renamed; the gene database lists
             # Ensembl IDs, which mygene.info resolves a symbol to on its own.
             dbAliases  = databaseAliases('src/cluereg/data/tfNames.csv', dbNames) if gene==0 else None
             def pasted(content):
                 """A list pasted in one of the boxes, as the database names them.  One name a line is what
                 the page asks for, and a list separated by commas, semicolons or blanks is read as well."""
                 data = [name for name in re.split(r'[\s,;]+', content) if name]
                 data = convertGenelist(data,how=how,known=dbNames,aliases=dbAliases)
                 return pd.DataFrame(data, columns = ['Gene'])
             sampleUp   = pasted(contentup)
             sampleDown = pasted(contentdown)
             # The visitor's own compound, if the query comes with one: scored as the others are.
             ownup, owndown = form.cleaned_data['ownup'], form.cleaned_data['owndown']
             own = (pasted(ownup), pasted(owndown)) if ownup.strip() or owndown.strip() else None
             try:
                 result  = clueregResults(gene,sampleUp,sampleDown,brd,max_display,combin,own)
                 def pairs(combs):
                     """The rows of a table of combinations; none when they were not asked for."""
                     if combin!='on':
                         return []
                     return [{'drug1': drug1, 'drug2': drug2, 'cosine': round(cosine,4), 'abscosine': np.abs(round(cosine,4))}
                             for drug1, drug2, cosine in combs[['drug1','drug2','cosine']].iloc[:max_display].itertuples(index=False)]
                 stats = result['stats']
                 accessKey = results.keep({
                     DrugResultUp: result['similar'], DrugResultDown: result['reverse'],
                     Drugcombsup: pairs(result['combup']), Drugcombsdown: pairs(result['combdown'])},
                     genesupin=stats[0], genesdownin=stats[1], genesup=stats[2], genesdown=stats[3], combin=combin,
                     own=json.dumps(dict(result['own'], name=form.cleaned_data['ownname'].strip())) if own else '',
                     asked=signatures.asked(gene, sampleUp['Gene'], sampleDown['Gene']))
                 usage.increment(usage.GENE_SETS_ANALYZED)
                 if own:
                     usage.increment(usage.OWN_COMPOUNDS_SCORED)
             except BadHeaderError: #find a better exception
                 return HttpResponse('Invalid header found.')
             return redirect('/drugresult/' + str(accessKey) + '/reverse/')
    analyses_count = usage.get_count(usage.GENE_SETS_ANALYZED)
    return render(request, 'analysis.html', {'geneform':form, 'analyses_count':analyses_count, 'cluereg':CLUEREG})

def drugresult(request, id):
    params   = Params.objects.filter(query=id)
    drugdown = DrugResultDown.objects.filter(query=id)
    drugdowncomb = Drugcombsdown.objects.filter(query=id)
    data = serializers.serialize("json", drugdown)
    sense='reverse'
    return render(request, 'drugresult.html', {'params':params,'drugdown':drugdown,'id':id, 'data': data, 'sense':sense, 'drugdowncomb':drugdowncomb,
                                               'own':_ownCompound(params, sense)})

def drugresultsimilar(request, id):
    params = Params.objects.filter(query=id)
    drugup = DrugResultUp.objects.filter(query=id)
    drugupcomb = Drugcombsup.objects.filter(query=id)
    data = serializers.serialize("json", drugup)
    sense='similar'
    return render(request, 'drugresultsimilar.html', {'params':params,'drugup':drugup,'id':id, 'data': data, 'sense':sense, 'drugupcomb':drugupcomb,
                                                      'own':_ownCompound(params, sense)})

# Phenotype names too long for the results table.
SHORT_GWAS_NAMES = {
    'Response to anti-retroviral therapy ddI d4T in HIV-1 infection grade 3 peripheral neuropathy':
        'Response to anti-retroviral therapy',
    'Primary tooth development time to first tooth eruption':
        'Primary tooth to first tooth eruption',
}

def gwasName(found):
    """A row of the GWAS library as the result page names it.  A trait studied in people of several ancestries
    has a set of TFs, and a row, for each."""
    return '%s (%s)' % (SHORT_GWAS_NAMES.get(found['disease'], found['disease']), found['ancestry'])

def logPvalue(pval):
    """The -log10 p-value the result pages plot.  A p-value that rounded to 0 has no logarithm; cap it, or
    the page embeds an Infinity that the browser cannot parse as JSON and the plot does not appear."""
    return -np.log10(pval) if pval > 0 else 10

def setLogpvals(rows):
    """Fill in the logPvalue of rows that lack it: those of results kept before December 2026, when a
    page's first visit wrote it."""
    changed = []
    for row in rows:
        logpval = logPvalue(row.pval)
        if row.logpval != logpval:
            row.logpval = logpval
            changed.append(row)
    if changed:
        with transaction.atomic():
            for row in changed:
                row.save()

def diseasegwas(request, id):
    params  = Params.objects.filter(query=id)
    gwas    = Gwas.objects.filter(query=id)
    setLogpvals(gwas)
    data = serializers.serialize("json", gwas)
    sense='gwas'
    return render(request, 'diseaseresultgwas.html', {'params':params,'gwas':gwas,'id':id, 'data': data, 'sense':sense})

def diseasehpo(request, id):
    params  = Params.objects.filter(query=id)
    disease = Disease.objects.filter(query=id)
    sense='disease'
    setLogpvals(disease)
    data = serializers.serialize("json", disease)
    return render(request, 'diseaseresulthpo.html', {'params':params,'disease':disease,'id':id, 'data': data, 'sense':sense})

def diseasetissueex(request, id):
    params  = Params.objects.filter(query=id)
    tissueex   = TissueEx.objects.filter(query=id)
    sense='tissueex'
    tissueex   = TissueEx.objects.filter(query=id)
    setLogpvals(tissueex)
    data = serializers.serialize("json", tissueex)
    return render(request, 'diseaseresulttissueex.html', {'params':params,'tissueex':tissueex,'id':id, 'data': data, 'sense':sense})

def diseasetissuetar(request, id):
    params     = Params.objects.filter(query=id)
    tissuetar  = TissueTar.objects.filter(query=id)
    sense='tissuetar'
    tissuetar  = TissueTar.objects.filter(query=id)
    setLogpvals(tissuetar)
    data = serializers.serialize("json", tissuetar)
    return render(request, 'diseaseresulttissuetar.html', {'params':params,'tissuetar':tissuetar,'id':id, 'data': data, 'sense':sense})

# The contact form goes from the visitor's browser to FormSubmit, which emails it to the address behind this
# code. The site keeps no mail password and no copy of the message. A new address means a new code: send the
# form once to https://formsubmit.co/<address>, and the confirmation email holds it.
CONTACT_FORM = 'https://formsubmit.co/b118e82ea8023df669f5534f46589bd8'

def contactPage(request, template):
    # FormSubmit is switched on for one name of the site.
    if request.get_host().startswith('www.'):
        return redirect('https://grand.networkmedicine.org' + request.path)
    response = render(request, template, {'contact_form': CONTACT_FORM})
    # FormSubmit reads the site a message comes from in the Referer header, which Django's default policy
    # (same-origin) leaves out. These two pages send the name of the site and nothing more.
    response['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    return response

@require_safe
def about(request):
    return contactPage(request, 'about.html')

@require_safe
def thanks(request):
    return contactPage(request, 'thankyou.html')

ENRICHMENT_TFS = 'src/diseaseEnr/TF_names_v_1.01.csv'

# The GWAS traits and their TFs, written by src/diseaseEnr/gwasAncestry.py: a set for each trait and ancestry.
GWAS_LIBRARY = 'src/diseaseEnr/GWAS_traits.csv'
# The ancestry of the people a trait was studied in, as Table S4 of Lambert et al., Cell, 2018 abbreviates it.
GWAS_ANCESTRIES = {'EU': 'European', 'AS': 'Asian', 'AA': 'African American', 'EU+AA+AS+HA': 'all ancestries'}

def enrichmentTfNames():
    """The human TFs the enrichment tests draw from (Lambert et al., Cell, 2018).  One name in the
    file, PHF19, is followed by a blank, which kept a query from ever matching it."""
    return set(pd.read_csv(ENRICHMENT_TFS, header=None).iloc[:, 0].str.strip())

def enrichDisease(tflist):
    #Read query
    #tflist = pd.read_csv('src/diseaseEnr/sampleTFGWAS.csv',header=None)

    def tfSet(cell):
        """The TFs a cell of one of the data files lists, as a set."""
        return {name.strip() for name in str(cell).split(',') if name.strip()}

    queryTfs = set(tflist.iloc[:, 0])
    # The hypergeometric tests below draw from the 1639 TFs of Lambert et al.
    nQueryTfs = len(queryTfs.intersection(enrichmentTfNames()))

    # 1. GWAS
    #Read TF db
    tfdbgwas = pd.read_csv(GWAS_LIBRARY, keep_default_na=False)

    #Compute p-values
    pvalVec = np.zeros(len(tfdbgwas))
    nCondVec= np.zeros(len(tfdbgwas))
    totPop  = 1639 #total number in population according to Lambert et al, Cell, 2018.
    #totCond = np.zeros()#total number with condition in population
    nSubset = nQueryTfs#size of subset
    #nCond   = #n condition in subset
    for i in range(len(tfdbgwas)):
        totCond       = tfdbgwas['Count'].iloc[i]
        gt            = tfSet(tfdbgwas['TFs'].iloc[i])
        nCond         = len(gt.intersection(queryTfs))
        nCondVec[i]   = nCond
        pvalVec[i]    = stats.hypergeom.sf(nCond - 1,totPop,totCond,nSubset)

    qval = multitest.fdrcorrection(pvalVec)
    qval = qval[1]
    # for i in range(len(tfdbgwas)):
    #     payload = {'disease':tfdbgwas.iloc[i,0] ,'count':tfdbgwas.iloc[i,3],'intersect':nCondVec[i],'pval':round(pvalVec[i],5),'qval':round(qval[i],5)}
    #     r = requests.put('http://localhost:8000/api/v1/gwas/' + str(i+1) + '/', data=payload)
    qval1    = qval
    nCondVec1= nCondVec
    pvalVec1 = pvalVec

    #2. Disease
    tfdbdisease = pd.read_csv('src/diseaseEnr/TF-disease-data_Fig4_disease.csv')

    #Compute p-values
    pvalVec = np.zeros(len(tfdbdisease))
    nCondVec= np.zeros(len(tfdbdisease))
    totPop  = 1639 #total number in population according to Lambert et al, Cell, 2018.
    #totCond = np.zeros()#total number with condition in population
    nSubset = nQueryTfs #size of subset
    #nCond   = #n condition in subset
    for i in range(len(tfdbdisease)):
        totCond       = tfdbdisease.iloc[i,3]
        gt            = tfSet(tfdbdisease.iloc[i, 4])
        nCond         = len(gt.intersection(queryTfs))
        nCondVec[i]   = nCond
        pvalVec[i]    = stats.hypergeom.sf(nCond - 1,totPop,totCond,nSubset)

    qval = multitest.fdrcorrection(pvalVec)
    qval = qval[1]

    #3. Tissue Expression
    tftissueex = pd.read_csv('src/diseaseEnr/TF-tissue-expression.csv')

    #Compute p-values
    pvalVecTE = np.zeros(len(tftissueex))
    nCondVecTE= np.zeros(len(tftissueex))
    totPop  = 1639
    nSubset = nQueryTfs #size of subset
    #nCond   = #n condition in subset
    for i in range(len(tftissueex)):
        totCond       = tftissueex['Cond'].iloc[i]
        gt            = tfSet(tftissueex['TFs'].iloc[i])
        nCond         = len(gt.intersection(queryTfs))
        nCondVecTE[i]   = nCond
        pvalVecTE[i]    = stats.hypergeom.sf(nCond - 1,totPop,totCond,nSubset)

    qvalTE = multitest.fdrcorrection(pvalVecTE)
    qvalTE = qvalTE[1]

    #4. Tissue Expression
    tftissuetar = pd.read_csv('src/diseaseEnr/TF-tissue-target.csv')

    #Compute p-values
    pvalVecTT = np.zeros(len(tftissuetar))
    nCondVecTT= np.zeros(len(tftissuetar))
    totPop  = 1639
    nSubset = nQueryTfs #size of subset
    #nCond   = #n condition in subset
    for i in range(len(tftissuetar)):
        totCond       = tftissuetar['#TFsDifferentiallyTargetingSelectedCategories'].iloc[i]
        gt            = tfSet(tftissuetar['DifferentiallyTargetingTFs'].iloc[i])
        nCond         = len(gt.intersection(queryTfs))
        nCondVecTT[i]   = nCond
        pvalVecTT[i]    = stats.hypergeom.sf(nCond - 1,totPop,totCond,nSubset)

    qvalTT = multitest.fdrcorrection(pvalVecTT)
    qvalTT = qvalTT[1]

    stat1=nQueryTfs
    stat2=len(tflist)
    return qval, pvalVec, tfdbdisease, nCondVec, qval1, pvalVec1, tfdbgwas, nCondVec1, stat1, stat2, qvalTE, pvalVecTE, nCondVecTE, qvalTT, pvalVecTT, nCondVecTT, tftissueex, tftissuetar

def tfEnrichmentResults(tflist):
    """The answer of the TF enrichment tool as plain values, for its result pages and for the API.

    tflist: a table whose first column holds the query's TFs, named as TF_names_v_1.01.csv names them.
    Returns the four tables the tool tests the query against, each a list of rows with the numbers
    unrounded: 'phenotypes' (HPO terms, smallest p-value first), 'gwas', 'tissue_expression' and
    'tissue_targeting' (in the order of their files); 'tfs' is the cell that lists a row's TFs.
    'recognized' is the number of query TFs among the 1639 the tests draw from, 'submitted' the
    number of rows of tflist."""
    qval, pvalVec, tfdb, nCondVec, qval1, pvalVec1, tfdb1, nCondVec1, stat1, stat2, qvalTE, pvalVecTE, nCondVecTE, \
        qvalTT, pvalVecTT, nCondVecTT, tfdbTE, tfdbTT = enrichDisease(tflist)
    indSortP  = np.argsort(pvalVec)
    pvalVec   = pvalVec[indSortP]
    qval      = qval[indSortP]
    nCondVec  = nCondVec[indSortP]
    tfdb      = tfdb.iloc[indSortP]
    name, count, tfs, hpoId = (tfdb.iloc[:,column].values for column in (0, 3, 4, 5))
    phenotypes = [{'disease': name[i], 'count': count[i], 'intersect': nCondVec[i], 'pval': pvalVec[i],
                   'qval': qval[i], 'hpoId': hpoId[i], 'tfs': tfs[i]} for i in range(len(qval))]
    name, ancestry, count, tfs = (tfdb1[column].values for column in ('Trait', 'Ancestry', 'Count', 'TFs'))
    gwas       = [{'disease': name[i], 'ancestry': GWAS_ANCESTRIES[ancestry[i]], 'count': count[i], 'intersect': nCondVec1[i],
                   'pval': pvalVec1[i], 'qval': qval1[i], 'tfs': tfs[i]} for i in range(len(qval1))]
    tissueex   = []
    for i in range(len(qvalTE)):
        tissue = tfdbTE['Tissues'].iloc[i].replace('_',' ')
        tissueLink = 'https://grand.networkmedicine.org/tissues/' + tissue.replace(' ','_') + '_tissue/'
        tissueex.append({'tissue': tissue, 'count': tfdbTE['Cond'].iloc[i], 'intersect': nCondVecTE[i], 'pval': pvalVecTE[i],
                         'qval': qvalTE[i], 'tissueLink': tissueLink, 'tfs': tfdbTE['TFs'].iloc[i]})
    tissuetar  = []
    for i in range(len(qvalTT)):
        tissue = tfdbTT['Tissue'].iloc[i].replace('_',' ')
        tissuetar.append({'tissue': tissue, 'count': tfdbTT['#TFsDifferentiallyTargetingSelectedCategories'].iloc[i],
                          'intersect': nCondVecTT[i], 'pval': pvalVecTT[i], 'qval': qvalTT[i],
                          'tissueLink': 'https://grand.networkmedicine.org/tissues/' + tissue.replace(' ','_') + '_tissue/',
                          'tfs': tfdbTT['DifferentiallyTargetingTFs'].iloc[i]})
    return {'phenotypes': phenotypes, 'gwas': gwas, 'tissue_expression': tissueex, 'tissue_targeting': tissuetar,
            'recognized': stat1, 'submitted': stat2}

def combDf(sparse_matrix_combined,max_display,drugNames,indSort,mode):
    if mode == 'up':
        sparse_matrix_combined = sparse_matrix_combined[:,indSort[0:max_display]]
        drugNamesComb = drugNames[indSort[0:max_display]]
    elif mode == 'down':
        sparse_matrix_combined = sparse_matrix_combined[:,indSort[-max_display:]]
        drugNamesComb = drugNames[indSort[-max_display:]]
    print('Computing combinations !')
    resmatcomb=[]
    for i in range(max_display-1):
        cosDistComb = cosine_similarity(np.transpose(sparse_matrix_combined[:,i]), np.transpose(sparse_matrix_combined[:,i+1:]))
        resmatcomb  = np.concatenate((resmatcomb,cosDistComb.flatten()))
    newcols=[]
    drug1,drug2=[],[]
    for i in range(max_display):
        for j in range(i+1,max_display):
            newcols.append(drugNamesComb.iloc[i] + '_' + drugNamesComb.iloc[j])
            drug1.append(drugNamesComb.iloc[i])
            drug2.append(drugNamesComb.iloc[j])
    resdfcomb=pd.DataFrame(data=resmatcomb, columns=['cosine'], index=newcols)
    resdfcomb['drug1']=drug1
    resdfcomb['drug2']=drug2
    resdfcomb['abscosine']=np.abs(resdfcomb['cosine'])
    resdfcomb = resdfcomb.sort_values(by=['abscosine'])
    print(resdfcomb)
    return resdfcomb

# What the CLUEreg page says of the version in use: when its database or its statistics last changed, and
# what the database holds (the matrices src/cluereg/data/sparse_cmapreg*.npz).  Change this with them.
CLUEREG = {'version': 'December 2026', 'compounds': 19812, 'tfs': 644, 'genes': 12282}

_drugDatabase = {}
_clueregNames = {}
_pageCompounds = {}

# How many names each database of CLUEreg holds: its matrix keeps them twice, targeted more and
# targeted less, one half under the other.
GENE_NAMES = 12282
TF_NAMES = 644


def drugDatabase(gene):
    """The drug matrix, the names of its rows and the drug list.  They are the same for every
    query, so read them from disk once per worker.  None of python's sparse libraries allow
    storing colnames and rownames so they have to be maintained separately.  Callers must not
    change what this returns: mask or copy it instead."""
    if gene not in _drugDatabase:
        print('Reading drug database')
        if gene==1:
            sparse_matrix = scipy.sparse.load_npz('src/cluereg/data/sparse_cmapreg.npz')
            genNames      = pd.read_csv('src/cluereg/data/geneNames.csv',header=None) #'geneNames.csv'
        elif gene==0:
            sparse_matrix = scipy.sparse.load_npz('src/cluereg/data/sparse_cmapregtf.npz')
            genNames      = pd.read_csv('src/cluereg/data/tfNames.csv',header=None) #'geneNames.csv'
        drugDF = pd.read_csv('src/cluereg/data/drugNamesAug.csv', header=0,index_col=0)
        # The cosine similarity is computed against the up and down halves added together.
        half = GENE_NAMES if gene==1 else TF_NAMES
        _drugDatabase[gene] = (sparse_matrix, sparse_matrix[:half,:] + sparse_matrix[half:,:], genNames, drugDF)
    return _drugDatabase[gene]

def pageCompounds():
    """The PubChem id of each compound that has a page of its own, as the database holds it after
    migration 0291: one identifier per compound, where the Drug Repurposing Hub and CLUE describe the
    same molecule.  The result tables of CLUEreg show it in place of CLUE's, so that a compound is
    given the same identifier wherever the site names it; the compounds without a page keep CLUE's,
    the only one there is for them."""
    if not _pageCompounds:
        _pageCompounds.update(Drugdesc.objects.values_list('pert_iname', 'pubchem_cid'))
    return _pageCompounds

def clueregNames(gene):
    """The names CLUEreg's database holds: its Ensembl gene ids, or the symbols of its TFs.  Only the
    names, so that the Validate button of the form does not wait for the matrices to be read."""
    path = 'src/cluereg/data/geneNames.csv' if gene == 1 else 'src/cluereg/data/tfNames.csv'
    if path not in _clueregNames:
        _clueregNames[path] = set(pd.read_csv(path, header=None).iloc[:, 0])
    return _clueregNames[path]

def markedNames(genNames,sampleGenesUp,sampleGenesDown):
    """Two lists of names as the database sees them: 1 at each of its names that the up list holds,
    and the same for the down list."""
    intersectUp     = np.array(np.isin(genNames,sampleGenesUp).ravel(), dtype=int)
    intersectDown   = np.array(np.isin(genNames,sampleGenesDown).ravel(), dtype=int)
    return intersectUp, intersectDown

def overlapAndCosine(intersectUp,intersectDown,sparse_matrix,sparse_matrix_combined):
    """The two scores of a query against each compound of a database: the columns of sparse_matrix,
    and of sparse_matrix_combined, its two halves added.  The database may be a visitor's own
    compound (owncompound.py), which is then scored by the same arithmetic as the others."""
    intersectUpOv   = np.concatenate([intersectUp, intersectUp])
    intersectDownOv = np.concatenate([intersectDown, intersectDown])

    # Compute overlap
    overlap         = intersectDownOv * sparse_matrix -intersectUpOv * sparse_matrix

    # Compute cosine similarity
    inputSig = intersectUp-intersectDown
    cosDist  = cosine_similarity(inputSig.reshape(1,-1), sparse_matrix_combined.transpose())
    cosDist  = cosDist.transpose()
    cosDist  = np.concatenate( cosDist, axis=0 )
    return overlap, cosDist

def enrichCmapReg(gene,sampleGenesUp,sampleGenesDown,brd,max_display,combin):
    # init variables
    resdfcombup, resdfcombdown = [],[]
    #db         = pd.read_csv('cmapreg.csv', header=None,dtype=np.float64)
    sparse_matrix, sparse_matrix_combined, genNames, drugDF = drugDatabase(gene)
    drugNames = drugDF.iloc[:,0]

    print(str(len(sampleGenesUp)) + ' Genes are Up')
    print(str(len(sampleGenesDown)) + ' Genes are Down')

    # Construct input vector
    print('Computing enrichment score to ' + str(len(drugNames)) + ' drugs')
    intersectUp, intersectDown = markedNames(genNames,sampleGenesUp,sampleGenesDown)
    overlap, cosDist           = overlapAndCosine(intersectUp,intersectDown,sparse_matrix,sparse_matrix_combined)

    # Print results
    indSort  = np.argsort(overlap)

    max_display=20 # combinations between the first 20 drugs
    if combin=='on':
        if brd==False:
            # Compute combinations
            resdfcombup   = combDf(sparse_matrix_combined,max_display,drugNames,indSort,mode='up')
            resdfcombdown = combDf(sparse_matrix_combined,max_display,drugNames,indSort,mode='down')  

	# Stats about query
    stat1=len(sampleGenesUp)
    stat2=len(sampleGenesDown)
    stat3=np.count_nonzero(intersectUp)
    stat4=np.count_nonzero(intersectDown)
    if brd=='on':
        indBrd=[False if d[0:4]=='BRD-' else True for d in drugNames]
        drugNames= drugNames[indBrd].copy()
        drugNames.index=list(range(0,len(drugNames)))
        cosDist  = cosDist[indBrd]
        overlap  = overlap[indBrd]
        indSort  = np.argsort(overlap)
        drugDF   = drugDF.iloc[indBrd]
        sparse_matrix_combined = sparse_matrix_combined[:,indBrd]
        if combin=="on":
            # Compute combinations
            resdfcombup   = combDf(sparse_matrix_combined,max_display,drugNames,indSort,mode='up')
            resdfcombdown = combDf(sparse_matrix_combined,max_display,drugNames,indSort,mode='down')  
    return drugNames, cosDist, overlap, indSort, stat1, stat2, stat3, stat4, drugDF, resdfcombup, resdfcombdown

def zScore(cosine, nulls):
    """Where a cosine sits in what random queries give for the same compound: its distance from their
    mean in standard deviations.  It says the same as the P-value, on a scale that keeps telling the
    strong results apart once the P-value has reached the smallest value the null table can show.
    A compound whose random cosines are all the same value has no scale to measure against, and then
    no z-score."""
    if len(nulls) < 2:
        return None
    spread = float(np.std(nulls, ddof=1))
    if not spread or not np.isfinite(spread):
        return None
    return round((cosine - float(np.mean(nulls))) / spread, 2)

def compoundFacts(drugDF, place, name):
    """What a result table says about a compound beside its scores: its Broad identifier, its structure
    and its PubChem id.  CLUE writes -666 where it has no value, and the table shows nothing there; a
    compound with a page of its own takes the identifier of that page (compounds.py)."""
    row = drugDF.iloc[place]
    return {'altid':            compounds.shown(row.iloc[1]),
            'inchi_key_prefix': compounds.shown(row.iloc[5]),
            'inchi_key':        compounds.shown(row.iloc[6]),
            'canonical_smiles': compounds.shown(row.iloc[7]),
            'pubchem_cid':      compounds.shown(pageCompounds().get(name, row.iloc[8]))}


def clueregResults(gene,sampleUp,sampleDown,brd,max_display,combin,own=None):
    """The answer of a CLUEreg query as plain values, for its result pages and for the API.

    Returns 'similar', the compounds whose signature the query resembles, and 'reverse', the ones
    that reverse it: max_display of each, best first, each a dict of the fields of a result row
    (orig, drug, cosine, pval, tval, overlap, the identifiers of the compound, and qval).  Also
    'combup' and 'combdown', the tables of combinations ([] unless asked for), 'stats', the four
    counts enrichCmapReg gives for the query, and 'searched', the number of compounds it was
    compared with.

    own: a visitor's own compound, as its list of names with high targeting and its list of names
    with low targeting, converted as the query's are.  The answer then has 'own', what
    owncompound.score finds for it, with 'upin' and 'downin', the lengths of the two lists."""
    drugNames, cosDist, overlap, indSort, stat1, stat2, stat3, stat4, drugDF, resdfcombup, resdfcombdown = \
               enrichCmapReg(gene,sampleUp,sampleDown,brd,max_display,combin)
    if gene==0:
        name='resDfTF'
    elif gene==1:
        name='resDfGene'
    # Null distributions of the drugs each table lists, in the order it lists
    # them: the Up table below shows indSort[i] and the Down table indSort[-1-i],
    # so the rows of the Down table run backwards through the end of indSort.
    # drugDF still holds each drug's place in the drug list after the BRD-
    # compounds have been dropped (brd='on'), so go through it, not indSort,
    # which counts the drugs that are left. Row 0 of the file is the header.
    drugRow    = np.asarray(drugDF.index)+1
    upRows     = np.append(drugRow[indSort[0:max_display]],0)
    downRows   = np.append(drugRow[indSort[-max_display:][::-1]],0)
    # load pvals
    pvalDfUp   = loadPvals(upRows,name)
    pvalDfDown = loadPvals(downRows,name)
    # load tvals
    tvalDfUp   = loadPvals(upRows,name,how='tau')
    tvalDfDown = loadPvals(downRows,name,how='tau')
    # As arrays: a row of a table this wide, taken as a pandas Series for every result row,
    # cost more time than the rest of the query.
    pvalUp, pvalDown = pvalDfUp.to_numpy(), pvalDfDown.to_numpy()
    tvalUp, tvalDown = tvalDfUp.to_numpy(), tvalDfDown.to_numpy()
    pvalsUp,pvalsDown=[],[]
    rowsUp,rowsDown=[],[]
    for i in range(max_display):
        drug = {}
        currDrugName = drugNames[indSort[i]]
        drug['orig']    = currDrugName
        drug['drug']    = currDrugName[0].upper() + currDrugName[1:]
        drug['cosine']  = round(cosDist[indSort[i]],4)
        drug['pval']    = np.sum( pvalUp[i,:] >= drug['cosine'] )/pvalUp.shape[1]
        drug['zval']    = zScore(drug['cosine'], pvalUp[i,:])
        pvalsUp.append(drug['pval'])
        drug['tval']    = round(np.sum( tvalUp[i,:] >= drug['cosine'] )/tvalUp.shape[1],4)
        drug['overlap'] = overlap[indSort[i]]
        drug.update(compoundFacts(drugDF, indSort[i], currDrugName))
        rowsUp.append(drug)
        drug = {}
        currDrugName = drugNames[indSort[-1-i]]
        drug['orig']    = currDrugName
        drug['drug']    = currDrugName[0].upper() + currDrugName[1:]
        drug['cosine']  = round(cosDist[indSort[-1-i]],4)
        drug['pval']    = np.sum( pvalDown[i,:] <= drug['cosine'] )/pvalDown.shape[1]
        drug['zval']    = zScore(drug['cosine'], pvalDown[i,:])
        drug['tval']    = round(np.sum( tvalDown[i,:] <= drug['cosine'] )/tvalDown.shape[1],4)
        pvalsDown.append(drug['pval'])
        drug['overlap'] = overlap[indSort[-1-i]]
        drug.update(compoundFacts(drugDF, indSort[-1-i], currDrugName))
        rowsDown.append(drug)
    # False discovery rate over every compound the query searched, not only the ones
    # it shows: take each compound's p-value, correct them together, and keep the ones
    # the result rows need.  The two directions are separate questions, so each is
    # corrected on its own.  Without the p-value array, correct over the rows shown.
    roundedCos = np.round(cosDist,4)
    everyPvals = {}
    for rows, sense, shown, pvalsShown in ((rowsUp, 'similar', indSort[0:max_display], pvalsUp),
                                           (rowsDown, 'reverse', indSort[-max_display:][::-1], pvalsDown)):
        everyPval = everyPvals[sense] = allPvals(name, np.asarray(drugDF.index), roundedCos, sense)
        if everyPval is None:
            qvals = multitest.fdrcorrection(pvalsShown)[1]
        else:
            qvals = multitest.fdrcorrection(everyPval)[1][shown]
        for i in range(max_display):
            rows[i]['qval'] = round(qvals[i],4)
    answer = {'similar': rowsUp, 'reverse': rowsDown, 'combup': resdfcombup, 'combdown': resdfcombdown,
              'stats': (stat1, stat2, stat3, stat4), 'searched': len(cosDist)}
    if own is not None:
        # Against the whole database for tau, as the null tables are, also when the search leaves
        # the BRD- compounds out; the rank and the q-value are among the compounds searched.
        profiles, genNames  = drugDatabase(gene)[1:3]
        queryUp, queryDown  = markedNames(genNames,sampleUp,sampleDown)
        ownUp, ownDown      = markedNames(genNames,own[0],own[1])
        answer['own'] = owncompound.score(ownUp, ownDown, queryUp, queryDown, profiles,
                                          owncompound.randomQueries(gene, len(genNames)),
                                          overlap, everyPvals, overlapAndCosine)
        answer['own'].update(upin=len(own[0]), downin=len(own[1]))
    return answer

def nullTableLines(path):
    """Where each line of a null table starts, from the index src/cluereg/lib/index_null_tables.py
    writes next to it; None if there is no index or it was made from another version of the table."""
    try:
        index = np.load(path + '.lines.npz')
    except FileNotFoundError:
        return None
    table = os.stat(path)
    if int(index['size']) != table.st_size or int(index['mtime_ns']) != table.st_mtime_ns:
        print('CLUEreg: ' + path + '.lines.npz does not match the table, reading the whole table', file=sys.stderr)
        return None
    return index['offsets']

def searchRows(nulls,rows,target,side):
    """For each of the given rows of the sorted array nulls, where its own target would go.

    side 'left' gives the first place the row reaches the target, 'right' the first place it passes
    it, as np.searchsorted does for one row.  Binary-searches every row at once: about fourteen
    gathers instead of reading the whole 1.6 GB array."""
    lo = np.zeros(len(rows), dtype=np.int64)
    hi = np.full(len(rows), nulls.shape[1], dtype=np.int64)
    while (lo < hi).any():
        act    = lo < hi
        mid    = (lo + hi) // 2
        v      = nulls[rows[act], mid[act]]
        before = (v < target[act]) if side == 'left' else (v <= target[act])
        lo[act] = np.where(before, mid[act] + 1, lo[act])
        hi[act] = np.where(before, hi[act], mid[act])
    return lo

def allPvals(name,drugRows,cosines,sense):
    """The p-value of every compound the query searched, for the false discovery rate.

    Each compound's null row holds the scores of 10000 random gene sets against it, sorted, so its
    p-value is the share of them at or beyond the compound's score: at or above it for the compounds a
    query resembles, at or below it for the ones it reverses.  drugRows gives each searched compound's
    row in the table (the unnamed BRD- compounds are left out of the search but not of the table) and
    cosines its score, rounded as the result rows round it.  Returns None if the array
    src/cluereg/lib/index_null_tables.py writes is missing or was made from another version of the
    table, and the caller then corrects over the compounds it shows instead of over all of them."""
    path = 'data/'+name+'.csv'
    if nullTableLines(path) is None or not os.path.exists(path + '.values.npy'):
        return None
    nulls = np.load(path + '.values.npy', mmap_mode='r')
    if len(drugRows) != len(cosines) or nulls.shape[0] <= drugRows.max():
        print('CLUEreg: ' + path + '.values.npy has ' + str(nulls.shape[0]) + ' rows, the query searched '
              + str(len(cosines)) + ' compounds up to row ' + str(drugRows.max())
              + '; correcting over the compounds shown', file=sys.stderr)
        return None
    ntrials = nulls.shape[1]
    target  = np.asarray(cosines, dtype=np.float64)
    if sense == 'similar':
        return (ntrials - searchRows(nulls, drugRows, target, 'left')) / ntrials
    return searchRows(nulls, drugRows, target, 'right') / ntrials

def loadPvals(includedIndex,name,how='pval'):
    # One row of null values per drug. includedIndex holds the drugs' row numbers in the
    # file (row 0 being the header), in the order the results table shows them, while
    # read_csv returns the rows it keeps in file order: reorder them to match, or every
    # drug is given another drug's p-values.
    if how=='pval':
        addStr=''
    elif how=='tau':
        addStr='Tau'
    path      = 'data/'+name+addStr+'.csv'
    drugRows  = [i for i in includedIndex if i != 0]  # 0 is the header, kept by read_csv
    fileOrder = sorted(drugRows)
    lines     = nullTableLines(path)
    if lines is not None:
        # The tables are 1 to 6 GB: read only the header and the drugs' lines, in file order,
        # and parse them as read_csv parses the file when told to skip all other lines.
        with open(path, 'rb') as f:
            text = []
            for i in [0] + fileOrder:
                f.seek(lines[i])
                text.append(f.read(lines[i+1] - lines[i]))
        a = pd.read_csv(BytesIO(b''.join(text)), index_col=0)
    else:
        # Lines in a null table: the header and one row per drug of the drug list.
        ndrugs = len(pd.read_csv('src/cluereg/data/drugNamesAug.csv',usecols=[0]))+1
        keep   = set(includedIndex)
        a = pd.read_csv(path,index_col=0,skiprows=[i for i in range(ndrugs) if i not in keep])
    a         = a.iloc[[fileOrder.index(i) for i in drugRows]]
    return a

def buildNxGraph(nodes,edges,brd):
    """Size the nodes of a drawing by their betweenness centrality, weighted when the edges are."""
    G = nx.Graph()
    G.add_nodes_from(nodes['id'])
    if brd=='on':
        G.add_weighted_edges_from(zip(edges['from'], edges['to'], edges['value']))
        nodesbs = nx.betweenness_centrality(G, weight='weight')
    else:
        G.add_edges_from(zip(edges['from'], edges['to']))
        nodesbs = nx.betweenness_centrality(G)
    nodes['value']=list(nodesbs.values())
    return nodes

# How many points a volcano plot draws at most, and what the page says where there is no plot.
VOLCANO_POINTS = 6000
NO_VOLCANO = ('This network has no set of networks like it to be compared with, so the plot of targeting '
              'differences is only drawn for the aggregate tissue, cancer and PUMA networks. The '
              '<a class="text-decoration-none" href="/networks/comparison/">network comparison</a> tab compares '
              'any two networks.')


def volcanoes(df, key, other=None):
    """What the two volcano plots of a targeting tab draw, as the page's context holds it.

    df, key: the network of the page and its object key.  other: (df, key) of a second network, when
    the tab compares two.  The dicts are passed to the page twice, once for the sentence under each
    plot and once as JSON for the canvas."""
    page = {}
    try:
        for side, names, sums, those in (('gene', df.columns, df.sum(axis=0), None if other is None else
                                          (other[0].columns, other[0].sum(axis=0), other[1])),
                                         ('tf', df.index, df.sum(axis=1), None if other is None else
                                          (other[0].index, other[0].sum(axis=1), other[1]))):
            found = targeting.plot(np.asarray(names), np.asarray(sums), key, how=side,
                                   symbols=geneSymbols if side == 'gene' else None, other=those,
                                   most=VOLCANO_POINTS)
            page['%svolcano' % side] = found
            page['%svolcanojson' % side] = json.dumps(found) if found else ''
    except Exception as problem:      # a plot is never worth a page that does not open
        print('GRAND: no volcano for %s: %s' % (key, str(problem)[:300]), file=sys.stderr)
        return {}
    if not page.get('genevolcano') and not page.get('tfvolcano'):
        page['novolcano'] = NO_VOLCANO
    return page


def computetargeting(df,absvaltartf,topbottomtartf,nedgestartf,how,tfgenesel,geneform,goform,gwasform,modality='compute',
                     tfsel='nosel',tfform=''):
    found,ngwas,ngenesfound='',0,0
    if modality == 'compute':
        if how=='gene':
            # compute gene targeting descending order
            tftarscore=df.sum(axis=0).sort_values(axis=0,ascending=False)
        elif how=='tf':
            # compute tf targeting descending order
            tftarscore=df.sum(axis=1).sort_values(axis=0,ascending=False)
    elif modality=='precompute':
        print(df)
        tftarscore = df.sort_values(axis=0,ascending=False,by=df.columns[1])
        tftarscore = tftarscore.drop(labels='Unnamed: 0',axis=1)
    # zscore
    tftarscore = (tftarscore - tftarscore.mean())/tftarscore.std(ddof=0)
    if modality == 'compute':
        tftarscore=pd.DataFrame(data=tftarscore,columns=['tar'])
    elif modality=='precompute':
        tftarscore.columns=['tar']
    tftarscore = tftarscore.reset_index()
    if how=='gene':
        tftarscore,found,ngwas,ngenesfound=selectgenestar(tftarscore,tfgenesel,geneform,goform,gwasform)
    elif how=='tf':
        tftarscore,found,ngwas,ngenesfound=selecttfstar(tftarscore,tfsel,tfform)
    if absvaltartf==False:
        if topbottomtartf=='Largest':
            tftarscore=tftarscore.iloc[0:nedgestartf]
        elif topbottomtartf=='Smallest':
            tftarscore=tftarscore.iloc[-nedgestartf:]
    elif absvaltartf=='on':
        tftarscore['abstar'] = np.abs(tftarscore['tar'])
        tftarscore=tftarscore.sort_values(by='abstar',ascending=False)
        if topbottomtartf=='Largest':
            tftarscore=tftarscore.iloc[0:nedgestartf]
        elif topbottomtartf=='Smallest':
            tftarscore=tftarscore.iloc[-nedgestartf:]
    return tftarscore, found, ngwas, ngenesfound

def selectgenes(df,tfgenesel,geneform,tfform,goform,gwasform,radius=0):
    """The part of a network a visitor asked for: by gene, by regulator, by GO term or by GWAS trait,
    and, for a gene or a regulator, the network within `radius` steps of it (neighbourhood.py)."""
    found,ngwas, ngenesfound='',0,0
    if tfgenesel=='by gene':
        geneform=[gene.strip() for gene in geneform.splitlines() if gene.strip()]
        ngwas = len(geneform)
        try:
            # A name typed the way the network spells it is kept as it is (known); the others are
            # looked up, so a symbol finds its Ensembl ID and an older symbol its current one.
            if df.columns[0][0:4]=='ENSG':
                geneform = convertGenelist(geneform,how='ens',known=df.columns)
            else:
                geneform = convertGenelist(geneform,known=df.columns)
            found='found'
        except:
            print('no intersection')
        intergenes=np.intersect1d(geneform,df.columns)
        ngenesfound = intergenes.size
        if intergenes.size > 0:
            found='found'
            if radius > 0:
                df,_,_ = neighbourhood.around(df,genes=intergenes,radius=radius)
            else:
                df=df.loc[:,intergenes]
    elif tfgenesel=='by tf':
        # Regulators are matched by the names typed, as they always were: they are not looked up
        # at mygene.info, which knows no miRNA names.
        tfform=[tf.strip() for tf in tfform.splitlines() if tf.strip()]
        ngwas = len(tfform)
        intertfs=np.intersect1d(tfform,df.index)
        ngenesfound = intertfs.size
        if intertfs.size> 0:
            found='found'
            if radius > 0:
                df,_,_ = neighbourhood.around(df,regulators=intertfs,radius=radius)
            else:
                df=df.loc[intertfs]
    elif tfgenesel=='by GO':
        goform=str.split(goform,'\r\n')
        try:
            gobp  = Gobp.objects.get(goid=goform[0])
            found='found'
            genelist=str.split(gobp.genelist,',')
            if df.columns[0][0:4]=='ENSG':
                genelist = convertGenelist(genelist,how='ens')
            ngwas = len(genelist)
            intergo=np.intersect1d(genelist,df.columns)
            ngenesfound = intergo.size
            if intergo.size > 0:
                found='found'
                df=df.loc[:,intergo]
        except:
            print('no intersection')
    elif tfgenesel=='by GWAS':
        gwasform=str.split(gwasform,'\r\n')
        try:
            print(gwasform[0])
            gwascata  = Gwascata.objects.get(term=gwasform[0])
            found='found'
            genelist=str.split(gwascata.genelist,',')
            if df.columns[0][0:4]=='ENSG':
                genelist = convertGenelist(genelist,how='ens')
            ngwas = len(genelist)
            intergo=np.intersect1d(genelist,df.columns)
            ngenesfound = intergo.size
            if intergo.size > 0:
                found='found'
                df=df.loc[:,intergo]
        except:
            print('no intersection')
    return df, found, ngwas, ngenesfound

# The motif prior the 150 pancreatic cancer networks of the netbook were built from.  It is kept
# with the netbook, in the netzoo bucket, where the entry of these networks links it.
PANCREAS_NETBOOK_MOTIF = 'netbooks/netZooR/lioness_tcga_targeting_netbook/motif_prior.txt'

# The files the pages read are in the granddb bucket, but for these, which are public files of
# another bucket: file -> (bucket, region).
ELSEWHERE = {PANCREAS_NETBOOK_MOTIF: ('netzoo', 'us-east-2')}

def bucketOf(object_key):
    """A client to read a file with, and the bucket the file is in.  A public file of another
    bucket is read without the server's credentials, which are for granddb."""
    if object_key in ELSEWHERE:
        name, region = ELSEWHERE[object_key]
        return boto3.client('s3', region_name=region, config=Config(signature_version=UNSIGNED)), name
    return boto3.client('s3'), 'granddb'

def fetchNetwork(object_key,how='net',sexind=[],keep=False):
    """A file of the bucket as a table: a network or an expression table (how 'net'), the edges of
    a motif (how 'motif') or targeting scores (how 'sig').  keep: the file is a network that pages
    draw, and the server keeps a copy of it once read (netcache.py); the bucket is asked each time
    whether its file is still the one the copy was made from."""
    client, bucket_name = bucketOf(object_key)
    kept = keep and how=='net' and len(sexind) == 0 and netcache.on()
    if kept:
        df = netcache.read(object_key, netcache.version(client.head_object(Bucket=bucket_name, Key=object_key)))
        if df is not None:
            return df
    csv_obj = client.get_object(Bucket=bucket_name, Key=object_key)
    body = csv_obj['Body']
    if object_key[-3:]=='.h5':
        # pandas reads this format from a file: the bytes go to one of this request's own, so that
        # two requests for the same network do not share it.
        handle, path = tempfile.mkstemp(suffix='.h5')
        try:
            with os.fdopen(handle, 'wb') as out:
                for chunk in body.iter_chunks(2**20):
                    out.write(chunk)
            df = pd.read_hdf(path)
        finally:
            os.remove(path)
    else:
        # The file's bytes go to the parser as they are: a decoded copy of a 350 MB network, and the
        # text buffer made from it, took six times the room.
        csv_bytes = body.read()
    if how=='net':
        if object_key[-3:]=='.h5':
            pass
        elif (object_key in ['cancer/colon_cancer/cancer_colon_expression_tcga.txt','cancer/colon_cancer/cancer_colon_expression_geo.txt','cancer/pancreas_cancer/pdac_expression_sd_log_04.txt']) | (str.split(object_key,'_')[0] == 'cancer/aggnets/expression/expression') | (str.split(object_key,'_')[0] == 'cancer/aggnets/expression/recount3'):
            df = pd.read_csv(BytesIO(csv_bytes),index_col=0,sep='\t')  
        else:
            df = pd.read_csv(BytesIO(csv_bytes),index_col=0,sep=',')
            if len(sexind) != 0:
                df=df.iloc[:,sexind]
    elif how=='motif':
        if str.split(object_key,'_')[-2] == 'otter':
            # The motif of an OTTER network is a table with the genes in the rows and the
            # regulators in the columns: an edge goes from the column to the row.
            df = pd.read_csv(BytesIO(csv_bytes), sep=',',index_col=0)
            df = df.stack().dropna().reset_index()
            df.columns = ['target','source','value']
            df = df[['source','target','value']]
        else:
            df = pd.read_csv(BytesIO(csv_bytes), sep='\t', header=None)
            df.columns=['source','target','value']
    elif how=='sig':
        df = pd.read_csv(BytesIO(csv_bytes),index_col=1,sep=',')
    if kept:
        netcache.write(object_key, netcache.version(csv_obj), df)
    return df

def selectgenestar(genetarscore,tfgenesel,geneform,goform,gwasform):
    found,ngwas,ngenesfound='',0,0
    if tfgenesel=='by gene':
        geneform=[gene.strip() for gene in geneform.splitlines() if gene.strip()]
        ngwas = len(geneform)
        try:
            # as in selectgenes: a name typed the way the network spells it is kept as it is
            if genetarscore.iloc[0,0][0:4]=='ENSG':
                geneform = convertGenelist(geneform,how='ens',known=genetarscore.iloc[:,0])
            else:
                geneform = convertGenelist(geneform,known=genetarscore.iloc[:,0])
            found='found'
        except:
            print('no intersection')
        intergenes=np.intersect1d(geneform,genetarscore.iloc[:,0])
        ngenesfound = intergenes.size
        if intergenes.size > 0:
            genetarscore = genetarscore.loc[genetarscore.iloc[:,0].isin(intergenes)]
    elif tfgenesel=='by GO':
        goform=str.split(goform,'\r\n')
        try:
            gobp  = Gobp.objects.get(goid=goform[0])
            found='found'
            genelist=str.split(gobp.genelist,',')
            if genetarscore.iloc[0,0][0:4]=='ENSG':
                genelist = convertGenelist(genelist,how='ens')
            else:
                genelist = convertGenelist(genelist)
            ngwas = len(genelist)
            intergo=np.intersect1d(genelist,genetarscore.iloc[:,0])
            ngenesfound = intergo.size
            if intergo.size > 0:
                found='found'
                genetarscore = genetarscore.loc[genetarscore.iloc[:,0].isin(intergo)]
        except:
            print('no intersection')
            found='not found'
    elif tfgenesel=='by GWAS':
        gwasform=str.split(gwasform,'\r\n')
        try:
            print(gwasform[0])
            gwascata  = Gwascata.objects.get(term=gwasform[0])
            found='found'
            genelist=str.split(gwascata.genelist,',')
            if genetarscore.iloc[0,0][0:4]=='ENSG':
                genelist = convertGenelist(genelist,how='ens')
            else:
                genelist = convertGenelist(genelist)
            ngwas = len(genelist)
            intergo=np.intersect1d(genelist,genetarscore.iloc[:,0])
            ngenesfound = intergo.size
            if intergo.size > 0:
                found='found'
                genetarscore = genetarscore.loc[genetarscore.iloc[:,0].isin(intergo)]
        except:
            print('no intersection')
            found='not found'
    return genetarscore, found, ngwas, ngenesfound

def selecttfstar(tftarscore,tfsel,tfform):
    """The rows of a targeting table of regulators that a visitor asked for by name.

    Regulators are matched by the names typed, as in selectgenes: they are not looked up at
    mygene.info, which knows no miRNA names."""
    if tfsel!='by tf':
        return tftarscore,'',0,0
    wanted = [name.strip() for name in tfform.splitlines() if name.strip()]
    nasked = len(wanted)
    found = np.intersect1d(wanted,tftarscore.iloc[:,0])
    if found.size==0:
        return tftarscore,'not found',nasked,0
    return tftarscore.loc[tftarscore.iloc[:,0].isin(found)],'found',nasked,found.size


def mapObjectkey(slug,modality='network',how='',sex=''):
    """What a network id refers to: its S3 key, the page it belongs to and the sample's
    attributes. The id comes straight from the URL, so a mistyped, truncated or stale one
    must give a missing page rather than a server error: a slug that matches no record
    raises Http404. IndexError covers ids with too few '_'-separated parts."""
    try:
        return _mapObjectkey(slug,modality=modality,how=how,sex=sex)
    except (ObjectDoesNotExist, IndexError, UnboundLocalError):
        raise Http404('unknown network id: ' + slug)


def _mapObjectkey(slug,modality='network',how='',sex=''):
    if slug.startswith(lungsets.PREFIX):
        # the lung networks built separately for men and for women: their sets say where their files are
        return lungsets.where(slug, modality)
    regnetdisp='Transcription factor'
    dict_tiss = {'LUAD': 'lung', 'LUSC': 'lungsquamous', 'KIRC':'kidney', 'PAAD':'pancreas', 'PRAD':'prostate', 'SKCM':'skin', 'STAD': 'stomach', 'LIHC':'liver', 'BRCA':'breast', 'COAD':'colon'}
    attr1,attr2,attr3,attr4,attr11,attr12,attr13,attr14,fid,mid='','','','','','','','','',''
    if len(slug.split('_')) > 2:
        slugsplit = slug.split('_')[2] 
    else:
        slugsplit = ''
    if slug[0:3]=='ACH': #cell lines
        slug = str.replace(slug,'_','-')
        cellsample   = Cellsample.objects.get(depmap=slug) 
        attr1=cellsample.cclename
        attr2=cellsample.sex
        attr3=cellsample.disease
        attr4=cellsample.subtype
        attr11,attr12,attr13,attr14='Cell name','Donor sex','Disease','Subtype'
        backpage = 'cell/' +  cellsample.cleannamedis
        object_key = 'cells/networks/ccle/' + slug + '.csv'
        ssagg='Single sample'
        categorynet='Cell lines'
        if modality=='expression':
            object_key='cells/expression/CCLE_expression_withinSample.csv'
    elif slug[0:4]=='GTEX': # single sample tissues
        newslug=slug.replace('_','-')
        ssagg='Single sample'
        categorynet='Tissues'
        tissuesample   = Tissuesample.objects.get(sampleid=newslug) 
        attr1  = tissuesample.tissueid
        attr2  = tissuesample.gender
        attr3  = tissuesample.age
        attr4  = tissuesample.subjectid
        attr11 = 'Tissue'
        attr12 = 'Donor Gender'
        attr13 = 'Donor age'
        attr14 = 'Subject'
        backpage= 'tissues/' + tissuesample.grdid
        if modality=='network':
            object_key = 'tissues/networks/lioness/singleSample/' + tissuesample.grdid + '_sample_' + newslug + '.csv'
        elif modality=='expression':
            a=tissuesample.grdid.split('_')
            a=a[:-1]
            c='_'.join([d.capitalize() for d in a])
            if c == 'Muscle_Skeletal':   # the expression file is named Skeletal_Muscle.csv
                c = 'Skeletal_Muscle'
            object_key = 'tissues/expression/' + c + '.csv'
        elif modality=='motif':
            object_key = 'tissues/motif/tissues_motif.txt'
    elif slug + '.csv' in ['Adipose_Subcutaneous.csv','Adipose_Visceral.csv','Adrenal_Gland.csv','Artery_Aorta.csv','Artery_Coronary.csv','Artery_Tibial.csv','Brain_Basal_Ganglia.csv','Brain_Cerebellum.csv','Brain_Other.csv','Breast.csv','Colon_Sigmoid.csv','Colon_Transverse.csv','Esophagus_Mucosa.csv','Esophagus_Muscularis.csv','Fibroblast_Cell_Line.csv','Gastroesophageal_Junction.csv','Heart_Atrial_Appendage.csv','Heart_Left_Ventricle.csv','Intestine_Terminal_Ileum.csv','Kidney_Cortex.csv','Liver.csv','Lung.csv','Lymphoblastoid_Cell_Line.csv','Minor_Salivary_Gland.csv','Ovary.csv','Pancreas.csv','Pituitary.csv','Prostate.csv','Skeletal_Muscle.csv','Skin.csv','Spleen.csv','Stomach.csv','Testis.csv','Thyroid.csv','Tibial_Nerve.csv','Uterus.csv','Vagina.csv','Whole_Blood.csv']: # tissues
        ssagg='Aggregate'
        if slug + '.csv' == 'Fibroblast_Cell_Line.csv':
            categorynet='Cell lines'
            backpage='cell/fibroblast_gtex'
        elif slug + '.csv' == 'Lymphoblastoid_Cell_Line.csv':
            categorynet='Cell lines'
            backpage='cell/lcl'
        else:
            categorynet='Tissues'
            cellsample   = Tissuelanding.objects.get(awsname=slug, tool='PANDA') 
            cellsample = Tissue.objects.get(tissuename=cellsample.tissue)
            backpage = 'tissues/' + cellsample.tissue + '_tissue'
        if modality == 'network':
            object_key = 'tissues/networks/' + slug + '.csv'
        elif modality=='expression':
            object_key = 'tissues/expression/' + slug + '.csv'
        elif modality=='motif':
            object_key = 'tissues/motif/tissues_motif.txt'
    elif slug.split('_')[-1] == 'PUMA': #puma 
        regnetdisp='microRNA'
        ssagg='Aggregate'
        if slug + '.csv' in ['Fibroblast_Cell_Line_TargetScan_PUMA.csv','Lymphoblastoid_Cell_Line_TargetScan_PUMA.csv','Fibroblast_Cell_Line_miRanda_PUMA.csv','Lymphoblastoid_Cell_Line_miRanda_PUMA.csv']:
            categorynet='Cell lines'
            if slug + '.csv' in ['Fibroblast_Cell_Line_TargetScan_PUMA.csv','Fibroblast_Cell_Line_miRanda_PUMA.csv']:
                categorynet='Cell lines'
                backpage='cell/fibroblast_gtex'
            elif slug + '.csv' in ['Lymphoblastoid_Cell_Line_TargetScan_PUMA.csv','Lymphoblastoid_Cell_Line_miRanda_PUMA.csv']:
                categorynet='Cell lines'
                backpage='cell/lcl'
        else:
            categorynet='Tissues'
            cellsample   = Tissuelanding.objects.get(awsname=slug, tool='PUMA') 
            cellsample = Tissue.objects.get(tissuename=cellsample.tissue)
            backpage = 'tissues/' + cellsample.tissue + '_tissue'
        if modality == 'network':
            object_key = 'tissues/networks/puma/' + slug + '.csv'
        elif modality=='expression':
            pumaslug=slug.split('_')
            a=pumaslug[:-2]
            a.append(pumaslug[-1])
            a='_'.join(a)
            object_key = 'tissues/expression/puma/' + a + '.csv'
        elif modality=='motif':
            pumaslug=slug.split('_')
            if pumaslug[-2] == 'miRanda':
                object_key =  'tissues/motif/tissue_MiRanda_prior.txt'
            elif pumaslug[-2] == 'TargetScan':
                object_key =  'tissues/motif/tissue_TargetScan_prior.txt'
    elif slug.split('_')[0]=='drug':
        drugsample   = Drugsample.objects.get(cleannames=slug) 
        attr1  = drugsample.pert_iname
        attr2  = drugsample.pert_idose
        attr3  = drugsample.pert_itime
        attr4  = drugsample.cell_id
        attr11 = 'Drug name'
        attr12 = 'Drug dose'
        attr13 = 'Sampling time'
        attr14 = 'Cell type'
        ssagg='Single sample'
        categorynet='Drugs'
        backpage=['','']
        backpage[0] = 'drugs/' + drugsample.pert_iname + '_drug'
        backpage[1] = drugsample.sig_id
        if how=='tf':
            object_key =  'drugs/drugNetwork/PANDA/TFsig/TFtargeting_' + drugsample.sig_id + '.csv'
        elif how=='gene':
            object_key =  'drugs/drugNetwork/PANDA/genesig/Genetargeting_' + drugsample.sig_id + '.csv'
    elif slug in ['LIHC','BRCA','CESC']: # cancer otter
        ssagg='Aggregate'
        categorynet='Cancer'
        if slug == 'LIHC':
            slug3 = 'liver' 
        elif slug == 'BRCA':
            slug3 = 'breast'
        elif slug == 'CESC':
            slug3 = 'cervix'
        if slug=='BRCA':
            object_key =  'cancer/breast_cancer/cancer_breast_otter_network.csv'
        elif slug=='CESC':
            object_key =  'cancer/cervix_cancer/cancer_cervix_otter_network.csv'
        elif slug=='LIHC':
            object_key =  'cancer/liver_cancer/cancer_liver_otter_network.csv'
        backpage   = 'cancers/' + slug + '_cancer'
        if modality == 'motif':
            object_key =  'cancer/' + slug3 + '_cancer/cancer_' + slug3 + '_otter_motif.csv'
        elif modality == 'expression':
            object_key =  'cancer/' + slug3 + '_cancer/cancer_' + slug3 + '_otter_motif.csv'
    elif slug in ['GBM_1','GBM_2','GBM_3']: # cancer gbm
        ssagg='Aggregate'
        categorynet='Cancer'
        if slug=='GBM_1':
            object_key = 'cancer/glioblastoma_cancer/networks/panda/gbm_cancer_TCGA1.csv'
        elif slug=='GBM_2':
            object_key = 'cancer/glioblastoma_cancer/networks/panda/gbm_cancer_TCGA2.csv'
        elif slug=='GBM_3':
            object_key = 'cancer/glioblastoma_cancer/networks/panda/gbm_cancer_ggn.csv'
        if modality == 'motif':
            if slug=='GBM_1':
                object_key = 'cancer/glioblastoma_cancer/cancer_glioblastoma_d1_motif.txt'
            elif slug=='GBM_2':
                object_key = 'cancer/glioblastoma_cancer/cancer_glioblastoma_d2_motif.txt'
            elif slug=='GBM_3':
                object_key = 'cancer/glioblastoma_cancer/cancer_glioblastoma_v_motif.txt'
        elif modality == 'expression':
            if slug=='GBM_1':
                object_key = 'cancer/glioblastoma_cancer/cancer_glioblastoma_d1_expression.txt'
            elif slug=='GBM_2':
                object_key = 'cancer/glioblastoma_cancer/cancer_glioblastoma_d2_expression.txt'
            elif slug=='GBM_3':
                object_key = 'cancer/glioblastoma_cancer/cancer_glioblastoma_v_expression.txt'
        backpage   = 'cancers/GBM_cancer'
    elif slug in ['COAD_1','COAD_2']: # colon cancer, the two aggregate networks
        ssagg='Aggregate'
        categorynet='Cancer'
        if slug=='COAD_1':
            object_key = 'cancer/colon_cancer/networks/panda/Colon_cancer_TCGA.csv'
            if modality == 'motif':
                object_key='cancer/colon_cancer/cancer_colon_motif.txt'
            elif modality == 'expression':
                object_key='cancer/colon_cancer/cancer_colon_expression_tcga.txt'
        elif slug=='COAD_2':
            object_key = 'cancer/colon_cancer/networks/panda/Colon_cancer_GEO.csv'
            if modality == 'motif':
                object_key='cancer/colon_cancer/cancer_colon_motif_geo.txt'
            elif modality == 'expression':
                object_key='cancer/colon_cancer/cancer_colon_expression_geo.txt'
        backpage   = 'cancers/COAD_cancer'
    elif slug in ["ACC","BLCA","CHOL","DLBC","ESCA","HNSC","KICH","KIRC","KIRP","LAML","LGG","LUAD","LUSC","MESO","PAAD","PCPG","READ","SARC","SKCM","STAD","THCA","THYM","UVM"]:
        ssagg='Aggregate'
        categorynet='Cancer'
        object_key = 'cancer/aggnets/networks/panda_'+slug+'.csv'
        backpage   = 'cancers/' + slug + '_cancer'
        if modality == 'motif':
            object_key='tissues/motif/tissues_motif.txt'
        elif modality == 'expression':
            object_key='cancer/aggnets/expression/expression_tcga_' + slug + '.txt'
    elif slug in ["coadpy","brcapy","lihcpy","paadpy","kircpy","luadpy","luscpy","skcmpy","stadpy","pradpy"]:
        ssagg='Aggregate'
        categorynet='Cancer'
        object_key = 'cancer/aggnets/networks/panda_tcga_'+slug[:-2]+'.csv'
        backpage   = 'cancers/' + slug[:-2].upper() + '_cancer'
        if modality == 'motif':
            object_key='cancer/motif/MotifPriorGencode_p5.txt'
        elif modality == 'expression':
            object_key='cancer/aggnets/expression/recount3_tcga_' + slug[:-2] + '_purity03_normlogcpm_mintpm1_fracsamples01_tissueall_nodot.txt'
    elif slug=='mirnadragon': # dragon mirna network
        object_key='cells/networks/mirna/dragon_mirna_CCLE.csv'
        backpage = 'cell/mirna/'
        ssagg='Aggregate'
        regnetdisp='microRNA'
        categorynet='Cell lines'
        if modality=='expression':
            object_key = 'cells/expression/merged_gene_mirna.csv'
    elif (slugsplit == 'bonobo'): # bonobo mirna network
        object_key = 'cancer/breast_cancer/bonobo/networks/BRCA_mirna_bonobo_'+str.split(slug,'_')[-1]+'.csv'
        backpage   = 'cancers/BRCA_cancer'
        ssagg='Single sample'
        regnetdisp='microRNA'
        categorynet='Cancer'
        if modality=='expression':
            object_key = 'cancer/breast_cancer/bonobo/GSE19783_miRNA_mRNA_expression.csv'
        tissuesample   = Gse197sample.objects.get(sample=str.split(slug,'_')[-1])
        attr1  = tissuesample.sample
        attr2  = tissuesample.subtype
        attr3  = tissuesample.estrogen
        attr4  = tissuesample.her2
        attr11 = 'Donor'
        attr12 = 'Subtype'
        attr13 = 'Estrogen receptor status'
        attr14 = 'HER2 receptor status'
    elif (slugsplit == 'BONOBO'): # bonobo panda thyroid network
            object_key = 'tissues/networks/panda_bonobo/THY_PANDA_BONOBO_'+slug[17:].replace('_','-')+'.csv'
            backpage   = 'tissues/Thyroid_tissue'
            ssagg='Single sample'
            categorynet='Tissues'
            if modality == 'motif':
                if sex=='MALE':
                    object_key='tissues/motif/MotifPriorGencode_p5.txt'
                elif sex=='FEMALE':
                    object_key='tissues/motif/MotifPriorGencode_p5_female_PARonX.txt'
            elif modality=='expression':
                object_key = 'tissues/expression/GTEx_thyroid_allSex.txt'
            # the sample id is whatever follows 'THY_PANDA_BONOBO_', 23 or 24 characters
            # long; a fixed-width slice from the end lost the page for the 186 samples
            # whose id is the shorter one
            tissuesample   = Tissuesamplethy.objects.get(sampleid=slug[17:].replace('_','-'))
            mid=np.array(list(Tissuesamplethy.objects.filter(decsex='MALE').values_list('pk', flat=True)), dtype='int')-1
            fid=np.array(list(Tissuesamplethy.objects.filter(decsex='FEMALE').values_list('pk', flat=True)), dtype='int')-1
            attr1  = tissuesample.smts
            attr2  = tissuesample.decsex
            attr3  = tissuesample.age
            attr4  = tissuesample.subjectid
            attr11 = 'Tissue'
            attr12 = 'Donor Gender'
            attr13 = 'Donor age'
            attr14 = 'Subject'
    elif (str.split(slug,'_')[2] == 'TCGA') | (str.split(slug,'_')[2][0:3] == 'GSM'): # single sample networks
        ssagg='Single sample'
        categorynet='Cancer'
        cancername = str.split(slug,'_')[0]
        tcganame   = '-'.join(str.split(slug,'_')[2:])
        if cancername=='COAD':
            if str.split(slug,'_')[1] in ['1','2']:
                # The samples of the two data sets of the colon cancer study: COAD_1_TCGA-... and
                # COAD_2_GSM...  Each has its own network; the motif and the expression table are
                # those of its data set.
                object_key = 'cancer/colon_cancer/networks/lioness/Colon_cancer_sample_' + tcganame + '.csv'
                if modality == 'motif':
                    object_key = 'cancer/colon_cancer/cancer_colon_motif.txt' if str.split(slug,'_')[1] == '1' else 'cancer/colon_cancer/cancer_colon_motif_geo.txt'
                elif modality == 'expression':
                    object_key = 'cancer/colon_cancer/cancer_colon_expression_tcga.txt' if str.split(slug,'_')[1] == '1' else 'cancer/colon_cancer/cancer_colon_expression_geo.txt'
                if (str.split(slug,'_')[2][0:3] == 'GSM'):
                    pancreassample   = Geosample.objects.get(sample=tcganame)
                    attr4  = pancreassample.tumor_location
                    attr14 = 'Tumor location'
                else:
                    pancreassample   = Tcgasample.objects.get(sample=tcganame)
                    attr4  = pancreassample.anatomic_neoplasm_subdivision
                    attr14 = 'Anatomic location'
                attr1  = pancreassample.age_at_initial_pathologic_diagnosis
            elif str.split(slug,'_')[1] == 'lioness':
                object_key = 'cancer/'+dict_tiss[cancername]+'_cancer/lioness_tcga_'+cancername.lower()+'/lioness-'+tcganame+'.h5'
                if modality == 'motif':
                    object_key='cancer/motif/MotifPriorGencode_p5.txt'
                elif modality == 'expression':
                    object_key='cancer/aggnets/expression/recount3_tcga_'+cancername.lower()+'_purity03_normlogcpm_mintpm1_fracsamples01_tissueall_nodot.txt'
                pancreassample   = Tcgasample.objects.get(submitter_id_clean=cancername+'_lioness_'+tcganame.replace('-','_'))
                attr4  = pancreassample.anatomic_neoplasm_subdivision
                attr14 = 'Anatomic location'
            attr2  = pancreassample.race
            attr3  = pancreassample.gender
            attr11 = 'Donor age'
            attr12 = 'Donor race'
            attr13 = 'Donor gender'
        elif cancername=='GBM':
            object_key = 'cancer/glioblastoma_cancer/networks/lioness/' + tcganame + '.csv'
            # The motif and the expression table of a sample are those of its data set: GBM_1_...
            # and GBM_2_... are the two discovery sets, GBM_3_... the validation set.
            gbmset = {'1': 'd1', '2': 'd2', '3': 'v'}.get(str.split(slug,'_')[1])
            if gbmset and modality == 'motif':
                object_key = 'cancer/glioblastoma_cancer/cancer_glioblastoma_' + gbmset + '_motif.txt'
            elif gbmset and modality == 'expression':
                object_key = 'cancer/glioblastoma_cancer/cancer_glioblastoma_' + gbmset + '_expression.txt'
            if (str.split(slug,'_')[2][0:3] == 'GSM'):
                pancreassample   = Ggnsample.objects.get(sample=tcganame)
                attr1  = pancreassample.sample
                attr2  = pancreassample.survival
                attr11 = 'Sample ID'
                attr12 = 'Survival'
                attr3,attr4,attr13,attr14='','','',''
            else:
                try:
                    pancreassample   = Ggbmd1sample.objects.get(submitter_id=tcganame)
                except:
                    pancreassample   = Ggbmd2sample.objects.get(submitter_id=tcganame)
                attr1  = pancreassample.vitalstatus
                attr2  = pancreassample.gender
                attr3  = pancreassample.race
                attr4  = pancreassample.histologicaltype
                attr11 = 'Donor vital status'
                attr12 = 'Donor gender'
                attr13 = 'Donor race'
                attr14 = 'Donor histological type'
        elif cancername=='PAAD':
            if str.split(slug,'_')[1] == '1':
                object_key = 'cancer/pancreas_cancer/networks/lioness/' + tcganame + '.csv'
                if modality == 'motif':
                    # The motif these networks were built from: regulators by symbol, genes by
                    # Ensembl id, as the networks name them.  The colon motif that was read here
                    # names genes by symbol, so it marked no edge of these networks.
                    object_key = PANCREAS_NETBOOK_MOTIF
                elif modality == 'expression':
                    object_key='cancer/pancreas_cancer/pdac_expression_sd_log_04.txt'
                pancreassample   = Pancreassample.objects.get(sample=tcganame)
            elif str.split(slug,'_')[1] == 'lioness':
                object_key = 'cancer/'+dict_tiss[cancername]+'_cancer/lioness_tcga_'+cancername.lower()+'/lioness-'+tcganame+'.h5'
                if modality == 'motif':
                    object_key='cancer/motif/MotifPriorGencode_p5.txt'
                elif modality == 'expression':
                    object_key='cancer/aggnets/expression/recount3_tcga_'+cancername.lower()+'_purity03_normlogcpm_mintpm1_fracsamples01_tissueall_nodot.txt'
                pancreassample   = Pancreassample.objects.get(submitter_id_clean=cancername+'_lioness_'+tcganame.replace('-','_'))
            attr1  = pancreassample.ethnicity
            attr2  = pancreassample.race
            attr3  = pancreassample.gender
            attr4  = pancreassample.primary_site
            attr11 = 'Donor ethnicity'
            attr12 = 'Donor race'
            attr13 = 'Donor gender'
            attr14 = 'Primary site'
        elif cancername in  ['LIHC','BRCA']:
            object_key = 'cancer/'+dict_tiss[cancername]+'_cancer/lioness_tcga_'+cancername.lower()+'/lioness-'+tcganame+'.h5'
            print(object_key)
            print(tcganame)
            if modality == 'motif':
                object_key='cancer/motif/MotifPriorGencode_p5.txt'
            elif modality == 'expression':
                object_key='cancer/aggnets/expression/recount3_tcga_'+cancername.lower()+'_purity03_normlogcpm_mintpm1_fracsamples01_tissueall_nodot.txt'
            if cancername=='LIHC':
                liversample   = Liversample.objects.get(submitter_id_clean=cancername+'_lioness_'+tcganame.replace('-','_'))
            elif cancername=='BRCA':
                liversample   = Breastsample.objects.get(submitter_id_clean=cancername+'_lioness_'+tcganame.replace('-','_'))
            attr1  = liversample.race
            attr2  = liversample.gender
            attr3  = liversample.primary_site
            attr4  = liversample.uicc_stage
            attr11 = 'Donor race'
            attr12 = 'Donor gender'
            attr13 = 'Tumor type'
            attr14 = 'Tumor stage'
        elif cancername in  ['LUAD','LUSC','KIRC','PAAD','PRAD','SKCM','STAD']:
            object_key = 'cancer/'+dict_tiss[cancername]+'_cancer/lioness_tcga_'+cancername.lower()+'/lioness-'+tcganame+'.h5'
            if modality == 'motif':
                object_key='cancer/motif/MotifPriorGencode_p5.txt'
            elif modality == 'expression':
                object_key='cancer/aggnets/expression/recount3_tcga_'+cancername.lower()+'_purity03_normlogcpm_mintpm1_fracsamples01_tissueall_nodot.txt'
            cancerpheno   = Cancerpheno.objects.get(submitter_id_clean=cancername+'_lioness_'+tcganame.replace('-','_'))
            attr1  = cancerpheno.race
            attr2  = cancerpheno.gender
            attr3  = cancerpheno.tumorID
            attr4  = cancerpheno.ajcc
            attr11 = 'Donor race'
            attr12 = 'Donor gender'
            attr13 = 'Tumor type'
            attr14 = 'Tumor stage'
        backpage   = 'cancers/' + cancername + '_cancer'
    elif (str.split(slug,'_')[1] == 'iPSC'):
        ssagg='Aggregate'
        categorynet='Cell lines'
        backpage='cell/ipsc'
        object_key = 'cells/networks/iPSC/' + slug + '.csv'
    elif (str.split(slug,'_')[1] == 'CM'):
        ssagg='Aggregate'
        categorynet='Cell lines'
        backpage='cell/cm'
        object_key = 'cells/networks/CM/' + slug + '.csv'
    elif (str.split(slug,'_')[1] == 'LCL'):
        ssagg='Aggregate'
        categorynet='Cell lines'
        backpage='cell/lcl'
        object_key = 'cells/networks/LCL/' + slug + '.csv'
    elif (str.split(slug,'_')[1] == 'K562'):
        ssagg='Aggregate'
        categorynet='Cell lines'
        backpage='cell/k562'
        object_key = 'data/' + str.split(slug,'_')[0] + '_' + str.split(slug,'_')[1] + '.csv'
    elif (str.split(slug,'_')[1] == 'GM12878'):
        ssagg='Aggregate'
        categorynet='Cell lines'
        backpage='cell/gm12878'
        object_key = 'data/' + str.split(slug,'_')[0] + '_' + str.split(slug,'_')[1] + '.csv'
    return object_key, ssagg, categorynet, regnetdisp, backpage, attr1, attr2, attr3, attr4, attr11, attr12, attr13, attr14, mid, fid