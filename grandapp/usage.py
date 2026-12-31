"""Site usage counters, such as the "gene sets analyzed so far" figure on CLUEreg.

Counters are stored in the 'stats' database (see routers.py) and updated
atomically, so concurrent requests can neither lose an increment nor be handed
the same result slot.
"""
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from .models import Params, UsageCounter
from .routers import STATS_DB

# Gene sets submitted to CLUEreg (/cluereg) or the enrichment tool (/disease).
GENE_SETS_ANALYZED = 'gene_sets_analyzed'
# Of those, the ones that came through the API (/api/v1/cluereg/, /api/v1/tfenrichment/),
# which no page view records.
CLUEREG_API_QUERIES = 'cluereg_api_queries'
TF_ENRICHMENT_API_QUERIES = 'tf_enrichment_api_queries'
# CLUEreg queries, from the page or the API, that came with a compound of the visitor's own.
OWN_COMPOUNDS_SCORED = 'own_compounds_scored'
# The results of the last queries stay under their links: results.py keeps this many, in numbered
# places it uses in turn.
RESULT_SLOTS = 'result_slots'
N_RESULT_SLOTS = 100


def _initial_value(name):
    if name == GENE_SETS_ANALYZED:
        # Before v1.8 this count was kept in Params(id=-1).genesupin in db.sqlite3.
        legacy = Params.objects.filter(id=-1).values_list('genesupin', flat=True).first()
        return legacy or 0
    return 0


def increment(name, by=1):
    """Atomically add `by` to counter `name` and return its new value."""
    with transaction.atomic(using=STATS_DB):
        counters = UsageCounter.objects.filter(name=name)
        if not counters.update(count=F('count') + by, updated_at=timezone.now()):
            try:
                with transaction.atomic(using=STATS_DB):
                    UsageCounter.objects.create(name=name, count=_initial_value(name) + by)
            except IntegrityError:  # another request created it first
                counters.update(count=F('count') + by, updated_at=timezone.now())
        return counters.values_list('count', flat=True).get()


def get_count(name):
    """Current value of counter `name`."""
    value = UsageCounter.objects.filter(name=name).values_list('count', flat=True).first()
    return increment(name, by=0) if value is None else value


def next_result_slot():
    """The place the next result is kept in: that of the oldest one kept."""
    return increment(RESULT_SLOTS) % N_RESULT_SLOTS
