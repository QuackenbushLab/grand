"""Gene symbols as mygene.info gives them, kept on the server.

A network that names its genes by Ensembl id is drawn with their symbols, and every drawing asked
mygene.info for the symbols of its hundred or so genes: about a second of each request, and no
drawing at all while mygene.info could not be reached.  Each answer is now kept in one file
(settings.GRAND_GENE_NAMES), that a name has no symbol included, and mygene.info is asked only for
the names not yet in it.  An answer stands for settings.GRAND_GENE_NAMES_DAYS days; after that the
name is asked again, so that a renamed gene is followed, and the old answer serves only if
mygene.info cannot be reached at that moment.  A name that could never be asked keeps its own
spelling in the drawing (views.geneSymbols)."""
import os
import time

import numpy as np
from django.conf import settings

from . import tables

_kept = {'path': None, 'seen': None, 'answers': {}}     # the file as this process last read it


def on():
    """Whether the server keeps the answers at all."""
    return bool(settings.GRAND_GENE_NAMES)


def symbols(names, ask):
    """The symbol of each name, None where mygene.info has none.  ask: a function that puts a list
    of names to mygene.info and gives back their symbols in the same way."""
    names = list(names)
    if not on():
        return ask(names) if names else []
    answers, now = _answers(), time.time()
    fresh  = now - settings.GRAND_GENE_NAMES_DAYS * 86400
    wanted = [name for name in dict.fromkeys(names) if name not in answers or answers[name][1] < fresh]
    if wanted:
        try:
            found = ask(wanted)
        except Exception:
            if any(name not in answers for name in wanted):
                raise
            found = None        # the answers kept serve, old as they are
        if found is not None:
            answers = _keep({name: (symbol, now) for name, symbol in zip(wanted, found)})
    return [answers[name][0] for name in names]


def kept(names):
    """The symbol the server has for each name, None for a name it has no answer for: what is
    left to label a drawing with while mygene.info cannot be reached."""
    answers = _answers() if on() else {}
    return [answers[name][0] if name in answers else None for name in names]


def count():
    """How many names have an answer on the server."""
    return len(_answers()) if on() else 0


def _answers():
    """The answers kept: name -> (symbol or None, when it was given).  The file is read again
    whenever another process has written it."""
    path = settings.GRAND_GENE_NAMES
    try:
        seen = os.stat(path).st_mtime_ns
    except OSError:
        seen = None
    if (path, seen) != (_kept['path'], _kept['seen']):
        answers = {}
        if seen is not None:
            try:
                with np.load(path, allow_pickle=False) as stored:
                    for name, symbol, found, when in zip(stored['names'].tolist(), stored['symbols'].tolist(),
                                                         stored['found'].tolist(), stored['when'].tolist()):
                        answers[name] = (symbol if found else None, when)
            except (OSError, ValueError, KeyError):
                answers = {}    # a file that cannot be read is made again
        _kept.update(path=path, seen=seen, answers=answers)
    return _kept['answers']


def _keep(new):
    """Add answers to the file.  Two processes writing at the same moment may lose the answers of
    one of them, which are then asked again."""
    answers = dict(_answers())
    answers.update(new)
    names = list(answers)
    tables.store(settings.GRAND_GENE_NAMES,
                 names=tables.names(names),
                 symbols=tables.names(answers[name][0] or '' for name in names),
                 found=np.array([answers[name][0] is not None for name in names], dtype=bool),
                 when=np.array([answers[name][1] for name in names], dtype='float64'))
    _kept.update(path=settings.GRAND_GENE_NAMES, seen=os.stat(settings.GRAND_GENE_NAMES).st_mtime_ns, answers=answers)
    return answers
