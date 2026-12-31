from rest_framework.generics import ListAPIView, RetrieveUpdateDestroyAPIView
from .serializers import TissuelandingSerializer, DruglandingSerializer, CancerlandingSerializer, GenelandingSerializer, GobplandingSerializer, GwaslandingSerializer
from .models import DrugResultUp, DrugResultDown, Disease, Gwas, TissueTar, TissueEx, Cell, Druglanding, Tissuelanding, Cancerlanding
from .models import Genelanding, Gobp, Gwascata
from rest_framework.pagination import LimitOffsetPagination, PageNumberPagination
from rest_framework_datatables.filters import DatatablesFilterBackend
from django_filters.rest_framework import DjangoFilterBackend

import csv
import io
import re
import sys

import numpy as np
import pandas as pd
from django.conf import settings
from django.urls import reverse
from drf_yasg import openapi
from drf_yasg.inspectors import SwaggerAutoSchema
from drf_yasg.utils import swagger_auto_schema
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.renderers import BaseRenderer, BrowsableAPIRenderer, JSONRenderer
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from . import networks, phenotypes, usage, views

# The first paragraph of a docstring is the title of the endpoint in the documentation (/redoc/), the rest its text.  The page of the
# endpoint shows it too, as it is, so there is no Markdown in it; and a line that began with one word and a colon would be dropped.

class DruglandingList(ListAPIView):
        """
        Small molecules of the drug pages

        One entry for each compound of https://grand.networkmedicine.org/drugs/ (50 on a page): the method and its release, the addresses of its inputs, the versions
        of the databases of the priors, the number of samples, the mechanism of action and the indication.

        A field with its value in the address selects entries: https://grand.networkmedicine.org/api/v1/drugapi/?drug=vorinostat
        """
        queryset         = Druglanding.objects.all()
        serializer_class = DruglandingSerializer
        #pagination_class = DrugResultPagination
        filter_backends  = (DatatablesFilterBackend,DjangoFilterBackend,)
        filterset_fields = ('number','drug','tool','netzoo','netzooRel','tfs','genes','samples','nnets','nsamples','avgtftar','avggenetar','moa','indication')

class TissuelandingList(ListAPIView):
        """
        Networks of the tissue pages

        One entry for each network, or set of sample networks, of https://grand.networkmedicine.org/tissues/ (50 on a page): the addresses of the network, of its PPI
        and motif priors and of its expression data, the method and its release, the versions of the databases of the priors, the
        precision, the numbers of TFs, genes and samples, and the publication.

        A field with its value in the address selects entries: https://grand.networkmedicine.org/api/v1/tissueapi/?tissue=Lung

        The networks of the single samples are at https://grand.networkmedicine.org/api/v1/networks/
        """
        queryset         = Tissuelanding.objects.all()
        serializer_class = TissuelandingSerializer
        filter_backends  = (DatatablesFilterBackend,DjangoFilterBackend,)
        filterset_fields = ('tissue','tool','netzoo','netzooRel','tfs','genes','samples')

class CancerlandingList(ListAPIView):
        """
        Networks of the cancer pages

        One entry for each network, or set of sample networks, of https://grand.networkmedicine.org/cancers/ (50 on a page): the addresses of the network, of its PPI
        and motif priors and of its expression data, the method and its release, the versions of the databases of the priors, the
        precision, the numbers of TFs, genes and samples, and the publication.

        A field with its value in the address selects entries: https://grand.networkmedicine.org/api/v1/cancerapi/?tool=PANDA

        The networks of the single samples are at https://grand.networkmedicine.org/api/v1/networks/
        """
        queryset         = Cancerlanding.objects.all()
        serializer_class = CancerlandingSerializer
        filter_backends  = (DatatablesFilterBackend,DjangoFilterBackend,)
        filterset_fields = ('cancer','tool','netzoo','netzooRel','tfs','genes','samples')

class GenelandingList(ListAPIView):
        """
        Genes of the small molecule networks

        The genes of https://grand.networkmedicine.org/genes/ (50 on a page): the Entrez identifier, the symbol, the name, and whether the gene is a landmark gene
        (pr_is_lm) or one of the best inferred genes (pr_is_bing) of the Connectivity Map.

        A field with its value in the address selects genes: https://grand.networkmedicine.org/api/v1/geneapi/?pr_gene_symbol=TP53
        """
        queryset         = Genelanding.objects.all()
        serializer_class = GenelandingSerializer
        filter_backends  = (DatatablesFilterBackend,DjangoFilterBackend,)
        filterset_fields = ('pr_gene_id','pr_gene_symbol','pr_gene_title','pr_is_lm','pr_is_bing')

class GobplandingList(ListAPIView):
        """
        Biological processes of the Gene Ontology and their genes

        The terms of https://grand.networkmedicine.org/pathways/ (50 on a page), each with its genes.

        A field with its value in the address selects terms: https://grand.networkmedicine.org/api/v1/pathwayapi/?goid=GO:0060148
        """
        queryset         = Gobp.objects.all()
        serializer_class = GobplandingSerializer
        filter_backends  = (DatatablesFilterBackend,DjangoFilterBackend,)
        filterset_fields = ('idd','term','goid','genelist')

class GwaslandingList(ListAPIView):
        """
        Traits of the GWAS catalog and their genes

        The traits of https://grand.networkmedicine.org/gwascatalog/ (50 on a page), each with its genes.

        A field with its value in the address selects traits: https://grand.networkmedicine.org/api/v1/gwasapi/?term=Asthma
        """
        queryset         = Gwascata.objects.all()
        serializer_class = GwaslandingSerializer
        filter_backends  = (DatatablesFilterBackend,DjangoFilterBackend,)
        filterset_fields = ('idd','term','genelist')


# ------------------------------------------------------------------------------------------------
# The two analysis tools as API endpoints: CLUEreg (the /cluereg/ page) and TF enrichment (the
# /disease/ page).  They compute with the functions the pages use (views.clueregResults and
# views.tfEnrichmentResults) and return the answer in the response.  Nothing is stored, so a
# request does not take one of the result rows the pages rotate through.
# ------------------------------------------------------------------------------------------------

# Names accepted in one list of a request: a list may name every gene of the larger database.
MAX_NAMES = 13000
# Compounds returned in each table; the slider of the CLUEreg page goes up to this.
MAX_COMPOUNDS = 150
# Phenotypes returned unless the request says otherwise: as many as the result page shows.
DEFAULT_PHENOTYPES = 100
# Bytes accepted in the body of a request: several times what two full lists take.
MAX_BODY = 2 * 1024 * 1024
# Characters accepted in the name a request gives its own compound.
MAX_NAME = 100
DOCS = 'https://grand.networkmedicine.org/redoc/'


