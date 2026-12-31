"""The tables of phenotypic variables of the pages, one row a sample, as the API serves them (/api/v1/phenotypes/).

The database keeps them as their sources wrote them: the sex of a sample is in `gender`, `sex` or `donor_sex`, as 1,
MALE, male or M.  Here a variable has one name and one spelling in every table, a number is a number, and a value the
source does not have is null.  The tables hold what the pages show of the samples; the variables GTEx does not publish
(views.NON_PUBLIC_SAMPLE_FIELDS) are not among them."""
import functools
import operator
import re

from django.db.models import F, FloatField, Q
from django.db.models.functions import Cast
from django.db.models.lookups import Exact

from . import lungsets, models

BUCKET = 'https://granddb.s3.us-east-2.amazonaws.com/'

# What the sources write where they have no value, besides the codes in brackets of TCGA ([Not Available]).
MISSING = {'', '-', 'na', 'nan', 'none', 'not reported', 'not found', '-666'}


def known(stored):
    """The text of a cell, or None if it says that there is no value."""
    text = '' if stored is None else str(stored).strip()
    return None if text.lower() in MISSING or re.fullmatch(r'\[.*\]', text) else text


class NoSuchValue(ValueError):
    """A value no sample can have, in words for whoever asked for it."""


class Text:
    """A variable of a table: its name here, the field that holds it, and what it is."""
    selects = True          # a request can ask for the samples that have a certain value

    def __init__(self, name, field, about):
        self.name, self.field, self.about = name, field, about
        self.fields = (field,)

    def read(self, row):
        return known(row[self.field])

    def matching(self, wanted):
        """The condition for the rows with this value, capitals or not."""
        return Q(**{self.field + '__iexact': wanted})


class Word(Text):
    """Text written in capitals by one source and in small letters by another, or 2.0 for 2."""
    def read(self, row):
        text = known(row[self.field])
        return text and re.sub(r'^(\d+)\.0$', r'\1', text.lower())

    def matching(self, wanted):
        return super().matching(wanted) | (super().matching(wanted + '.0') if wanted.isdigit() else Q())


class Prefixed(Text):
    """Text that the source writes after the name of the variable, as in "tp53 mutation status: WT"."""
    def __init__(self, name, field, about, prefix):
        super().__init__(name, field, about)
        self.prefix = prefix

    def read(self, row):
        text = known(row[self.field])
        return text[len(self.prefix):] if text and text.startswith(self.prefix) else None

    def matching(self, wanted):
        return super().matching(self.prefix + wanted)


class Coded(Text):
    """A variable with few values, each under one word whatever the source writes for it."""
    def __init__(self, name, field, about, words):
        super().__init__(name, field, about)
        self.words = {word: (word,) + codes for word, codes in words.items()}
        self.word  = {code: word for word, codes in self.words.items() for code in codes}

    def read(self, row):
        return self.word.get(str(row[self.field]).strip().lower())

    def matching(self, wanted):
        if wanted.lower() not in self.word:
            raise NoSuchValue("'%s' is one of: %s." % (self.name, ', '.join(self.words)))
        codes = self.words[self.word[wanted.lower()]]
        return functools.reduce(operator.or_, (Q(**{self.field + '__iexact': code}) for code in codes))


class Number(Text):
    def read(self, row):
        try:
            value = float(known(row[self.field]) or 'nan')
        except ValueError:
            return None
        if value - value != 0:                                  # not a number, or infinite
            return None
        return int(value) if value.is_integer() else value

    def matching(self, wanted):
        try:
            number = float(wanted)
        except ValueError:
            raise NoSuchValue("'%s' is a number." % self.name)
        same = Q(Exact(Cast(F(self.field), FloatField()), number))
        # The database reads a text without a number, such as NA, as 0.
        return same if number else same & Q(**{self.field + '__regex': r'^\s*[-+]?[0-9.]'})


class Tissue(Text):
    """The tissue under the name of /api/v1/tissueapi/ (Artery aorta), stored as Artery_aorta_tissue."""
    RENAMED = {'Muscle skeletal': 'Skeletal muscle'}

    def read(self, row):
        name = row[self.field].replace('_', ' ').removesuffix(' tissue')
        return self.RENAMED.get(name, name)

    def matching(self, wanted):
        name = re.sub(r'[\s_]+', ' ', wanted).lower().removesuffix(' tissue')
        name = {new.lower(): old for old, new in self.RENAMED.items()}.get(name, name)
        return super().matching(name.replace(' ', '_') + '_tissue')


