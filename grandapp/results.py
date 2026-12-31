"""The results of the last queries of CLUEreg and of the TF enrichment tool, which their result pages read.

They are kept in db.sqlite3, in usage.N_RESULT_SLOTS numbered places used in turn: a new result takes the
place of the oldest.  The rows of a result carry the number of its place in `nuser` and their order in `idd`;
its summary is the row of Params with that number as its id.  All of them carry `query`, the number in the
address of the result's pages.
"""
import random

from django.db import transaction

from . import usage
from .models import (Disease, DrugResultDown, DrugResultUp, Drugcombsdown, Drugcombsup, Gwas, Params, TissueEx,
                     TissueTar)

TABLES = (DrugResultUp, DrugResultDown, Drugcombsup, Drugcombsdown, Disease, Gwas, TissueEx, TissueTar)

# What the summary of a result says of what it does not name.
EMPTY = {'genesupin': 0, 'genesdownin': 0, 'genesup': 0, 'genesdown': 0, 'combin': '', 'own': '', 'asked': ''}


def keep(tables, **summary):
    """Keeps the result of a query in place of the oldest one and returns the number its pages go by.

    tables: {model: the rows of the result in that table, each a dict of its fields, in the order to show them};
    summary: the fields of Params the tool fills in."""
    place = usage.next_result_slot()
    # One transaction for the whole result: a page never sees half of it.
    with transaction.atomic():
        others = set(Params.objects.exclude(id=place).values_list('query', flat=True))
        query = random.randint(1, 1000000)
        while query in others:
            query = random.randint(1, 1000000)
        for model in TABLES:
            model.objects.filter(nuser=place).delete()
            model.objects.bulk_create([model(idd=i, nuser=place, query=query, **row)
                                       for i, row in enumerate(tables.get(model, ()), start=1)])
        Params.objects.update_or_create(id=place, defaults={**EMPTY, **summary, 'query': query})
    return query