class AnalysisThrottle(AnonRateThrottle):
    """Requests one address may send to the analysis endpoints, counted in each server process."""
    scope = 'analysis'
    rate  = getattr(settings, 'GRAND_ANALYSIS_API_RATE', '30/min')


class TooLarge(APIException):
    status_code    = 413
    default_detail = 'The body of the request is larger than %d MB.' % (MAX_BODY // 1024 // 1024)


class BadRequest(Exception):
    """What is wrong with a request, in words for its sender."""


class NamesUnavailable(Exception):
    """mygene.info could not be asked about the names."""


def _param(request, key):
    """The value sent under key, in the body of a POST or in the query string; None if absent.
    A key repeated in a query string or a form gives a list."""
    if not hasattr(request.data, 'keys'):
        raise BadRequest('The body of the request must be a JSON object, such as {"tfs": ["MYC", "MAX"]}.')
    for source in (request.data, request.query_params):
        if key in source:
            if hasattr(source, 'getlist'):
                values = source.getlist(key)
                return values if len(values) > 1 else values[0]
            return source[key]
    return None


def _names(value, key):
    """The distinct names of a list, in the order sent.  A list may be a JSON array, or text with
    the names on separate lines or separated by commas, semicolons or spaces."""
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) for v in value):
        raise BadRequest("'%s' must be a list of names, or text with the names separated by commas, spaces or new lines." % key)
    names = []
    for text in value:
        names.extend(name for name in re.split(r'[\s,;]+', text) if name)
    names = list(dict.fromkeys(names))
    if len(names) > MAX_NAMES:
        raise BadRequest("'%s' has %d names; at most %d are accepted." % (key, len(names), MAX_NAMES))
    return names


def _flag(value, key):
    if value is None or isinstance(value, bool):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in ('true', '1', 'yes', 'on'):
        return True
    if isinstance(value, str) and value.strip().lower() in ('false', '0', 'no', 'off', ''):
        return False
    raise BadRequest("'%s' must be true or false." % key)


def _whole(value, key, default, low, high):
    """A whole number between low and high, sent as a number or as its digits."""
    if value is None or value == '':
        return default
    if isinstance(value, str) and re.fullmatch(r'\s*\d+\s*', value):
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise BadRequest("'%s' must be a whole number between %d and %d." % (key, low, high))
    return value


def _count(value):
    """A count of a result table as JSON can hold it: no numpy types, no decimal point on a
    whole number, null for a missing one."""
    if value is None or not np.isfinite(float(value)):
        return None
    return int(value) if float(value).is_integer() else float(value)


def _text(value):
    """A text cell of the compound table; null where it is empty or holds CLUE's own -666."""
    if value is None or (isinstance(value, float) and np.isnan(value)) or str(value) == '-666':
        return None
    return str(value)


def _name(value, key):
    """A name the sender gives something, as text; None if absent or blank."""
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > MAX_NAME:
        raise BadRequest("'%s' must be text of at most %d characters." % (key, MAX_NAME))
    return value.strip() or None


def _convert(names, **how):
    """views.convertGenelist, which asks mygene.info about the names a database does not list."""
    try:
        return [str(name) for name in views.convertGenelist(names, **how)]
    except Exception as e:
        print('GRAND API: could not convert names through mygene.info: ' + repr(e), file=sys.stderr)
        raise NamesUnavailable()


def _answer(compute, request):
    """Run compute(request) and turn what it finds wrong with the request into the matching response."""
    try:
        return Response(compute(request))
    except BadRequest as e:
        return Response({'detail': str(e)}, status=400)
    except NamesUnavailable:
        return Response({'detail': 'The names could not be looked up at mygene.info, which is asked about every name the '
                                   'database does not list. Try again later, or send the names as the database lists them.'},
                        status=503)


# -------------------------------------------------------------------------------------- CLUEreg

def cluereg(request):
    """The CLUEreg page's computation for the lists of a request; see ClueregAPI."""
    targeting = _param(request, 'targeting')
    if not isinstance(targeting, str) or targeting.strip().lower() not in ('tf', 'gene'):
        raise BadRequest("'targeting' is required: 'tf' if the lists in 'up' and 'down' hold transcription factors, "
                         "'gene' if they hold genes. See " + DOCS)
    gene = 1 if targeting.strip().lower() == 'gene' else 0
    up   = _names(_param(request, 'up'), 'up')
    down = _names(_param(request, 'down'), 'down')
    if not up and not down:
        raise BadRequest("Send at least one name in 'up' or in 'down'. See " + DOCS)
    n            = _whole(_param(request, 'n'), 'n', 100, 1, MAX_COMPOUNDS)
    exclude_brd  = _flag(_param(request, 'exclude_brd'), 'exclude_brd')
    combinations = _flag(_param(request, 'combinations'), 'combinations')
    # The sender's own compound, if the query comes with one.
    ownUp        = _names(_param(request, 'own_up'), 'own_up')
    ownDown      = _names(_param(request, 'own_down'), 'own_down')
    ownName      = _name(_param(request, 'own_name'), 'own_name')

    # As the CLUEreg page does: the TF database lists symbols, the gene database Ensembl IDs.
    dbNames   = set(views.drugDatabase(gene)[2].iloc[:,0])
    dbAliases = views.databaseAliases('src/cluereg/data/tfNames.csv', dbNames) if gene == 0 else None
    how       = 'ens' if gene == 1 else 'sym'
    upDb      = _convert(up, how=how, known=dbNames, aliases=dbAliases)
    downDb    = _convert(down, how=how, known=dbNames, aliases=dbAliases)
    upIn      = sorted(dbNames.intersection(upDb))
    downIn    = sorted(dbNames.intersection(downDb))
    if not upIn and not downIn:
        raise BadRequest("None of the %d names sent is among the %d %s of CLUEreg's %s targeting database."
                         % (len(up) + len(down), len(dbNames), 'genes' if gene else 'transcription factors',
                            'gene' if gene else 'TF'))
    own = None
    if ownUp or ownDown:
        ownUpDb   = _convert(ownUp, how=how, known=dbNames, aliases=dbAliases)
        ownDownDb = _convert(ownDown, how=how, known=dbNames, aliases=dbAliases)
        ownUpIn   = sorted(dbNames.intersection(ownUpDb))
        ownDownIn = sorted(dbNames.intersection(ownDownDb))
        if not ownUpIn and not ownDownIn:
            raise BadRequest("None of the %d names of your own compound ('own_up', 'own_down') is among the %d %s of "
                             "CLUEreg's %s targeting database."
                             % (len(ownUp) + len(ownDown), len(dbNames), 'genes' if gene else 'transcription factors',
                                'gene' if gene else 'TF'))
        own = (pd.DataFrame(ownUpDb, columns=['Gene']), pd.DataFrame(ownDownDb, columns=['Gene']))
    result = views.clueregResults(gene, pd.DataFrame(upDb, columns=['Gene']), pd.DataFrame(downDb, columns=['Gene']),
                                  'on' if exclude_brd else False, n, 'on' if combinations else False, own)

    def compounds(rows):
        return [{'rank': i + 1,
                 'compound': _text(row['orig']),
                 'overlap': _count(row['overlap']),
                 'cosine': float(row['cosine']),
                 'p_value': float(row['pval']),
                 'q_value': float(row['qval']),
                 'tau': float(row['tval']),
                 'z': None if row.get('zval') is None else float(row['zval']),
                 'broad_id': _text(row['altid']),
                 'inchi_key': _text(row['inchi_key']),
                 'smiles': _text(row['canonical_smiles']),
                 'pubchem_cid': _text(row['pubchem_cid'])} for i, row in enumerate(rows)]

    def pairs(table):
        return [{'compound_1': _text(table['drug1'].iloc[i]), 'compound_2': _text(table['drug2'].iloc[i]),
                 'cosine': float(round(table['cosine'].iloc[i], 4))} for i in range(len(table))]

    answer = {'tool': 'CLUEreg',
              'grand_version': settings.GRAND_VERSION,
              'query': {'targeting': 'gene' if gene else 'tf', 'n': n, 'exclude_brd': exclude_brd, 'combinations': combinations,
                        'up':   {'submitted': len(up),   'recognized': len(upIn),   'names': upIn},
                        'down': {'submitted': len(down), 'recognized': len(downIn), 'names': downIn},
                        'compounds_searched': result['searched']},
              'reverse': compounds(result['reverse']),
              'similar': compounds(result['similar'])}
    if combinations:
        answer['combinations'] = {'reverse': pairs(result['combdown']), 'similar': pairs(result['combup'])}
    if own is not None:
        found = result['own']

        def tested(sense):
            return {'p_value': found[sense]['pval'], 'q_value': found[sense]['qval'], 'tau': found[sense]['tval'],
                    'rank': found[sense]['rank'], 'tied': found[sense]['tied']}

        answer['own_compound'] = {'name': ownName,
                                  'up':   {'submitted': len(ownUp),   'recognized': len(ownUpIn),   'names': ownUpIn},
                                  'down': {'submitted': len(ownDown), 'recognized': len(ownDownIn), 'names': ownDownIn},
                                  'overlap': _count(found['overlap']), 'cosine': found['cosine'], 'z': found['zval'],
                                  'reverse': tested('reverse'), 'similar': tested('similar')}
        usage.increment(usage.OWN_COMPOUNDS_SCORED)
    usage.increment(usage.GENE_SETS_ANALYZED)
    usage.increment(usage.CLUEREG_API_QUERIES)
    return answer


