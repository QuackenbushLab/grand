"""The names of genes and of TFs, in the formats visitors have, as the databases of GRAND spell them.

CLUEreg lists its genes by Ensembl gene id and its TFs by symbol, and the enrichment tool lists its TFs
by symbol.  A visitor's list may hold any of the identifiers a pipeline leaves behind: symbols of today
or of some years ago, Ensembl ids with or without their version, transcripts, proteins, Entrez or HGNC
numbers, UniProt accessions, RefSeq numbers, microarray probes, and the gene names a spreadsheet turned
into dates (SEPT9 read as 9-Sep).  Everything that is not already a name of the database is put to
mygene.info, which knows them all.

What a name is is worked out from its shape, and only to tell the visitor what was read (Validate on the
forms, and the line above a result table); mygene.info is asked over all of those scopes at once and
gives the gene that fits best.

Nothing here touches the network: `ask` does, and views.py passes it in, so these rules can be tested
without it.
"""
import re

# What a name looks like, and what we call that format.  Tried in this order.
SHAPES = (
    ('Ensembl gene id',       re.compile(r'^ENSG\d{6,}$', re.I)),
    ('Ensembl transcript id', re.compile(r'^ENST\d{6,}$', re.I)),
    ('Ensembl protein id',    re.compile(r'^ENSP\d{6,}$', re.I)),
    ('RefSeq id',             re.compile(r'^[NX][MRP]_\d+$', re.I)),
    ('probe id',              re.compile(r'^\d+_(?:[a-z]+_)?at$', re.I)),
    ('UniProt accession',     re.compile(r'^(?:[OPQ]\d[A-Z\d]{3}\d|[A-NR-Z]\d(?:[A-Z][A-Z\d]{2}\d){1,2})$', re.I)),
    ('Entrez or HGNC id',     re.compile(r'^\d+$')),
    ('spreadsheet date',      re.compile(r'^(?:(\d{1,2})-(MAR|SEP|DEC)|(MAR|SEP|DEC)-(\d{1,2}))$', re.I)),
)

# The scopes mygene.info is asked over, in the order it ranks ties: a name that is a symbol is that gene.
SCOPES = ['symbol', 'alias', 'prev_symbol', 'ensembl.gene', 'ensembl.transcript', 'ensembl.protein',
          'entrezgene', 'hgnc', 'uniprot', 'refseq', 'reporter']

# A gene name a spreadsheet turned into a date is read as the symbol of that time (SEPT9, MARCH8), which
# mygene.info follows to the symbol of today.  Two of them are not one gene: 1-MAR is MARCH1 or MARC1,
# 2-MAR is MARCH2 or MARC2, and a guess would quietly answer about the wrong gene.
A_DATE = SHAPES[-1][1]
FAMILY = {'MAR': 'MARCH', 'SEP': 'SEPT', 'DEC': 'DEC'}
AMBIGUOUS_DATES = {'1-MAR': ('MARCH1', 'MARC1'), '2-MAR': ('MARCH2', 'MARC2')}

# What the pages say of each name.
OWN       = 'a name of the database'
READ_AS   = 'read as %s'
NOT_FOUND = 'not found'
NOT_IN_DB = 'not in the database'
AMBIGUOUS = 'could be %s or %s; please write the one you mean'


def tidy(name):
    """A name as it is looked up: without the blanks around it, without the version of an Ensembl id
    (ENSG00000141510.18), and without the HGNC: before a number."""
    name = str(name).strip()
    if re.match(r'^ENS[GTP]\d{6,}\.\d+$', name, re.I):
        name = name.partition('.')[0]
    if re.match(r'^HGNC:\d+$', name, re.I):
        name = name.partition(':')[2]
    return name


def shapeOf(name):
    """What format a name looks like: one of the names in SHAPES, or 'symbol' for anything else."""
    for shape, pattern in SHAPES:
        if pattern.match(name):
            return shape
    return 'symbol'


def dateGene(name):
    """The symbol a date stands for (9-SEP -> SEPT9); None for a date that is two genes, and for
    anything that is not one."""
    found = A_DATE.match(name)
    if found is None:
        return None
    number, month = (found.group(1), found.group(2)) if found.group(1) else (found.group(4), found.group(3))
    if '%s-%s' % (number, month.upper()) in AMBIGUOUS_DATES:
        return None
    return FAMILY[month.upper()] + number


