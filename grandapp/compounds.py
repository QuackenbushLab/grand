"""One PubChem identifier for a compound, from the two sources that describe it.

The 2,858 compounds that have a page of their own are described twice: by the Drug Repurposing Hub,
which gives a page its mass, structure, clinical phase, mechanism and targets, and by CLUE, which gives
CLUEreg its targeting profile and the identifiers of its result tables.  The two often name a different
PubChem record of the same substance, and sometimes only one of them names any, so a page could show no
identifier while a result table showed one, as /drugs/ABC-294640_drug/ did.

An identifier is shown where the two sources are talking about the same compound, and the first block of
the InChIKey says whether they are: it stands for the skeleton of the molecule, while the blocks after it
hold the stereochemistry and the charge, which separate records of one substance differ in.
"""

# What either source writes where it has no value.
MISSING = {'', 'nan', 'none', '-666', 'na', 'null'}


def missing(value):
    return value is None or str(value).strip().lower() in MISSING


def shown(value):
    """A value of the compound table as a page shows it: empty where the source has nothing, which CLUE
    writes as -666 and pandas reads as nan."""
    return '' if missing(value) else str(value).strip()


def number(value):
    """A PubChem id as it is compared: the identifiers are written both as 616479 and as 616479.0."""
    return '' if missing(value) else str(value).strip().split('.')[0]


def skeleton(key):
    """The first block of an InChIKey, which two records of the same substance share."""
    return '' if missing(key) else str(key).strip().split('-')[0].upper()


def agreed(hubId, hubKey, clueId, clueKey):
    """The PubChem id of a compound, and why, from what the hub and CLUE say about it.

    Returns (the id or '', a word for what happened): 'agreed' where both name the same record,
    'same compound' where they name two records of one substance and the hub's is taken, 'only source'
    where one source names a record and nothing contradicts it, 'disagree' where the two describe
    different molecules, so that no identifier is shown, and 'none' where neither has one.
    """
    hubId, clueId = number(hubId), number(clueId)
    sameMolecule  = bool(skeleton(hubKey)) and skeleton(hubKey) == skeleton(clueKey)
    if hubId and clueId:
        if hubId == clueId:
            return hubId, 'agreed'
        return (hubId, 'same compound') if sameMolecule else ('', 'disagree')
    if hubId or clueId:
        # Nothing contradicts the one identifier there is unless the other source, which has none,
        # describes another molecule.
        bothKeys = bool(skeleton(hubKey)) and bool(skeleton(clueKey))
        if bothKeys and not sameMolecule:
            return '', 'disagree'
        return hubId or clueId, 'only source'
    return '', 'none'