# -------------------------------------------------------------------------------- TF enrichment

def tfenrichment(request):
    """The enrichment page's computation for the list of a request; see TfEnrichmentAPI."""
    tfs = _names(_param(request, 'tfs'), 'tfs')
    if not tfs:
        raise BadRequest("'tfs' is required: the transcription factors to test, as gene symbols or Ensembl gene IDs. See " + DOCS)
    nPhenotypes = _whole(_param(request, 'max_phenotypes'), 'max_phenotypes', DEFAULT_PHENOTYPES, 0, 100000)
    tfNames = views.enrichmentTfNames()
    query   = _convert(tfs, known=tfNames, aliases=views.databaseAliases(views.ENRICHMENT_TFS, tfNames))
    known   = sorted(tfNames.intersection(query))
    if not known:
        raise BadRequest("None of the %d names sent is among the %d human transcription factors the tests draw from "
                         "(Lambert et al., Cell, 2018)." % (len(tfs), len(tfNames)))
    result   = views.tfEnrichmentResults(pd.DataFrame(query, columns=['Gene']))
    querySet = set(query)

    def table(rows, named, extra=lambda row: {}):
        """The rows of one library, smallest p-value first; rows with the same p-value keep the
        order of the library."""
        out = []
        for row in sorted(rows, key=lambda row: row['pval']):
            entry = {named: row['disease'] if 'disease' in row else row['tissue']}
            entry.update(extra(row))
            entry.update({'count': _count(row['count']), 'intersect': int(row['intersect']),
                          'tfs': sorted({tf.strip() for tf in str(row['tfs']).split(',') if tf.strip()}.intersection(querySet)),
                          'p_value': float(row['pval']), 'q_value': float(row['qval'])})
            out.append(entry)
        return out

    phenotypes = table(result['phenotypes'], 'phenotype',
                       lambda row: {'hpo_id': _text(row['hpoId']), 'url': 'https://hpo.jax.org/app/browse/term/' + str(row['hpoId'])})
    answer = {'tool': 'TF enrichment',
              'grand_version': settings.GRAND_VERSION,
              'query': {'submitted': len(tfs), 'recognized': len(known), 'names': known, 'background': len(tfNames),
                        'tested': {'gwas': len(result['gwas']), 'phenotypes': len(phenotypes),
                                   'tissue_expression': len(result['tissue_expression']),
                                   'tissue_targeting': len(result['tissue_targeting'])}},
              'gwas': table(result['gwas'], 'trait', lambda row: {'ancestry': row['ancestry']}),
              'phenotypes': phenotypes[:nPhenotypes] if nPhenotypes else phenotypes,
              'tissue_expression': table(result['tissue_expression'], 'tissue', lambda row: {'url': row['tissueLink']}),
              'tissue_targeting': table(result['tissue_targeting'], 'tissue', lambda row: {'url': row['tissueLink']})}
    usage.increment(usage.GENE_SETS_ANALYZED)
    usage.increment(usage.TF_ENRICHMENT_API_QUERIES)
    return answer


# ------------------------------------------------------------------------------ documentation
# What /redoc/ and /swagger/ show for the two endpoints.

class _JsonBody(SwaggerAutoSchema):
    """Describes the body of a POST as JSON.  The endpoints read a form as well, which the
    documentation format cannot show next to a JSON body."""
    def get_consumes(self):
        return ['application/json']


def _query(name, description, required=False, **more):
    return openapi.Parameter(name, openapi.IN_QUERY, description=description, required=required,
                             type=more.pop('type', openapi.TYPE_STRING), **more)


def _object(description=None, **properties):
    return openapi.Schema(type=openapi.TYPE_OBJECT, description=description, properties=properties)


def _rows(description, **properties):
    return openapi.Schema(type=openapi.TYPE_ARRAY, description=description, items=_object(**properties))


def _string(description=None):
    return openapi.Schema(type=openapi.TYPE_STRING, description=description)


def _integer(description=None):
    return openapi.Schema(type=openapi.TYPE_INTEGER, description=description)


def _float(description=None):
    return openapi.Schema(type=openapi.TYPE_NUMBER, description=description)


def _boolean(description=None):
    return openapi.Schema(type=openapi.TYPE_BOOLEAN, description=description)