class Size(Text):
    selects = False

    def read(self, row):
        text = known(row[self.field])
        return None if text == '0' else text


class Address(Text):
    """The address of a file: what the field holds, or `pattern` filled in with the fields it names."""
    selects = False

    def __init__(self, name, field, about, pattern=None):
        super().__init__(name, field, about)
        self.pattern = pattern
        if pattern:
            self.fields = tuple(re.findall(r'{(\w+)}', pattern))

    def read(self, row):
        text = self.pattern.format(**row) if self.pattern else known(row[self.field])
        return text if text and text.startswith('https://') else None


# ---------------------------------------------------------------- variables that several tables have

SEXES = {'male': ('1', '1.0', 'm'), 'female': ('2', '2.0', 'f')}
STATES = {'alive': ('0', '0.0'), 'dead': ('1', '1.0')}


def sex(field='gender'):
    return Coded('sex', field, 'male or female', SEXES)


def vital_status(field='vital_status'):
    return Coded('vital_status', field, 'alive or dead', STATES)


def age(field='age_at_initial_pathologic_diagnosis', about='age at diagnosis, in years'):
    return Number('age', field, about)


def network(about='address of the network of the sample, null if it has none', field='link', size='size'):
    return [Address('network', field, about), Size('network_size', size, 'size of that file')]


GTEX_DONOR = [
    Text('sample', 'sampleid', 'GTEx sample (SAMPID)'),
    Text('subject', 'subjectid', 'GTEx donor (SUBJID)')]
GTEX_VARIABLES = [
    sex(),
    Text('age', 'age', 'age of the donor in years, by tens (AGE)'),
    Number('dthhrdy', 'dthhrdy', 'Hardy scale of the death, 0 to 4 (DTHHRDY)'),
    Number('smatsscr', 'smatsscr', 'autolysis score, 0 to 3 (SMATSSCR)'),
    Number('smrin', 'smrin', 'RNA integrity number (SMRIN)'),
    Text('smts', 'smts', 'tissue type, the area the sample was taken from (SMTS)'),
    Text('smubrid', 'smubrid', 'Uberon or EFO identifier of the location (SMUBRID)'),
    Number('smtsisch', 'smtsisch', 'total ischemic time, in minutes (SMTSISCH)')]
GTEX_READS = [
    Text('smtsd', 'smtsd', 'tissue type in more detail (SMTSD)'),
    Number('smmncpb', 'smmncpb', 'mean coverage per base (SMMNCPB)'),
    Number('smgnsdtc', 'smgnsdtc', 'genes detected (SMGNSDTC)')]

TCGA_SAMPLE = Text('sample', 'sample', 'TCGA sample')
RACE        = Word('race', 'race', 'race')
ETHNICITY   = Word('ethnicity', 'ethnicity', 'ethnicity')
WEIGHT      = Number('weight_kg', 'weight_kg_at_diagnosis', 'weight at diagnosis, in kg')
HEIGHT      = Number('height_cm', 'height_cm_at_diagnosis', 'height at diagnosis, in cm')
ORGAN       = Text('primary_site', 'primary_site', 'organ of the tumor')
DIAGNOSIS   = Text('diagnosis', 'primary_diagnosis', 'diagnosis, as a rule its ICD-10 code')
UICC_STAGE  = Word('stage', 'uicc_stage', 'tumor stage')
DEATH       = Number('days_to_death', 'time_to_event', 'time from diagnosis to death, in days')

TCGA_ORGAN  = [TCGA_SAMPLE, sex(), RACE, ETHNICITY, WEIGHT, HEIGHT, age(), ORGAN, UICC_STAGE, DIAGNOSIS, vital_status(), DEATH]
TCGA_GBM    = [
    Text('sample', 'submitter_id', 'TCGA sample'), Text('platform', 'platform', 'array of the expression data'), sex(), RACE, ETHNICITY,
    age('yearstobirth'), Text('histological_type', 'histologicaltype', 'histological type'),
    Number('year_of_diagnosis', 'dateofinitialpathologicdiagnosis', 'year of the diagnosis'),
    Coded('neoadjuvant_therapy', 'neoadjuvanttherapy', 'yes or no', {'yes': (), 'no': ()}),
    Coded('radiation_therapy', 'radiationtherapy', 'yes or no', {'yes': (), 'no': ()}),
    Number('karnofsky_score', 'karnofskyperformancescore', 'Karnofsky performance score'), vital_status('vitalstatus'),
    Number('days_to_death', 'daystodeath', 'time from diagnosis to death, in days'),
    Number('days_to_last_followup', 'daystolastfollowup', 'time from diagnosis to the last follow-up, in days')] + network()