class Name:
    """One name of a visitor's list, and what became of it."""

    def __init__(self, given):
        self.given    = str(given)
        self.asked    = tidy(given)
        self.shape    = shapeOf(self.asked)
        self.database = None      # the name the database uses, once it is known
        self.note     = ''        # what to tell the visitor about this name
        self.wasDate  = None      # the symbol a spreadsheet had turned into a date

    @property
    def found(self):
        return self.database is not None

    def told(self):
        """This name as the Validate box and the result pages list it."""
        return {'name': self.given, 'format': self.shape, 'database': self.database, 'note': self.note}


class Conversion:
    """A whole list: the names as the database spells them, and what was made of each one."""

    def __init__(self, names):
        self.names = list(names)

    @property
    def converted(self):
        """The names the database uses, each once, in the order they were given."""
        return list(dict.fromkeys(name.database for name in self.names if name.found))

    @property
    def unknown(self):
        return [name for name in self.names if not name.found]

    def told(self):
        """The sentence the forms show when Validate is pressed."""
        if not self.names:
            return 'Nothing to read: the list is empty.'
        found   = [name for name in self.names if name.found]
        changed = [name for name in found if name.database != name.given]
        said    = ['%d of the %d %s can be read' % (len(found), len(self.names), 'name' if len(self.names) == 1 else 'names')]
        if changed:
            said.append('%d of them under another name (%s)'
                        % (len(changed), ', '.join('%s as %s' % (name.given, name.database) for name in changed[:3])
                           + (', and more' if len(changed) > 3 else '')))
        if self.unknown:
            said.append('%d %s not in it: %s' % (len(self.unknown), 'is' if len(self.unknown) == 1 else 'are',
                                                 ', '.join(name.given for name in self.unknown[:8])
                                                 + (', and more' if len(self.unknown) > 8 else '')))
        return '; '.join(said) + '.'


def convert(names, how='sym', known=(), aliases=None, ask=None):
    """A visitor's list as the database spells it.

    names: the names as they were typed.  how: 'sym' for a database of symbols, 'ens' for one of
    Ensembl gene ids.  known: the names the database uses; a name among them is kept as it is typed, so
    a database that still lists a symbol mygene.info has since renamed keeps matching.  aliases: other
    names for those names (views.databaseAliases), so a query may also use the current symbol of a gene
    the database lists under an older one.  ask: a function that puts the names mygene.info must answer
    for to it, and gives back {name: [the gene's names, best first]} for the field `how` asks for.

    Returns a Conversion.  A name mygene.info has no answer for, or whose gene the database does not
    hold, is in `unknown` with the reason; nothing is guessed.
    """
    known   = {str(name) for name in known}
    aliases = aliases or {}
    read    = [Name(name) for name in names]
    toAsk   = []
    for name in read:
        date = A_DATE.match(name.asked)
        if date is not None:
            gene = dateGene(name.asked)
            if gene is None:
                both = AMBIGUOUS_DATES['%s-%s' % (date.group(1) or date.group(4), (date.group(2) or date.group(3)).upper())]
                name.note = AMBIGUOUS % both
                continue
            name.wasDate, name.asked = gene, gene
        for spelling in (name.given, name.asked, aliases.get(name.asked), aliases.get(name.asked.upper())):
            if spelling in known:
                name.database = spelling
                break
        if name.found:
            name.note = OWN if name.database == name.given else READ_AS % name.database
        else:
            toAsk.append(name)
    if toAsk:
        # mygene.info is asked once for each name, however many lists it is in.
        answers = ask(sorted({name.asked for name in toAsk}), how) if ask is not None else {}
        for name in toAsk:
            for found in answers.get(name.asked, ()):
                if not known or found in known:
                    name.database = found
                    name.note     = OWN if known and found == name.given else READ_AS % found
                    break
            if not name.found:
                name.note = NOT_IN_DB if answers.get(name.asked) else NOT_FOUND
    for name in read:
        if name.wasDate and name.note:
            name.note += ' (a spreadsheet had turned %s into a date)' % name.wasDate
    return Conversion(read)