def _list(description=None):
    return openapi.Schema(type=openapi.TYPE_ARRAY, description=description, items=openapi.Schema(type=openapi.TYPE_STRING))


_HOW_TO_SEND = """
Send the parameters in the query string of a GET, or in the body of a POST as JSON or as a form; use POST for long lists.
Nothing is stored: the answer comes in the response and has no result page. One address may send %s requests a minute.
""" % AnalysisThrottle.rate.split('/')[0]

_CLUEREG_DESCRIPTION = """
Runs [CLUEreg](https://grand.networkmedicine.org/cluereg/) and returns the two tables of its result pages.

The query is a targeting profile: the names with high targeting (`up`) and the names with low targeting (`down`), which are
transcription factors (`targeting=tf`) or genes (`targeting=gene`). Every compound of the database has such a profile of its
own, from PANDA networks of the CLUE (LINCS L1000) expression data. The answer lists the compounds whose profile is the
opposite of the query (`reverse`) and the ones whose profile resembles it (`similar`): `n` of each, ordered as on the result
pages, by overlap score, the strongest first.

For each compound:

* `overlap`: the number of query names the compound moves the other way, minus the number it moves the same way
  (Zhong et al., JASN, 2013). Large positive values mean reversal, large negative values similarity.
* `cosine`: the cosine similarity of the query and the compound's profile, from -1 (opposite) to 1 (the same).
* `p_value`: the share of 10,000 random lists that score a cosine at least as extreme against that compound.
* `q_value`: the p-value corrected for multiple testing (Benjamini-Hochberg) over all the compounds searched, each table
  on its own.
* `tau`: the same share as the p-value, but among the compounds of the database taken as queries instead of random lists.
  A large value can point to a compound that resembles many others.

**A compound of your own.** To score a compound that the database does not hold, send its targeting profile with the
query, in `own_up` and `own_down`. The answer then has `own_compound`: the compound compared with the query as the
compounds of the database are. Its `overlap` and `cosine` are those of a row of the tables. Under `reverse` and under
`similar` are its `p_value`, `q_value` and `tau` for each of the two questions (does it reverse the query, does it resemble
it), and its `rank`: the place its overlap gives it in that table, among the compounds searched and itself. The p-value
uses the 10,000 random lists that the compounds of the database are tested with, tau uses the compounds of the database as
queries, and the q-value corrects the p-value together with those of the compounds searched. The
[help page](https://grand.networkmedicine.org/help/#owncompound) tells how to make such a profile from one's own networks.
""" + _HOW_TO_SEND

_TFENRICHMENT_DESCRIPTION = """
Runs the [enrichment analysis](https://grand.networkmedicine.org/disease/) of a list of transcription factors and returns
the four tables of its result pages.

The list is tested, with a hypergeometric test, against four libraries: the GWAS traits (`gwas`) and the Human Phenotype
Ontology terms (`phenotypes`) that Lambert et al., Cell, 2018 link to transcription factors, and the tissue-specific
expression (`tissue_expression`) and tissue-specific targeting (`tissue_targeting`) of transcription factors of Sonawane
et al., Cell Reports, 2017. The tests draw from the 1,639 human transcription factors of Lambert et al.

For each row of a table:

* `count`: the number of transcription factors the library links to the trait, phenotype or tissue.
* `intersect`: how many of them are in the query; `tfs` names them.
* `p_value`: the hypergeometric p-value of that overlap.
* `q_value`: the p-value corrected for multiple testing (Benjamini-Hochberg) over all the rows of that library.

A row of `gwas` is a trait in people of one `ancestry`: a trait that was studied in several has a row for each.

Each table has the smallest p-value first. The numbers are not rounded; the result pages show them with five decimals.
""" + _HOW_TO_SEND

_NAMES_AS       = 'Gene symbols or Ensembl gene IDs, also mixed'
_IN_QUERY       = ', separated by commas, spaces or new lines.'
_IN_BODY        = ': a list, or text separated by commas, spaces or new lines.'
_UP             = 'The names with high targeting. ' + _NAMES_AS
_DOWN           = 'The names with low targeting. ' + _NAMES_AS
_ONE_NEEDED     = ' At least one of `up` and `down` is needed.'
_TARGETING      = ('`tf` if the lists hold transcription factors: they are compared with the TF targeting profiles of the '
                   'compounds (644 transcription factors). `gene` if they hold genes: they are compared with the gene '
                   'targeting profiles (12,282 genes).')
_N              = 'Compounds to return in each table, from 1 to %d. 100 if left out.' % MAX_COMPOUNDS
_EXCLUDE_BRD    = ('`true` leaves out the compounds known only by a Broad identifier (BRD-...), as "Remove investigational '
                   'drugs" does on the page. `false` if left out.')
_COMBINATIONS   = ('`true` adds `combinations`: for each table, the pairs among its 20 top compounds, the pair whose two '
                   'profiles are the least alike (cosine closest to 0) first. `false` if left out.')
_OWN_UP         = 'A compound of your own: its names with high targeting. ' + _NAMES_AS
_OWN_DOWN       = 'A compound of your own: its names with low targeting. ' + _NAMES_AS
_OWN_NAME       = 'A name for your compound, returned with its scores. At most %d characters.' % MAX_NAME
_TFS            = 'The transcription factors to test. ' + _NAMES_AS
_MAX_PHENOTYPES = ('Rows of the `phenotypes` table to return. %d if left out, as on the result page; 0 returns every row '
                   '(about 2,400).' % DEFAULT_PHENOTYPES)