class Table:
    """The samples of one source: the rows of `model` with the values of `only`, without those of `but`."""

    def __init__(self, name, model, about, source, page, variables, only=None, but=None):
        self.name, self.model, self.about, self.source, self.page = name, model, about, source, page
        self.variables = variables
        self.only, self.but = only or {}, but or {variables[0].field: 'All'}    # 'All' is the row of the file with all networks
        self.fields = sorted({field for variable in variables for field in variable.fields})
        self.selecting = {variable.name: variable for variable in variables if variable.selects}

    def rows(self, wanted=()):
        """The rows whose variables have the values of `wanted`, pairs of a name and the values it may have."""
        rows = self.model.objects.filter(**self.only).exclude(**self.but)
        for name, values in wanted:
            rows = rows.filter(functools.reduce(operator.or_, (self.selecting[name].matching(value.strip()) for value in values)))
        return rows.order_by('id').values(*self.fields)

    def sample(self, row):
        return {variable.name: variable.read(row) for variable in self.variables}


def lung(name, key, source, subject, age, *variables):
    """The samples of the lung networks computed for men and for women apart: a table for each data set and run, as on the
    pages (grandapp/lungsets.py), with the variables its source has."""
    entry = lungsets.BY_KEY[key]
    about = 'Samples of the %s networks computed for men and for women apart' % entry['type'].lower().replace('healthy ', '')
    return Table(name, models.Lungsample, about + (', run of ' + entry['run'] if entry['run'] else ''), source,
                 '/%s/' % lungsets.BACK[entry['page']],
                 [Text('sample', 'sample', 'sample, under the name its file has')]
                 + ([Text('subject', 'subject', subject)] if subject else []) + [sex('sex'), age, *variables] + network(),
                 only={'setname': key})


DECADE, AGE = GTEX_VARIABLES[1], age('age')
SMOKING     = Text('smoking', 'smoking', 'smoking history, in the words of the source')
AJCC_STAGE  = Word('stage', 'stage', 'AJCC tumor stage')
PATHOLOGIC  = Text('stage', 'stage', 'pathologic stage of the lymph nodes and of the tumor, as pN0pT1')
LUNG_TISSUE = Text('sample_type', 'sampletype', 'Lung adenocarcinoma, or Normal tissue next to the tumor')
LUNG = (
    lung('gtex-lung-2023-08', 'gtex_2023_08', 'GTEx v8', 'GTEx donor (SUBJID)', DECADE),
    lung('gtex-lung-2023-02', 'gtex_2023_02', 'GTEx v8', 'GTEx donor (SUBJID)', DECADE),
    lung('geo-lung', 'lgrc', 'GEO: GSE47460 (LGRC)', 'title of the sample in GEO', age('age', 'age, in years'), SMOKING),
    lung('tcga-luad-2023-08', 'tcga_2023_08', 'TCGA', 'TCGA barcode', AGE, SMOKING, AJCC_STAGE),
    lung('tcga-luad-2023-02', 'tcga_2023_02', 'TCGA', 'TCGA barcode', AGE, LUNG_TISSUE, SMOKING, AJCC_STAGE),
    lung('geo-luad-2023-08', 'gse68465_2023_08', 'GEO: GSE68465', 'title of the sample in GEO', AGE, SMOKING, PATHOLOGIC),
    lung('geo-luad-2023-01', 'gse68465_2023_01', 'GEO: GSE68465', 'title of the sample in GEO', AGE, SMOKING, PATHOLOGIC),
    lung('gis031-luad', 'gis031', 'East Asian cohort (GIS031)', None, AGE, SMOKING, Text('stage', 'stage', 'tumor stage, I to IV')))