_detail = _object(detail=_string('What went wrong.'))
_errors = {
    400: openapi.Response('The request cannot be answered as sent, and `detail` says why: a required parameter is missing, '
                          'for example, or none of the names is in the database.', _detail),
    413: openapi.Response('The body of the request is larger than %d MB.' % (MAX_BODY // 1024 // 1024), _detail),
    429: openapi.Response('Too many requests from one address. The `Retry-After` header gives the seconds to wait.', _detail),
    503: openapi.Response('Names the database does not list are looked up at mygene.info, which could not be reached. '
                          'Try again later, or send the names as the database lists them.', _detail),
}

_compound = dict(
    rank=_integer('Place in the table, from 1.'),
    compound=_string('Name of the compound in CLUE.'),
    overlap=_integer('Overlap score.'),
    cosine=_float('Cosine similarity, to four decimals.'),
    p_value=_float(), q_value=_float(), tau=_float(),
    z=_float('How far the cosine sits from the cosines this compound gets for random queries, in standard deviations '
             'of those; `null` if the random lists are not on the server.'),
    broad_id=_string('Broad identifier of the compound (BRD-...).'),
    inchi_key=_string(), smiles=_string(), pubchem_cid=_string('PubChem compound identifier.'))
_pair = dict(compound_1=_string(), compound_2=_string(), cosine=_float('Cosine similarity of the two profiles.'))


def _sent():
    return _object(submitted=_integer('Distinct names sent.'), recognized=_integer('How many of them are in the database.'),
                   names=_list('The recognized names, as the database lists them.'))


def _tested(question):
    return _object('Whether the compound %s the query.' % question,
                   p_value=_float('`null` if the random lists are not on the server.'),
                   q_value=_float('`null` if the p-values of the compounds searched are not on the server.'),
                   tau=_float(),
                   rank=_integer('Place of the compound in this table, from 1, among the compounds searched and itself: '
                                 '1 means that no compound searched has a better overlap.'),
                   tied=_integer('Compounds searched that have the same overlap as the compound.'))


_CLUEREG_ANSWER = _object(
    tool=_string(), grand_version=_string('Release of GRAND that computed the answer.'),
    query=_object('The request as it was understood.', targeting=_string(), n=_integer(), exclude_brd=_boolean(),
                  combinations=_boolean(), up=_sent(), down=_sent(),
                  compounds_searched=_integer('Compounds the query was compared with.')),
    reverse=_rows('Compounds whose profile is the opposite of the query, the largest overlap first.', **_compound),
    similar=_rows('Compounds whose profile resembles the query, the most negative overlap first.', **_compound),
    combinations=_object('Only with `combinations=true`.',
                         reverse=_rows('Pairs among the 20 top compounds of `reverse`.', **_pair),
                         similar=_rows('Pairs among the 20 top compounds of `similar`.', **_pair)),
    own_compound=_object('Only with `own_up` or `own_down`: your own compound, scored against the query.',
                         name=_string('The name sent in `own_name`.'), up=_sent(), down=_sent(),
                         overlap=_integer('Overlap score.'), cosine=_float('Cosine similarity, to four decimals.'),
                         z=_float('How far that cosine sits from the cosines its profile gets for random queries, in '
                                  'standard deviations of those; `null` if the random lists are not on the server.'),
                         reverse=_tested('reverses'), similar=_tested('resembles')))

_enriched = dict(count=_integer(), intersect=_integer(), tfs=_list('The query names in the row.'), p_value=_float(), q_value=_float())
_TFENRICHMENT_ANSWER = _object(
    tool=_string(), grand_version=_string('Release of GRAND that computed the answer.'),
    query=_object('The request as it was understood.', submitted=_integer('Distinct names sent.'),
                  recognized=_integer('How many of them are among the transcription factors the tests draw from.'),
                  names=_list('The recognized names.'), background=_integer('Transcription factors the tests draw from.'),
                  tested=_object('Rows of each library: the number of tests its q-values are corrected for.',
                                 gwas=_integer(), phenotypes=_integer(), tissue_expression=_integer(),
                                 tissue_targeting=_integer())),
    gwas=_rows('GWAS traits, a row for each trait and ancestry.', trait=_string(),
               ancestry=_string('Of the people the trait was studied in: European, Asian, African American or all ancestries.'),
               **_enriched),
    phenotypes=_rows('Human Phenotype Ontology terms.', phenotype=_string(), hpo_id=_string(),
                     url=_string('Page of the term.'), **_enriched),
    tissue_expression=_rows('Tissues, by the transcription factors expressed specifically in them.', tissue=_string(),
                            url=_string('Page of the tissue in GRAND.'), **_enriched),
    tissue_targeting=_rows('Tissues, by the transcription factors that target genes specifically in them.',
                           tissue=_string(), url=_string('Page of the tissue in GRAND.'), **_enriched))


# Real answers, cut short, for the documentation pages.
_CLUEREG_QUERY = {'targeting': 'tf', 'up': ['AHR', 'AIRE', 'ALX1', 'ALX4', 'AR', 'ARID2', 'ARID3A', 'ARID5B'],
                  'down': ['MEIS2', 'MEOX1', 'MESP1', 'MGA', 'MITF', 'MIXL1', 'MLX', 'MLXIPL'], 'n': 1}
_CLUEREG_EXAMPLE = {
    'tool': 'CLUEreg', 'grand_version': settings.GRAND_VERSION,
    'query': {'targeting': 'tf', 'n': 1, 'exclude_brd': False, 'combinations': False,
              'up': {'submitted': 8, 'recognized': 8, 'names': ['AHR', 'AIRE', 'ALX1', 'ALX4', 'AR', 'ARID2', 'ARID3A', 'ARID5B']},
              'down': {'submitted': 8, 'recognized': 8, 'names': ['MEIS2', 'MEOX1', 'MESP1', 'MGA', 'MITF', 'MIXL1', 'MLX', 'MLXIPL']},
              'compounds_searched': 19812},
    'reverse': [{'rank': 1, 'compound': 'BRD-K43009525', 'overlap': 4, 'cosine': -0.088, 'p_value': 0.0294, 'q_value': 1.0,
                 'tau': 0.0616, 'z': -1.93, 'broad_id': 'BRD-K43009525', 'inchi_key': 'WGKYYZDYHYOKQV-UHFFFAOYSA-N',
                 'smiles': 'N1c2ccccc2Nc3nc4ccccc4nc13', 'pubchem_cid': '616479'}],
    'similar': [{'rank': 1, 'compound': 'benzohydroxamic-acid', 'overlap': -7, 'cosine': 0.1005, 'p_value': 0.0038, 'q_value': 1.0,
                 'tau': 0.1508, 'z': 2.74, 'broad_id': 'BRD-K59773493', 'inchi_key': 'VDEUYMSGMPQMIK-UHFFFAOYSA-N',
                 'smiles': 'ONC(=O)c1ccccc1', 'pubchem_cid': None}]}
_TFENRICHMENT_QUERY = {'tfs': ['MAX', 'MYC', 'MYOD1', 'CLOCK', 'NEUROD1', 'TCF3', 'IRF4', 'IRF8']}
_TFENRICHMENT_EXAMPLE = {
    'tool': 'TF enrichment', 'grand_version': settings.GRAND_VERSION,
    'query': {'submitted': 8, 'recognized': 8, 'names': ['CLOCK', 'IRF4', 'IRF8', 'MAX', 'MYC', 'MYOD1', 'NEUROD1', 'TCF3'],
              'background': 1639, 'tested': {'gwas': 170, 'phenotypes': 2440, 'tissue_expression': 38, 'tissue_targeting': 38}},
    'gwas': [{'trait': 'Chronic lymphocytic leukemia', 'ancestry': 'European', 'count': 7, 'intersect': 2, 'tfs': ['IRF4', 'IRF8'],
              'p_value': 0.0004327134431988732, 'q_value': 0.07356128534380844}],
    'phenotypes': [{'phenotype': 'Fever', 'hpo_id': 'HP:0001945', 'url': 'https://hpo.jax.org/app/browse/term/HP:0001945',
                    'count': 16, 'intersect': 2, 'tfs': ['IRF8', 'TCF3'], 'p_value': 0.0024187275954535535,
                    'q_value': 0.850692931229844}],
    'tissue_expression': [{'tissue': 'Lymphoblastoid cell line',
                           'url': 'https://grand.networkmedicine.org/tissues/Lymphoblastoid_cell_line_tissue/', 'count': 44,
                           'intersect': 3, 'tfs': ['IRF4', 'IRF8', 'TCF3'], 'p_value': 0.0009210437924293705,
                           'q_value': 0.03499966411231608}],
    'tissue_targeting': [{'tissue': 'Fibroblast cell line',
                          'url': 'https://grand.networkmedicine.org/tissues/Fibroblast_cell_line_tissue/', 'count': 88,
                          'intersect': 5, 'tfs': ['IRF8', 'MAX', 'MYOD1', 'NEUROD1', 'TCF3'], 'p_value': 1.967139560843682e-05,
                          'q_value': 0.0007475130331205991}]}


def _documented(name, summary, description, parameters, body, required, query, answer, example):
    """The decorators that describe an endpoint's GET and its POST."""
    responses = dict(_errors)
    responses[200] = openapi.Response('The answer.', answer, examples={'application/json': example})
    operation = name.lower().replace(' ', '')
    # security=[]: the endpoints are open, so the pages show no authorization for them.
    return (swagger_auto_schema(manual_parameters=parameters, operation_summary=name + ': ' + summary,
                                operation_id=operation + '_get',
                                operation_description=description, responses=responses, tags=['analysis'], security=[]),
            swagger_auto_schema(auto_schema=_JsonBody, operation_summary=name + ', with the parameters in the body',
                                operation_id=operation + '_post',
                                operation_description='The same as the GET request above, with the parameters in the body of '
                                                      'the request, as JSON or as a form. Use it for long lists.',
                                request_body=openapi.Schema(type=openapi.TYPE_OBJECT, required=required, properties=body,
                                                            example=query),
                                responses=responses, tags=['analysis'], security=[]))


_cluereg_get, _cluereg_post = _documented(
    'CLUEreg', 'compounds that reverse or resemble a targeting profile', _CLUEREG_DESCRIPTION,
    [_query('targeting', _TARGETING, required=True, enum=['tf', 'gene']),
     _query('up', _UP + _IN_QUERY),
     _query('down', _DOWN + _IN_QUERY + _ONE_NEEDED),
     _query('n', _N, type=openapi.TYPE_INTEGER),
     _query('exclude_brd', _EXCLUDE_BRD, type=openapi.TYPE_BOOLEAN),
     _query('combinations', _COMBINATIONS, type=openapi.TYPE_BOOLEAN),
     _query('own_up', _OWN_UP + _IN_QUERY),
     _query('own_down', _OWN_DOWN + _IN_QUERY),
     _query('own_name', _OWN_NAME)],
    dict(targeting=openapi.Schema(type=openapi.TYPE_STRING, enum=['tf', 'gene'], description=_TARGETING),
         up=_list(_UP + _IN_BODY), down=_list(_DOWN + _IN_BODY + _ONE_NEEDED),
         n=_integer(_N), exclude_brd=_boolean(_EXCLUDE_BRD), combinations=_boolean(_COMBINATIONS),
         own_up=_list(_OWN_UP + _IN_BODY), own_down=_list(_OWN_DOWN + _IN_BODY), own_name=_string(_OWN_NAME)),
    ['targeting'], _CLUEREG_QUERY, _CLUEREG_ANSWER, _CLUEREG_EXAMPLE)

_tfenrichment_get, _tfenrichment_post = _documented(
    'TF enrichment', 'traits, phenotypes and tissues of a list of transcription factors', _TFENRICHMENT_DESCRIPTION,
    [_query('tfs', _TFS + _IN_QUERY, required=True),
     _query('max_phenotypes', _MAX_PHENOTYPES, type=openapi.TYPE_INTEGER)],
    dict(tfs=_list(_TFS + _IN_BODY), max_phenotypes=_integer(_MAX_PHENOTYPES)),
    ['tfs'], _TFENRICHMENT_QUERY, _TFENRICHMENT_ANSWER, _TFENRICHMENT_EXAMPLE)


# ---------------------------------------------------------------------------------- endpoints

class _AnalysisAPI(APIView):
    """An analysis tool of the site as an endpoint: open to anyone, GET and POST answered alike."""
    authentication_classes = []
    permission_classes     = []
    throttle_classes       = [AnalysisThrottle]
    parser_classes         = [JSONParser, FormParser, MultiPartParser]
    renderer_classes       = [JSONRenderer, BrowsableAPIRenderer]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        # The parsers read a body whole, whatever its size, so refuse a huge one before they do.
        length = request.META.get('CONTENT_LENGTH') or '0'
        if not length.isdigit() or int(length) > MAX_BODY:
            raise TooLarge()


class ClueregAPI(_AnalysisAPI):
    """
    CLUEreg: the compounds whose targeting profile reverses, or resembles, the profile in 'up' and 'down'.

    Parameters: targeting ('tf' or 'gene', required), up, down, n, exclude_brd, combinations,
    and own_up, own_down, own_name to score a compound of your own.
    They are described at https://grand.networkmedicine.org/redoc/
    """
    def get_view_name(self):
        return 'CLUEreg'

    @_cluereg_get
    def get(self, request):
        return _answer(cluereg, request)

    @_cluereg_post
    def post(self, request):
        return _answer(cluereg, request)


class TfEnrichmentAPI(_AnalysisAPI):
    """
    TF enrichment: the GWAS traits, phenotypes and tissues that the transcription factors in 'tfs' are enriched in.

    Parameters: tfs (required), max_phenotypes.
    They are described at https://grand.networkmedicine.org/redoc/
    """
    def get_view_name(self):
        return 'TF enrichment'

    @_tfenrichment_get
    def get(self, request):
        return _answer(tfenrichment, request)

    @_tfenrichment_post
    def post(self, request):
        return _answer(tfenrichment, request)


# ------------------------------------------------------------------------------------------------
# The tables of phenotypic variables of the pages (grandapp/phenotypes.py): the list of the tables,
# and the samples of one of them.
# ------------------------------------------------------------------------------------------------

class SamplePages(PageNumberPagination):
    """The samples come in pages, as the other lists of the API, but a request can say how long they are."""
    page_size             = 50
    page_size_query_param = 'page_size'
    max_page_size         = 10000


def _samples_wanted(table, params):
    """The variables a request gives and the values each may have; those of the paging are left out."""
    wanted = []
    for name in params:
        if name in (SamplePages.page_query_param, SamplePages.page_size_query_param, 'format'):
            continue
        if name not in table.selecting:
            raise BadRequest("The table '%s' has no variable '%s' to select samples by. It has: %s."
                             % (table.name, name, ', '.join(table.selecting)))
        wanted.append((name, params.getlist(name)))
    return wanted


_PHENOTYPES_DESCRIPTION = """
The pages of the tissues, cancers, cell lines and drugs show the phenotypic variables of their samples in a table. This
list says which tables there are: for each its name (`table`), what its samples are (`about`), where they come from
(`source`), their number (`samples`), the `page` that shows them, the address of the table (`url`), and its `variables`
with what they mean.

| table | samples | source |
|---|---|---|
%s
""" % '\n'.join('| `%s` | %s | %s |' % (table.name, table.about, table.source) for table in phenotypes.TABLES.values())

_PHENOTYPE_DESCRIPTION = """
The samples of a table and their variables, for example
[the samples of the aorta](https://grand.networkmedicine.org/api/v1/phenotypes/gtex/?tissue=Artery%%20aorta).

**Selecting samples.** Any variable can be given in the address, with the value the samples must have:
`/api/v1/phenotypes/gtex/?tissue=Artery aorta&sex=female`. Capitals make no difference. A variable that is given twice may
have either value. The variables of each table are in the [list of the tables](https://grand.networkmedicine.org/api/v1/phenotypes/).

**One spelling for all tables.** The sources write the same thing in different ways. Here `sex` is `male` or `female` and
`vital_status` is `alive` or `dead` wherever a source gives one of the two, numbers are numbers, and a value the source does
not have is `null`. The time to death or to the last follow-up has its unit in its name, as the sources count in days,
months or years.

`network` is the address of the network of the sample, where it has one.
""".replace('%%', '%')

_phenotypes_list = swagger_auto_schema(
    operation_summary='Phenotypic variables: the tables', operation_id='phenotypes_list',
    operation_description=_PHENOTYPES_DESCRIPTION, tags=['phenotypes'], security=[],
    responses={200: openapi.Response('The tables.', _object(
        count=_integer('Number of tables.'), next=_string('Always `null`: the list has one page.'), previous=_string('Always `null`.'),
        results=_rows('The tables.', table=_string('Name of the table.'), about=_string('What its samples are.'),
                      source=_string('Where they come from.'), samples=_integer('Number of samples.'),
                      page=_string('The page that shows them.'), url=_string('The address of the table.'),
                      variables=_rows('Its variables.', name=_string(), about=_string('What the variable is.')))))})

_phenotypes_read = swagger_auto_schema(
    operation_summary='Phenotypic variables: the samples of a table', operation_id='phenotypes_read',
    operation_description=_PHENOTYPE_DESCRIPTION, tags=['phenotypes'], security=[],
    manual_parameters=[
        openapi.Parameter('table', openapi.IN_PATH, description='Name of the table.', type=openapi.TYPE_STRING, required=True,
                          enum=list(phenotypes.TABLES)),
        _query('page', 'The page to return, from 1.', type=openapi.TYPE_INTEGER),
        _query('page_size', 'Samples in a page: %d if left out, at most %d.' % (SamplePages.page_size, SamplePages.max_page_size),
               type=openapi.TYPE_INTEGER)],
    responses={
        200: openapi.Response('The samples.', _object(
            count=_integer('Number of samples, on all pages together.'), next=_string('Address of the next page.'),
            previous=_string('Address of the page before.'),
            results=openapi.Schema(type=openapi.TYPE_ARRAY, description='The samples, each with all the variables of the table.',
                                   items=openapi.Schema(type=openapi.TYPE_OBJECT))),
            examples={'application/json': {'count': 224, 'next': None, 'previous': None, 'results': [{
                'sample': 'GTEX-111YS-0526-SM-5GZXJ', 'subject': 'GTEX-111YS', 'tissue': 'Artery aorta', 'sex': 'male', 'age': '60-69',
                'dthhrdy': 0, 'smatsscr': 1, 'smrin': 6.6, '...': '...'}]}}),
        400: openapi.Response('A variable that the table does not have, or a value that it cannot have; `detail` says which.', _detail),
        404: openapi.Response('There is no such table, or no such page.', _detail)})


class _PhenotypesAPI(APIView):
    authentication_classes = []
    permission_classes     = []
    renderer_classes       = [JSONRenderer, BrowsableAPIRenderer]


class PhenotypeTablesAPI(_PhenotypesAPI):
    """
    The tables of phenotypic variables: what the samples of each are, where they come from, and its variables.

    The samples of a table are at its url. Details are at https://grand.networkmedicine.org/redoc/
    """
    def get_view_name(self):
        return 'Phenotypic variables'

    @_phenotypes_list
    def get(self, request):
        tables = [{'table': table.name, 'about': table.about, 'source': table.source, 'samples': table.rows().count(),
                   'page': request.build_absolute_uri(table.page),
                   'url': request.build_absolute_uri(reverse('api-phenotypes', args=[table.name])),
                   'variables': [{'name': variable.name, 'about': variable.about} for variable in table.variables]}
                  for table in phenotypes.TABLES.values()]
        return Response({'count': len(tables), 'next': None, 'previous': None, 'results': tables})


class PhenotypesAPI(_PhenotypesAPI):
    """
    The samples of a table and their phenotypic variables.

    Any variable selects samples: ?sex=female. page_size, up to 10000, sets the number of samples in a page.
    Details are at https://grand.networkmedicine.org/redoc/
    """
    def get_view_name(self):
        return 'Phenotypic variables: ' + self.kwargs.get('table', 'the samples of a table')

    @_phenotypes_read
    def get(self, request, table):
        if table not in phenotypes.TABLES:
            return Response({'detail': "There is no table '%s'. The tables are: %s." % (table, ', '.join(phenotypes.TABLES))}, status=404)
        table = phenotypes.TABLES[table]
        try:
            rows = table.rows(_samples_wanted(table, request.query_params))
        except (BadRequest, phenotypes.NoSuchValue) as e:
            return Response({'detail': str(e)}, status=400)
        pages = SamplePages()
        return pages.get_paginated_response([table.sample(row) for row in pages.paginate_queryset(rows, request, self)])


# ------------------------------------------------------------------------------------------------
# The search among all networks (grandapp/networks.py), as on the page /search/.
# ------------------------------------------------------------------------------------------------

_NETWORKS_DESCRIPTION = """
All networks of the database, or those of the donors, tissues, cancers and cell lines you ask for, with the address of each
file. It is the [search page](https://grand.networkmedicine.org/search/) as an endpoint. For example, the networks of
[women with a lung adenocarcinoma](https://grand.networkmedicine.org/api/v1/networks/?type=LUAD&sex=female), or of
[healthy tissues of donors from 60 years on](https://grand.networkmedicine.org/api/v1/networks/?group=tissues&age_from=60).

**Filters.** The networks have all of the values given. A filter that is given twice may have either value:
`?type=LUAD&type=LUSC&sex=female`. Capitals make no difference. `unknown` stands for the networks whose source does not have
the value. A value that a filter cannot have is answered with the list of its values.

**Age.** GTEx publishes the age of its donors by tens, such as `60-69`. Such a network is among the results when all ten years
are within `age_from` and `age_to`.

**A table.** With `format=csv` the answer is a table with all networks, not a page of them. Its first column is the address of the file:
in Python `pandas.read_csv("https://grand.networkmedicine.org/api/v1/networks/?type=LUAD&sex=female&format=csv")`, in R `read.csv(...)`.

Most files have a few hundred MB, so look at `size_gb` before you download the files of a search.

The networks of small molecules are not here: the site has targeting scores for them, in the table
[lincs](https://grand.networkmedicine.org/api/v1/phenotypes/lincs/).
"""

_NETWORK_FIELDS = {
    'network': _string('Address of the file.'),
    'size_mb': _float('Its size, in MB.'),
    'kind': _string('`single-sample`; `genotype-specific` for a network of EGRET; `aggregate` for the one network of all samples of a type.'),
    'group': _string('`tissues`, `cancers` or `cells`.'),
    'type': _string('The tissue, cancer or cells.'),
    'code': _string('TCGA code of a cancer.'),
    'sample': _string('Identifier of the sample.'),
    'name': _string('Name of a cell line.'),
    'samples': _integer('Number of samples of an aggregate network.'),
    'sex': _string('`female` or `male`; `both` for an aggregate network of men and women.'),
    'age': _string('Age in years, a number; for GTEx ten years, such as `60-69`.'),
    'race': _string(), 'stage': _string('Stage of the tumor, without its letter.'), 'vital_status': _string('`alive` or `dead`.'),
    'data': _string('Source of the expression data.'), 'source': _string('The same with its version or series.'),
    'tool': _string('Method.'), 'software': _string('netZoo package and its version.'), 'regulators': _string('`TF` or `miRNA`.'),
    'version': _integer('Version of the network.'), 'version_date': _string('Day the files of this version were added to GRAND.'),
    'motif': _string('Motif prior (or miRNA targets) the network was built from: its source, whether it is discrete or continuous, and its version if there are several.'),
    'motif_file': _string('Address of the motif prior.'),
    'ppi': _string('Source of the PPI the network was built from.'), 'ppi_file': _string('Address of the PPI.'),
    'note': _string('What else tells it from the other networks of the same data (normal tissue next to a tumor, a model for each sex, the run), and the genes whose estimates are not reliable.'),
    'publication': _string(), 'doi': _string('Link of the publication.'),
    'page': _string('Page that draws the network.'), 'landing_page': _string('Page of the tissue, cancer or cells, with the input data.'),
}

_networks_list = swagger_auto_schema(
    operation_summary='Networks by sex, age, tissue, cancer and more', operation_id='networks_list',
    operation_description=_NETWORKS_DESCRIPTION, tags=['networks'], security=[],
    manual_parameters=[
        _query(one.name, one.about[0].upper() + one.about[1:] + '.',
               **({'type': openapi.TYPE_NUMBER} if isinstance(one, networks.Years) else {'enum': list(one.words)} if getattr(one, 'words', None) else {}))
        for one in networks.FILTERS.values()] + [
        _query('page', 'The page to return, from 1.', type=openapi.TYPE_INTEGER),
        _query('page_size', 'Networks in a page: %d if left out, at most %d.' % (SamplePages.page_size, SamplePages.max_page_size),
               type=openapi.TYPE_INTEGER),
        _query('format', '`csv` for a table with all networks.', enum=['json', 'csv'])],
    responses={
        200: openapi.Response('The networks.', _object(
            count=_integer('Number of networks, on all pages together.'),
            size_gb=_float('Size of their files, in GB.'),
            next=_string('Address of the next page.'), previous=_string('Address of the page before.'),
            results=_rows('The networks.', **_NETWORK_FIELDS)),
            examples={'application/json': {'count': 1408, 'size_gb': 113.9, 'next': 'https://grand.networkmedicine.org/api/v1/networks/?page=2&sex=female&type=LUAD', 'previous': None, 'results': [{
                'network': phenotypes.BUCKET + 'cancer/lung_cancer/lioness_tcga_luad/lioness-TCGA-80-5608-01A-189.h5', 'size_mb': 85.5,
                'kind': 'single-sample', 'group': 'cancers', 'type': 'Lung adenocarcinoma', 'code': 'LUAD', 'sample': 'TCGA-80-5608-01A',
                'name': None, 'samples': None, 'sex': 'female', 'age': None, 'race': None, 'stage': 'I', 'vital_status': 'alive', '...': '...'}]}}),
        400: openapi.Response('There is no such filter, or it cannot have this value; `detail` says which it has.', _detail),
        404: openapi.Response('There is no such page.', _detail)})


class TableRenderer(BaseRenderer):
    """The networks as a table, for a program that reads one: all of them, one a row."""
    media_type = 'text/csv'
    format     = 'csv'

    def render(self, data, accepted_media_type=None, renderer_context=None):
        table = io.StringIO()
        rows = csv.writer(table, lineterminator='\n')
        if 'results' in data:
            rows.writerow(_NETWORK_FIELDS)
            rows.writerows(network.values() for network in data['results'])
        else:
            rows.writerows(data.items())
        return table.getvalue().encode('utf-8')


class NetworksAPI(APIView):
    """
    The networks of the database: ?sex=female&type=LUAD gives those of women with a lung adenocarcinoma.

    format=csv gives a table with all networks of a search. Details are at https://grand.networkmedicine.org/redoc/
    """
    authentication_classes = []
    permission_classes     = []
    renderer_classes       = [JSONRenderer, BrowsableAPIRenderer, TableRenderer]

    def get_view_name(self):
        return 'Networks'

    @_networks_list
    def get(self, request):
        params = request.query_params.copy()
        for name in (SamplePages.page_query_param, SamplePages.page_size_query_param, 'format'):
            params.pop(name, None)
        try:
            found = networks.Search(params, strict=True)
        except networks.NoSuchValue as e:
            return Response({'detail': str(e)}, status=400)
        site = request.build_absolute_uri('/').rstrip('/')

        def answer(network):
            values = {name: getattr(network, name) for name in _NETWORK_FIELDS}
            return dict(values, page=site + network.page, landing_page=site + network.landing_page)

        if request.accepted_renderer.format == TableRenderer.format:
            return Response({'results': [answer(network) for network in found.networks]},
                            headers={'Content-Disposition': 'attachment; filename="grand_networks.csv"'})
        pages  = SamplePages()
        listed = [answer(network) for network in pages.paginate_queryset(found.networks, request, self)]
        return Response({'count': len(found.networks), 'size_gb': round(found.size_mb / 1000, 1), 'next': pages.get_next_link(),
                         'previous': pages.get_previous_link(), 'results': listed})