TABLES = {table.name: table for table in (
    Table('gtex', models.Tissuesample, 'Samples of the tissue networks, and of those of the lymphoblastoid and fibroblast cell lines',
          'GTEx v6', '/tissues/',
          GTEX_DONOR + [Tissue('tissue', 'grdid', 'tissue, under its name in /api/v1/tissueapi/')] + GTEX_VARIABLES + GTEX_READS + network()),
    Table('gtex-thyroid', models.Tissuesamplethy, 'Samples of the BONOBO networks of the thyroid', 'GTEx v8', '/tissues/Thyroid_tissue/',
          GTEX_DONOR + GTEX_VARIABLES + [Number('proxy_age', 'proxage', 'middle of the ten years of `age`')] + network()),
    Table('gtex-lcl', models.Tissuesampleegret, 'Samples of the EGRET networks of K562 and GM12878', 'GTEx v7', '/cell/k562/',
          GTEX_DONOR + [variable for variable in GTEX_VARIABLES if variable.name != 'smatsscr'] + GTEX_READS),
    Table('1000genomes', models.Egret, 'Individuals of the EGRET networks of lymphoblastoid cell lines, iPSC and cardiomyocytes made from iPSC',
          '1000 Genomes', '/cell/lcl/',
          [Text('sample', 'sample', 'individual of the 1000 Genomes Project'),
           Coded('cell', 'net', 'cell of the network: lcl, ipsc or cm (cardiomyocyte)', {'lcl': (), 'ipsc': (), 'cm': ()}),
           Text('biosample', 'idd', 'BioSample identifier'), sex('sex'),
           Text('population', 'code', 'code of the population'), Text('population_name', 'name', 'population'),
           Text('superpopulation', 'supcode', 'code of the superpopulation'), Text('superpopulation_name', 'supname', 'superpopulation'),
           Text('data_collections', 'datac', 'collections of the 1000 Genomes Project with data of the individual'),
           Address('network', 'reflink', 'address of the network of the sample', BUCKET + 'cells/networks/{reflink}{sample}.csv'),
           Size('network_size', 'size1', 'size of that file')]),
    Table('ccle', models.Cellsample, 'Cancer cell lines', 'CCLE (DepMap)', '/cell/',
          [Text('sample', 'depmap', 'DepMap identifier'), Text('name', 'stripcellname', 'name of the cell line'),
           Text('ccle_name', 'cclename', 'name in CCLE'), Number('cosmic_id', 'cosmicid', 'COSMIC identifier'), sex('sex'), RACE,
           age('age', 'age of the donor, in years'), Text('cancer', 'disease', 'cancer type'), Text('subtype', 'subtype', 'cancer subtype'),
           Text('tcga_code', 'tcga', 'TCGA code of the cancer'), Text('origin', 'prim', 'Primary or Metastasis'),
           Word('site', 'collsite', 'anatomic site of collection'), Text('culture', 'culture', 'kind of culture'),
           Text('provider', 'source', 'source of the cell line'), Number('doubling_time', 'doublt', 'doubling time, in hours'),
           Number('mutation_rate', 'mutrate', 'mutation rate'), Number('cas9_activity', 'cas9act', 'Cas9 activity, in percent'),
           Coded('mirna_network', 'isdragon', 'yes for the samples of the miRNA network (DRAGON), otherwise no', {'yes': ('dragon',), 'no': ('-',)}),
           Address('network', 'depmap', 'address of the network of the sample', BUCKET + 'cells/networks/ccle/{depmap}.csv'),
           Size('network_size', 'size', 'size of that file')], only={'presexp': '1'}),
    Table('lincs', models.Drugsample, 'Drug samples', 'LINCS L1000', '/drugs/',
          [Text('sample', 'sig_id', 'signature in LINCS'), Text('drug', 'pert_iname', 'drug, under its name in /api/v1/drugapi/'),
           Text('cell', 'cell_id', 'cell line'), Text('dose', 'pert_idose', 'dose, as LINCS writes it'),
           Text('time', 'pert_itime', 'time after which the sample was taken'), Text('cell_type', 'cell_type', 'cell type'),
           Text('sample_type', 'sample_type', 'sample type'), Text('subtype', 'subtype', 'sample subtype'),
           Text('primary_site', 'primary_site', 'primary site'), Text('growth', 'original_growth_pattern', 'original growth pattern'),
           age('donor_age', 'age of the donor, in years'), sex('donor_sex'), Word('ethnicity', 'donor_ethnicity', 'ethnicity of the donor'),
           Address('gene_targeting', 'links', 'address of the gene targeting scores of the sample'),
           Address('tf_targeting', 'linksTF', 'address of its TF targeting scores')], but={'cell_id': 'All'}),
    Table('tcga', models.Cancerpheno, 'Samples of the cancers that have no table of their own below', 'TCGA', '/cancers/',
          [TCGA_SAMPLE, Text('cancer', 'tumorID', 'TCGA code of the cancer, as in the address of its page'), sex(), RACE,
           Word('stage', 'ajcc', 'AJCC tumor stage'), age('age'), vital_status(),
           Number('days_to_last_followup', 'days_to_last_followup', 'time from diagnosis to the last follow-up, in days')] + network(),
          but={'tumorID__in': ('COAD', 'GBM', 'LIHC', 'PAAD')}),
    Table('tcga-brca', models.Breastsample, 'Breast cancer samples', 'TCGA', '/cancers/BRCA_cancer/', TCGA_ORGAN + network()),
    Table('tcga-cesc', models.Cervixsample, 'Cervix cancer samples', 'TCGA', '/cancers/CESC_cancer/', TCGA_ORGAN),
    Table('tcga-coad', models.Tcgasample, 'Colon cancer samples', 'TCGA', '/cancers/COAD_cancer/',
          [TCGA_SAMPLE, Text('platform', 'platform', 'platform of the expression data'), sex(), RACE, WEIGHT, HEIGHT, age(),
           Word('site', 'anatomic_neoplasm_subdivision', 'part of the colon'), UICC_STAGE, vital_status(),
           Number('years_to_event', 'time_to_event', 'time from diagnosis to death or to the last follow-up, in years')]
          + network('address of the network of the sample in the study of sex differences (netZooM 0.1), null if it has none')
          + [Address('network_2', 'link2', 'address of its network in the study of tcga-data-nf (netZooPy 0.9.13), null if it has none'),
             Size('network_2_size', 'size2', 'size of that file')]),
    Table('tcga-gbm-1', models.Ggbmd1sample, 'Glioblastoma samples, first dataset', 'TCGA', '/cancers/GBM_cancer/', TCGA_GBM),
    Table('tcga-gbm-2', models.Ggbmd2sample, 'Glioblastoma samples, second dataset', 'TCGA', '/cancers/GBM_cancer/', TCGA_GBM),
    Table('tcga-lihc', models.Liversample, 'Liver cancer samples', 'TCGA', '/cancers/LIHC_cancer/', TCGA_ORGAN + network()),
    Table('tcga-paad', models.Pancreassample, 'Pancreatic cancer samples', 'TCGA', '/cancers/PAAD_cancer/',
          [TCGA_SAMPLE, sex(), RACE, ETHNICITY, age(), ORGAN,
           Coded('subtype', 'subtype', 'basal-like or classical', {'basal-like': ('1',), 'classical': ('2',)}),
           UICC_STAGE, DIAGNOSIS, vital_status(), DEATH]
          + network('address of the network of the sample in the gene targeting study (netZooR 0.9), null if it has none')
          + [Address('network_2', 'link2', 'address of its network in the study of tcga-data-nf (netZooPy 0.9.13), null if it has none'),
             Size('network_2_size', 'size2', 'size of that file')]),
    Table('geo-brca', models.Gse197sample, 'Breast cancer samples', 'GEO: GSE19783', '/cancers/BRCA_cancer/',
          [Text('sample', 'sample', 'GEO sample'), sex(), Prefixed('subtype', 'subtype', 'cancer subtype', 'breast cancer subtype: '),
           Prefixed('tp53', 'mutation', 'WT, or Mut if TP53 is mutated', 'tp53 mutation status: '),
           Text('her2', 'her2', 'HER2 status, Positive or Negative'),
           Text('estrogen_receptor', 'estrogen', 'status of the estrogen receptor, Positive or Negative'),
           Text('vital_status', 'vital_status', 'Alive, or the kind of death'),
           Number('months_to_event', 'time_to_event', 'disease-free survival time, in months')] + network()),
    Table('geo-coad', models.Geosample, 'Colon cancer samples', 'GEO: five series', '/cancers/COAD_cancer/',
          [Text('sample', 'sample', 'GEO sample'), Text('series', 'geoid', 'GEO series'), sex(), RACE, age(),
           Word('site', 'tumor_location', 'part of the colon'), UICC_STAGE, vital_status(),
           Number('years_to_event', 'time_to_event', 'time from diagnosis to death or to the last follow-up, in years')] + network()),
    Table('geo-gbm', models.Ggnsample, 'Glioblastoma samples of the German Glioma Network', 'GEO', '/cancers/GBM_cancer/',
          [Text('sample', 'sample', 'GEO sample'), Text('survival', 'survival', 'short-term, intermediate or long-term')] + network()),
    *LUNG)}
