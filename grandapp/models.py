import code
from posixpath import supports_unicode_filenames
from unicodedata import name
from django.db import models
from django.utils import timezone

class Gse197sample(models.Model):
    sample    = models.CharField(max_length=200)
    geoid     = models.CharField(max_length=200)
    source    = models.CharField(max_length=200)
    subtype   = models.URLField(max_length=200)
    mutation  = models.URLField(max_length=200)
    death     = models.CharField(max_length=200)
    survival  = models.CharField(max_length=200)
    estrogen  = models.CharField(max_length=200)
    her2      = models.CharField(max_length=200)
    gender    = models.CharField(max_length=200)
    vital_status   = models.CharField(max_length=200)
    time_to_event  = models.CharField(max_length=200)
    tumor_location = models.CharField(max_length=200)
    size = models.CharField(max_length=200)
    link = models.CharField(max_length=200)
    sampleclean = models.CharField(max_length=200)

class Celllanding(models.Model):
    cancer    = models.CharField(max_length=200)
    tool      = models.CharField(max_length=200)
    netzoo    = models.CharField(max_length=200)
    netzooLink= models.URLField(max_length=200)
    cancerLink= models.URLField(max_length=200)
    netzooRel = models.CharField(max_length=200)
    network   = models.URLField()
    ppi       = models.URLField()
    ppiLink   = models.URLField()
    motif     = models.URLField()
    expression= models.URLField()
    expLink   = models.URLField()
    tfs       = models.IntegerField()
    genes     = models.IntegerField()
    refs      = models.URLField(default='#')
    refs2     = models.URLField(default='#')
    refs3     = models.URLField(default='#')
    samples   = models.IntegerField(default=0)
    cardref   = models.CharField(max_length=200)
    script    = models.CharField(max_length=200)
    dataset   = models.CharField(max_length=200)
    cancerref = models.CharField(max_length=200)
    reg       = models.CharField(max_length=200)
    eqtl      = models.CharField(max_length=200)
    qbic      = models.CharField(max_length=200)
    genotype  = models.CharField(max_length=200)
    motifDesc = models.CharField(max_length=200)
    awsname   = models.CharField(max_length=200)
    tissue    = models.CharField(max_length=200)
    datalink  = models.CharField(max_length=200)
    vis       = models.CharField(max_length=200)
    # The precision the tool was run with: 'D' for double, 'S' for single (the Precision column).
    precision = models.CharField(max_length=1, default='D')
    # The version of the networks, and the day its files were added to the bucket: networks that are computed or
    # labeled again are the next version (src/builddbDf/README.md, "Versions").
    version   = models.IntegerField(default=1)
    versionDate = models.DateField(null=True, blank=True)
    # What changed with this version, in one line: "Corrected 31 of the 10,701 gene names. Same motif and PPI."
    versionChange = models.CharField(max_length=200, default='', blank=True)
    # The versions before it, the last one first, each with its day (or its month, where only that is known), what changed
    # with it and the address of its file: [{"version": 2, "date": "2026-12-18", "change": "...", "network": "..."},
    # {"version": 1, "date": "2021-01"}].  The first one has no change.
    history   = models.JSONField(default=list, blank=True)

class Egret(models.Model):
    sample    = models.CharField(max_length=200)
    sex       = models.CharField(max_length=200)
    idd       = models.CharField(max_length=200)
    code      = models.CharField(max_length=200)
    name      = models.CharField(max_length=200)
    supcode   = models.CharField(max_length=200)
    supname   = models.CharField(max_length=200)
    iid       = models.CharField(max_length=200)
    datac     = models.CharField(max_length=200)
    size1      = models.CharField(max_length=200)
    type      = models.CharField(max_length=200)
    cleanname1      = models.CharField(max_length=200)
    net      = models.CharField(max_length=200)
    reflink      = models.CharField(max_length=200)
    diffexp       = models.CharField(max_length=400)
    diffexpgenes  = models.CharField(max_length=400)
    difftar       = models.CharField(max_length=400)
    difftargenes       = models.CharField(max_length=400)
    presexp       = models.CharField(max_length=400)

class Cell(models.Model):
    disease    = models.CharField(max_length=400)
    ncells     = models.IntegerField()

class Cellpage(models.Model):
    tissue   = models.CharField(max_length=400)
    method   = models.CharField(max_length=400)
    data     = models.CharField(max_length=400)
    typenet  = models.CharField(max_length=400)
    condition=  models.CharField(max_length=400)
    methodrefs   = models.CharField(max_length=400)
    datarefs     = models.CharField(max_length=400)
    urllinks     = models.CharField(max_length=400)
    reg       = models.CharField(max_length=400)
    reg2      = models.CharField(max_length=400)
    method2   = models.CharField(max_length=400)
    methodrefs2  = models.CharField(max_length=400)
    method3   = models.CharField(max_length=400)
    methodrefs3  = models.CharField(max_length=400)

class Cellsample(models.Model):
    depmap        = models.CharField(max_length=400)
    stripcellname = models.CharField(max_length=400)
    cclename      = models.CharField(max_length=400)
    cosmicid      = models.CharField(max_length=400)
    sex           = models.CharField(max_length=400)
    source        = models.CharField(max_length=400)
    culture       = models.CharField(max_length=400)
    cas9act       = models.CharField(max_length=400)
    collsite      = models.CharField(max_length=400)
    prim          = models.CharField(max_length=400)
    disease       = models.CharField(max_length=400)
    subtype       = models.CharField(max_length=400)
    age           = models.CharField(max_length=400)
    mutrate       = models.CharField(max_length=400)
    doublt        = models.CharField(max_length=400)
    tcga          = models.CharField(max_length=400)
    link          = models.CharField(max_length=400)
    race          = models.CharField(max_length=400)
    size          = models.CharField(max_length=400)
    dummy         = models.CharField(max_length=200)
    presexp       = models.CharField(max_length=400)
    diffexp       = models.CharField(max_length=400)
    diffexpgenes  = models.CharField(max_length=400)
    difftar       = models.CharField(max_length=400)
    difftargenes       = models.CharField(max_length=400)
    cleanname     = models.CharField(max_length=400)
    cleannamedis     = models.CharField(max_length=400)
    isdragon     = models.CharField(max_length=400)

class Druglanding(models.Model):
    number    = models.IntegerField(default=0)
    drug      = models.CharField(max_length=200)
    tool      = models.CharField(max_length=200)
    netzoo    = models.CharField(max_length=200)
    netzooRel = models.CharField(max_length=200)
    network   = models.URLField()
    ppi       = models.URLField()
    motif     = models.URLField()
    expression= models.URLField()
    tfs       = models.IntegerField()
    genes     = models.IntegerField()
    ppiLink   = models.CharField(max_length=200)
    refs      = models.URLField()
    samples   = models.IntegerField(default=0)
    expLink   = models.URLField()
    nnets     = models.IntegerField(default=0)
    druglink  = models.CharField(max_length=200)
    nsamples      = models.FloatField(default=0)
    avgtftar      = models.FloatField(default=0)
    avggenetar    = models.FloatField(default=0)
    moa       = models.CharField(max_length=400)
    indication    = models.CharField(max_length=400)
    precision = models.CharField(max_length=1, default='S')     # as in Celllanding
    version   = models.IntegerField(default=1)                  # as in Celllanding
    versionDate = models.DateField(null=True, blank=True)
    versionChange = models.CharField(max_length=200, default='', blank=True)
    history   = models.JSONField(default=list, blank=True)

class DrugResultUp(models.Model):
    idd       = models.IntegerField(default=0)
    drug      = models.CharField(max_length=400)
    overlap   = models.FloatField()
    cosine    = models.FloatField()
    query     = models.IntegerField(default=0)
    nuser     = models.IntegerField(default=0)
    altid           = models.CharField(max_length=400)
    inchi_key_prefix= models.CharField(max_length=400)
    inchi_key       = models.CharField(max_length=400)
    canonical_smiles= models.CharField(max_length=400)
    pubchem_cid     = models.CharField(max_length=400)
    orig      = models.CharField(max_length=400)
    pval = models.FloatField(default=0.1)
    qval = models.FloatField(default=0.1)
    tval = models.FloatField(default=0.1)
    zval = models.FloatField(null=True, blank=True, default=None)

class DrugResultDown(models.Model):
    idd       = models.IntegerField(default=0)
    drug      = models.CharField(max_length=400)
    overlap   = models.FloatField()
    cosine    = models.FloatField()
    query     = models.IntegerField(default=0)
    nuser     = models.IntegerField(default=0)
    altid           = models.CharField(max_length=400)
    inchi_key_prefix= models.CharField(max_length=400)
    inchi_key       = models.CharField(max_length=400)
    canonical_smiles= models.CharField(max_length=400)
    pubchem_cid     = models.CharField(max_length=400)
    orig      = models.CharField(max_length=400)
    pval = models.FloatField(default=0.1)
    qval = models.FloatField(default=0.1)
    tval = models.FloatField(default=0.1)
    zval = models.FloatField(null=True, blank=True, default=None)

class Drugcombsup(models.Model):
    drug1      = models.CharField(max_length=400)
    drug2      = models.CharField(max_length=400)
    cosine     = models.FloatField(default=0.1)
    abscosine     = models.FloatField(default=0.1)
    nuser      = models.IntegerField(default=0)
    idd        = models.IntegerField(default=0)
    query      = models.IntegerField(default=0)

class Drugcombsdown(models.Model):
    drug1      = models.CharField(max_length=400)
    drug2      = models.CharField(max_length=400)
    cosine     = models.FloatField(default=0.1)
    abscosine     = models.FloatField(default=0.1)
    nuser      = models.IntegerField(default=0)
    idd        = models.IntegerField(default=0)
    query      = models.IntegerField(default=0)

class Params(models.Model):
    id         = models.AutoField(primary_key=True)
    genesupin  = models.IntegerField(default=0)
    genesdownin= models.IntegerField(default=0)
    genesup    = models.IntegerField(default=0)
    genesdown  = models.IntegerField(default=0)
    query      = models.IntegerField(default=0)
    combin     = models.CharField(max_length=400)
    # What CLUEreg found for the visitor's own compound, as JSON; empty if the query had none.
    own        = models.TextField(blank=True, default='')
    # The names the query was made with, as the database names them, so that the page of a compound can mark
    # them in its targeting profile: JSON {'kind': 'gene' or 'tf', 'up': [...], 'down': [...]}.  Empty for the
    # results of the enrichment analysis, and for those CLUEreg kept before January 2027.
    asked      = models.TextField(blank=True, default='')

class Disease(models.Model):
    idd          = models.IntegerField(default=0)
    disease      = models.CharField(max_length=600)
    count        = models.IntegerField()
    intersect    = models.IntegerField()
    pval         = models.FloatField()
    qval         = models.FloatField()
    hpoId        = models.CharField(max_length=200)
    query        = models.IntegerField(default=0)
    nuser        = models.IntegerField(default=0)
    logpval      = models.FloatField()

class Gwas(models.Model):
    idd          = models.IntegerField(default=0)
    disease      = models.CharField(max_length=600)
    count        = models.IntegerField()
    intersect    = models.IntegerField()
    pval         = models.FloatField()
    qval         = models.FloatField()
    query        = models.IntegerField(default=0)
    nuser        = models.IntegerField(default=0)
    logpval      = models.FloatField()

class Tissue(models.Model):
    tissue    = models.CharField(max_length=200)
    nnets     = models.IntegerField(default=0)
    tool1     = models.CharField(max_length=200)
    tool2     = models.CharField(max_length=200)
    tool3     = models.CharField(max_length=200)
    tool4     = models.CharField(max_length=200)
    nettype   = models.CharField(max_length=200)
    reg       = models.CharField(max_length=200)
    tissuename= models.CharField(max_length=200)
    reftool1  = models.CharField(max_length=200)
    reftool2  = models.CharField(max_length=200)
    reftool3  = models.CharField(max_length=200)
    reftool4  = models.CharField(max_length=200)
    nsamples  = models.CharField(max_length=200)

class Cancer(models.Model):
    tissue    = models.CharField(max_length=200)
    cancerref = models.CharField(max_length=200)
    nnets     = models.CharField(max_length=200)
    nnets2    = models.CharField(max_length=200)
    nnets3    = models.CharField(max_length=200)
    nnetsref  = models.CharField(max_length=200)
    nnets2ref = models.CharField(max_length=200)
    nnets3ref = models.CharField(max_length=200)
    datasets  = models.CharField(max_length=200)
    datasets2     = models.CharField(max_length=200)
    datasetsref   = models.CharField(max_length=200)
    datasets2ref  = models.CharField(max_length=200)
    types     = models.CharField(max_length=200)
    cancer    = models.CharField(max_length=200)
    tcgacode  = models.CharField(max_length=200)
    match     = models.CharField(max_length=200)
    ntfs      = models.CharField(max_length=200)
    ngenes    = models.CharField(max_length=200)
    nsamples  = models.CharField(max_length=200)
    disp      = models.CharField(max_length=200)
    dispname  = models.CharField(max_length=200)

class Tissuelanding(models.Model):
    #SEX_CHOICES = [('M', 'Male'), ('F', 'Female')]
    awsname    = models.CharField(max_length=200)
    tissue    = models.CharField(max_length=200)
    tissueLink= models.URLField(default='#')
    tool      = models.CharField(max_length=200)
    netzoo    = models.CharField(max_length=200)
    netzooLink= models.URLField(max_length=200)
    netzooRel = models.CharField(max_length=200)
    reg       = models.CharField(max_length=200)
    network   = models.URLField()
    ppi       = models.URLField()
    ppiLink   = models.URLField()
    motif     = models.URLField()
    motif2     = models.URLField()
    motifDesc = models.CharField(max_length=200)
    motifDesc2 = models.CharField(max_length=200)
    expression= models.URLField()
    expLink   = models.URLField()
    tfs       = models.IntegerField()
    genes     = models.IntegerField()
    refs      = models.URLField(default='#')
    refs2     = models.URLField(default='#')
    refs3     = models.URLField(default='#')
    samples   = models.IntegerField(default=0)
    script    = models.CharField(max_length=200)
    cardtissue= models.CharField(max_length=200)
    # Where the samples come from. Every tissue network was built from GTEx until the healthy lungs
    # of the Lung Genomics Research Consortium were added.
    dataset   = models.CharField(max_length=200, default='GTEx')
    # Which of the samples of the tissue an entry is about, where it is not all of them: 'male',
    # 'female', or 'by sex' for networks of every sample computed with the model of its sex.
    subset    = models.CharField(max_length=200, default='', blank=True)
    # When the networks were computed, for data that were run twice: 'August 2023'.
    run       = models.CharField(max_length=200, default='', blank=True)
    precision = models.CharField(max_length=1, default='D')     # as in Celllanding
    version   = models.IntegerField(default=1)                  # as in Celllanding
    versionDate = models.DateField(null=True, blank=True)
    versionChange = models.CharField(max_length=200, default='', blank=True)
    history   = models.JSONField(default=list, blank=True)


class TissueTar(models.Model):
    idd          = models.IntegerField(default=0)
    tissue       = models.CharField(max_length=600)
    count        = models.IntegerField()
    intersect    = models.IntegerField()
    pval         = models.FloatField()
    qval         = models.FloatField()
    tissueLink   = models.URLField('#')
    query        = models.IntegerField(default=0)
    nuser        = models.IntegerField(default=0)
    logpval      = models.FloatField()

class Enrichtfs(models.Model):
    cell      = models.CharField(max_length=600)
    term      = models.CharField(max_length=600)
    go        = models.CharField(max_length=600)
    logpval   = models.CharField(max_length=600)

class Enrichgenes(models.Model):
    cell      = models.CharField(max_length=600)
    term      = models.CharField(max_length=600)
    go        = models.CharField(max_length=600)
    logpval   = models.CharField(max_length=600)

class Tissuesamplethy(models.Model):
    sampleid    = models.CharField(max_length=600)
    subjectid   = models.CharField(max_length=600)
    tissueid    = models.CharField(max_length=600)
    gender      = models.CharField(max_length=600)
    age         = models.CharField(max_length=600)
    dthhrdy     = models.CharField(max_length=600)
    smatsscr    = models.CharField(max_length=600)
    smrin       = models.CharField(max_length=600)
    smts        = models.CharField(max_length=600)
    smtsd       = models.CharField(max_length=600)
    smubrid     = models.CharField(max_length=600)
    smtsisch    = models.CharField(max_length=600)
    grdid       = models.CharField(max_length=600)
    size        = models.CharField(max_length=600)
    link        = models.CharField(max_length=600)
    smtstptref  = models.CharField(max_length=600)
    smmncpb     = models.CharField(max_length=600)
    smgnsdtc    = models.CharField(max_length=600)
    cleanname   = models.CharField(max_length=600)
    proxage     = models.CharField(max_length=600)
    decsex      = models.CharField(max_length=600)

class Lungsample(models.Model):
    """A sample of the lung networks built separately for men and for women (Saha et al., Biology of
    Sex Differences 2024 and npj Aging 2025): one row per network. `setname` is the data set and
    the run, as grandapp/lungsets.py and src/builddbDf/convertLungNetworks.py name them. Only what
    the sources publish openly is kept: for GTEx, no smoking status and the age as a bracket."""
    setname     = models.CharField(max_length=40, db_index=True)
    sample      = models.CharField(max_length=200)   # as its file names it
    subject     = models.CharField(max_length=200)   # the donor, or the sample as its source names it
    sex         = models.CharField(max_length=10)    # MALE or FEMALE: the networks of each were built apart
    age         = models.CharField(max_length=40)
    sampletype  = models.CharField(max_length=100)
    smoking     = models.CharField(max_length=100)
    stage       = models.CharField(max_length=100)
    expcol      = models.IntegerField(default=-1)    # its column in the expression table of its set, from 0
    link        = models.CharField(max_length=600)
    size        = models.CharField(max_length=40)
    cleanname   = models.CharField(max_length=300, unique=True)   # its network page: /networks/aggregate/<cleanname>/

class Tissuesample(models.Model):
    sampleid    = models.CharField(max_length=600)
    subjectid   = models.CharField(max_length=600)
    tissueid    = models.CharField(max_length=600)
    gender      = models.CharField(max_length=600)
    age         = models.CharField(max_length=600)
    dthhrdy     = models.CharField(max_length=600)
    smatsscr    = models.CharField(max_length=600)
    smrin       = models.CharField(max_length=600)
    smts        = models.CharField(max_length=600)
    smtsd       = models.CharField(max_length=600)
    smubrid     = models.CharField(max_length=600)
    smtsisch    = models.CharField(max_length=600)
    grdid       = models.CharField(max_length=600)
    size        = models.CharField(max_length=600)
    link        = models.CharField(max_length=600)
    smtstptref  = models.CharField(max_length=600)
    smmncpb     = models.CharField(max_length=600)
    smgnsdtc    = models.CharField(max_length=600)
    cleanname   = models.CharField(max_length=600)

class Tissuesampleegret(models.Model):
    sampleid    = models.CharField(max_length=600)
    subjectid   = models.CharField(max_length=600)
    tissueid    = models.CharField(max_length=600)
    gender      = models.CharField(max_length=600)
    age         = models.CharField(max_length=600)
    dthhrdy     = models.CharField(max_length=600)
    smatsscr    = models.CharField(max_length=600)
    smrin       = models.CharField(max_length=600)
    smts        = models.CharField(max_length=600)
    smtsd       = models.CharField(max_length=600)
    smubrid     = models.CharField(max_length=600)
    smtsisch    = models.CharField(max_length=600)
    smtstptref  = models.CharField(max_length=600)
    smmncpb     = models.CharField(max_length=600)
    smgnsdtc    = models.CharField(max_length=600)
    cleanname   = models.CharField(max_length=600)

class Tcgasample(models.Model):
    #SEX_CHOICES = [('M', 'Male'), ('F', 'Female')]
    sample     = models.CharField(max_length=200)
    platform   = models.CharField(max_length=200)
    gender     = models.CharField(max_length=200)
    race       = models.CharField(max_length=200)
    weight_kg_at_diagnosis  = models.CharField(max_length=200)
    height_cm_at_diagnosis  = models.CharField(max_length=200)
    age_at_initial_pathologic_diagnosis	 = models.CharField(max_length=200)
    anatomic_neoplasm_subdivision	 = models.CharField(max_length=200)
    uicc_stage	 = models.CharField(max_length=200)
    time_to_event= models.CharField(max_length=200)
    vital_status = models.CharField(max_length=200)
    size = models.CharField(max_length=200)
    link = models.CharField(max_length=200)
    size2 = models.CharField(max_length=200)
    link2 = models.CharField(max_length=200)
    ss = models.CharField(max_length=200)
    submitter_id_clean= models.CharField(max_length=200)

class Breastsample(models.Model):
    #SEX_CHOICES = [('M', 'Male'), ('F', 'Female')]
    sample     = models.CharField(max_length=200)
    gender     = models.CharField(max_length=200)
    race       = models.CharField(max_length=200)
    ethnicity  = models.CharField(max_length=200)
    weight_kg_at_diagnosis  = models.CharField(max_length=200)
    height_cm_at_diagnosis  = models.CharField(max_length=200)
    age_at_initial_pathologic_diagnosis  = models.CharField(max_length=200)
    primary_site        = models.CharField(max_length=200)
    primary_diagnosis        = models.CharField(max_length=200)
    uicc_stage   = models.CharField(max_length=200)
    time_to_event= models.CharField(max_length=200)
    vital_status = models.CharField(max_length=200)
    link              = models.CharField(max_length=200)
    size              = models.CharField(max_length=200)
    ss                = models.CharField(max_length=200)
    submitter_id_clean= models.CharField(max_length=200)

class Cervixsample(models.Model):
    #SEX_CHOICES = [('M', 'Male'), ('F', 'Female')]
    sample     = models.CharField(max_length=200)
    gender     = models.CharField(max_length=200)
    race       = models.CharField(max_length=200)
    ethnicity  = models.CharField(max_length=200)
    weight_kg_at_diagnosis  = models.CharField(max_length=200)
    height_cm_at_diagnosis  = models.CharField(max_length=200)
    age_at_initial_pathologic_diagnosis  = models.CharField(max_length=200)
    primary_site        = models.CharField(max_length=200)
    primary_diagnosis        = models.CharField(max_length=200)
    uicc_stage   = models.CharField(max_length=200)
    time_to_event= models.CharField(max_length=200)
    vital_status = models.CharField(max_length=200)

class Liversample(models.Model):
    #SEX_CHOICES = [('M', 'Male'), ('F', 'Female')]
    sample     = models.CharField(max_length=200)
    gender     = models.CharField(max_length=200)
    race       = models.CharField(max_length=200)
    ethnicity  = models.CharField(max_length=200)
    weight_kg_at_diagnosis  = models.CharField(max_length=200)
    height_cm_at_diagnosis  = models.CharField(max_length=200)
    age_at_initial_pathologic_diagnosis  = models.CharField(max_length=200)
    primary_site        = models.CharField(max_length=200)
    primary_diagnosis        = models.CharField(max_length=200)
    uicc_stage   = models.CharField(max_length=200)
    time_to_event= models.CharField(max_length=200)
    vital_status = models.CharField(max_length=200)
    link              = models.CharField(max_length=200)
    size              = models.CharField(max_length=200)
    ss                = models.CharField(max_length=200)
    submitter_id_clean= models.CharField(max_length=200)


class Geosample(models.Model):
    #SEX_CHOICES = [('M', 'Male'), ('F', 'Female')]
    sample     = models.CharField(max_length=200)
    gender     = models.CharField(max_length=200)
    race       = models.CharField(max_length=200)
    geoid      = models.CharField(max_length=200)
    age_at_initial_pathologic_diagnosis  = models.CharField(max_length=200)
    tumor_location = models.CharField(max_length=200)
    uicc_stage   = models.CharField(max_length=200)
    time_to_event= models.CharField(max_length=200)
    vital_status = models.CharField(max_length=200)
    size = models.CharField(max_length=200)
    link = models.CharField(max_length=200)

class Ggnsample(models.Model):
    sample     = models.CharField(max_length=200)
    survival = models.CharField(max_length=200)
    size = models.CharField(max_length=200)
    link = models.CharField(max_length=200)

class Cancerlanding(models.Model):
    cancer    = models.CharField(max_length=200)
    cancerLink= models.URLField(default='#')
    tool      = models.CharField(max_length=200)
    netzoo    = models.CharField(max_length=200)
    netzooLink= models.URLField(max_length=200)
    netzooRel = models.CharField(max_length=200)
    network   = models.URLField()
    ppi       = models.URLField()
    ppiLink   = models.URLField()
    motif     = models.URLField()
    expression= models.URLField()
    expLink   = models.URLField()
    tfs       = models.IntegerField()
    genes     = models.IntegerField()
    refs      = models.URLField()
    refs2     = models.URLField(default='#')
    samples   = models.IntegerField(default=0)
    cardref   = models.CharField(max_length=200)
    script    = models.CharField(max_length=200)
    dataset   = models.CharField(max_length=200)
    tcgacode  = models.CharField(max_length=200)
    regulator = models.CharField(max_length=200)
    # A second regulation prior, for networks built with one prior for the men and one for the
    # women, and what each of the two is, as in Tissuelanding.
    motif2    = models.CharField(max_length=200, default='-')
    motifDesc = models.CharField(max_length=200, default='Motif')
    motifDesc2= models.CharField(max_length=200, default='-')
    # Which of the samples an entry is about, where it is not all of them, and when its networks
    # were computed, for data that were run twice: as in Tissuelanding.
    subset    = models.CharField(max_length=200, default='', blank=True)
    run       = models.CharField(max_length=200, default='', blank=True)
    precision = models.CharField(max_length=1, default='D')     # as in Celllanding
    version   = models.IntegerField(default=1)                  # as in Celllanding
    versionDate = models.DateField(null=True, blank=True)
    versionChange = models.CharField(max_length=200, default='', blank=True)
    history   = models.JSONField(default=list, blank=True)
    # The link of a second publication.
    refs3     = models.CharField(max_length=200, default='#')

class Cancerpheno(models.Model):
    sample               = models.CharField(max_length=200)
    gender               = models.CharField(max_length=200)
    race                 = models.CharField(max_length=200)
    ajcc                 = models.CharField(max_length=200)
    vital_status         = models.CharField(max_length=200)
    age                  = models.CharField(max_length=200)
    days_to_last_followup= models.CharField(max_length=200)
    tumorID              = models.CharField(max_length=200)
    link              = models.CharField(max_length=200)
    size              = models.CharField(max_length=200)
    ss                = models.CharField(max_length=200)
    submitter_id_clean= models.CharField(max_length=200)

class Genelanding(models.Model):
    #SEX_CHOICES = [('M', 'Male'), ('F', 'Female')]
    pr_gene_id    = models.FloatField(default=0)
    pr_gene_symbol= models.CharField(max_length=200)
    pr_gene_title = models.CharField(max_length=200)
    pr_is_lm      = models.CharField(max_length=200)
    pr_is_bing    = models.CharField(max_length=200)

class Drugsample(models.Model):
    sig_id      = models.CharField(max_length=200)
    pert_iname  = models.CharField(max_length=200)
    cell_id     = models.CharField(max_length=200)
    pert_idose  = models.CharField(max_length=200)
    pert_itime  = models.CharField(max_length=200)
    distil_nsample  = models.CharField(max_length=200)
    cell_type       = models.CharField(max_length=200)
    modification    = models.CharField(max_length=200)
    sample_type     = models.CharField(max_length=200)
    primary_site    = models.CharField(max_length=200)
    subtype         = models.CharField(max_length=200)
    original_growth_pattern     = models.CharField(max_length=200)
    donor_age       = models.CharField(max_length=200)
    donor_sex       = models.CharField(max_length=200)
    donor_ethnicity = models.CharField(max_length=200)
    network         = models.CharField(max_length=200)
    size            = models.CharField(max_length=200)
    infl            = models.CharField(max_length=200) 
    links           = models.CharField(max_length=200)
    linksTF         = models.CharField(max_length=200)
    diffexp       = models.CharField(max_length=400)
    diffexpgenes  = models.CharField(max_length=400)
    difftar       = models.CharField(max_length=400)
    difftargenes  = models.CharField(max_length=400)
    cleannames = models.CharField(max_length=400)


class Drugdesc(models.Model):
    expected_mass  = models.CharField(max_length=200)
    smiles         = models.CharField(max_length=200)
    InChIKey       = models.CharField(max_length=200)
    pubchem_cid    = models.CharField(max_length=200)
    pert_iname     = models.CharField(max_length=200)
    clinical_phase = models.CharField(max_length=200)
    moa            = models.CharField(max_length=200)
    target         = models.CharField(max_length=200)
    disease_area   = models.CharField(max_length=200)
    indication     = models.CharField(max_length=200)
    broad_id       = models.CharField(max_length=200)
 
class TissueEx(models.Model):
    idd          = models.IntegerField(default=0)
    tissue       = models.CharField(max_length=600)
    count        = models.IntegerField()
    intersect    = models.IntegerField()
    pval         = models.FloatField()
    qval         = models.FloatField()
    tissueLink   = models.URLField('#')
    query        = models.IntegerField(default=0)
    nuser        = models.IntegerField(default=0)
    logpval      = models.FloatField()

class Ggbmd1sample(models.Model):
    #SEX_CHOICES = [('M', 'Male'), ('F', 'Female')]
    submitter_id        = models.CharField(max_length=200)
    yearstobirth        = models.CharField(max_length=200)
    vitalstatus         = models.CharField(max_length=200)
    daystodeath         = models.CharField(max_length=200)
    daystolastfollowup  = models.CharField(max_length=200)
    gender              = models.CharField(max_length=200)
    dateofinitialpathologicdiagnosis  = models.CharField(max_length=200)
    radiationtherapy    = models.CharField(max_length=200)
    karnofskyperformancescore        = models.CharField(max_length=200)
    histologicaltype    = models.CharField(max_length=200)
    radiationsradiationregimenindication= models.CharField(max_length=200)
    race                = models.CharField(max_length=200)
    ethnicity           = models.CharField(max_length=200)
    neoadjuvanttherapy  = models.CharField(max_length=200)
    size                = models.CharField(max_length=200)
    link                = models.CharField(max_length=200)
    platform            = models.CharField(max_length=200)

class Ggbmd2sample(models.Model):
    #SEX_CHOICES = [('M', 'Male'), ('F', 'Female')]
    submitter_id        = models.CharField(max_length=200)
    yearstobirth        = models.CharField(max_length=200)
    vitalstatus         = models.CharField(max_length=200)
    daystodeath         = models.CharField(max_length=200)
    daystolastfollowup  = models.CharField(max_length=200)
    gender              = models.CharField(max_length=200)
    dateofinitialpathologicdiagnosis  = models.CharField(max_length=200)
    radiationtherapy    = models.CharField(max_length=200)
    karnofskyperformancescore        = models.CharField(max_length=200)
    histologicaltype    = models.CharField(max_length=200)
    radiationsradiationregimenindication= models.CharField(max_length=200)
    race                = models.CharField(max_length=200)
    ethnicity           = models.CharField(max_length=200)
    neoadjuvanttherapy  = models.CharField(max_length=200)
    size                = models.CharField(max_length=200)
    link                = models.CharField(max_length=200)
    platform            = models.CharField(max_length=200)

class Pancreassample(models.Model):
    sample     = models.CharField(max_length=200)
    race       = models.CharField(max_length=200)
    gender     = models.CharField(max_length=200)
    primary_site       = models.CharField(max_length=200)
    ethnicity          = models.CharField(max_length=200)
    primary_diagnosis  = models.CharField(max_length=200)
    age_at_initial_pathologic_diagnosis	         = models.CharField(max_length=200)
    uicc_stage	 = models.CharField(max_length=200)
    time_to_event= models.CharField(max_length=200)
    vital_status = models.CharField(max_length=200)
    size         = models.CharField(max_length=200)
    link         = models.CharField(max_length=200)
    subtype      = models.CharField(max_length=200)
    size2        = models.CharField(max_length=200)
    link2        = models.CharField(max_length=200)
    ss           = models.CharField(max_length=200)
    submitter_id_clean = models.CharField(max_length=200)

class Otterac(models.Model):
    aurocbr      = models.FloatField()
    auroccer     = models.FloatField()
    aurocliv     = models.FloatField()
    auprbr       = models.FloatField()
    auprcer      = models.FloatField()
    auprliv      = models.FloatField()
    method       = models.CharField(max_length=200)

class Pandaac(models.Model):
    ko     = models.FloatField()
    cc     = models.FloatField()
    sr     = models.FloatField()
    method       = models.CharField(max_length=200)

class Dragonac(models.Model):
    ko     = models.FloatField()
    cc     = models.FloatField()
    method       = models.CharField(max_length=200)

class Tissueac(models.Model):
    ko     = models.FloatField()
    cc     = models.FloatField()
    method       = models.CharField(max_length=200)

class Gobp(models.Model):
    term      = models.CharField(max_length=400)
    goid      = models.CharField(max_length=400)
    genelist  = models.CharField(max_length=3000)
    idd       = models.IntegerField()

class Gwascata(models.Model):
    term      = models.CharField(max_length=400)
    genelist  = models.CharField(max_length=3000)
    idd       = models.IntegerField()

class Gobpbygene(models.Model):
    gene      = models.CharField(max_length=400)
    termlist  = models.CharField(max_length=3000)

class Gwascatabygene(models.Model):
    gene      = models.CharField(max_length=400)
    termlist  = models.CharField(max_length=3000)

class Lala(models.Model):
    CHOICES   = [('Largest','Largest'),('Smallest','Smallest')]
    CHOICES2  = [('Histone','Histone'),('CNV','CNV'),('Methylation','Methylation'),('miRNA','miRNA'),('mRNA','mRNA'),
    ('Protein','Protein'),('Metabolism','Metabolism'),('Drugs','Drugs'),('Dependency','Dependency')]
    topbottom = models.CharField(choices=CHOICES, max_length=200)
    connex    = models.CharField(choices=CHOICES2, max_length=200)
    methyl    = models.BooleanField()
    mir       = models.BooleanField()
    hm        = models.BooleanField()
    dep       = models.BooleanField()
    exp       = models.BooleanField()
    prot      = models.BooleanField()
    met       = models.BooleanField()
    cnv       = models.BooleanField()
    agg       = models.BooleanField()
    absval    = models.BooleanField()
    nedges    = models.IntegerField()
    gp        = models.BooleanField()
    allay     = models.BooleanField()
    genes     = models.CharField(max_length=1000, blank=True, default='')

    def __str__(self):
       return self.name

    def natural_key(self):
       return self.my_natural_key


# The longest list of genes or of regulators the forms of the network pages take, in characters:
# room for 10,000 names.  It was 200 for most of these fields, which is 25 gene symbols or 11
# Ensembl IDs; a longer list made the form invalid.
LONGEST_LIST = 200000

class netmod(models.Model):
    CHOICES   = [('Largest','Largest'),('Smallest','Smallest')]
    CHOICES2  = [('no',''),('dtt',''),('dee',''),('bc','')]
    CHOICES3  = [('nosel','nosel'),('by gene','by gene'),('by tf','by tf'),('by GO','by GO'),('by GWAS','by GWAS')]
    dt        = models.CharField(choices=CHOICES2, max_length=200)
    topbottom = models.CharField(choices=CHOICES, max_length=200)
    brd       = models.BooleanField()
    nedges    = models.IntegerField()
    absval    = models.BooleanField()
    edgetargeting= models.BooleanField()
    tfgenesel = models.CharField(choices=CHOICES3, max_length=200)
    geneform  = models.CharField(max_length=LONGEST_LIST)
    tfform    = models.CharField(max_length=LONGEST_LIST)
    goform    = models.CharField(max_length=200)
    gwasform    = models.CharField(max_length=200)

    def __str__(self):
       return self.name

    def natural_key(self):
       return self.my_natural_key

class tarmod(models.Model):
    CHOICES   = [('Largest','Largest'),('Smallest','Smallest')]
    CHOICES3  = [('nosel','nosel'),('by gene','by gene'),('by GO','by GO'),('by GWAS','by GWAS')]
    tfgeneseltar = models.CharField(choices=CHOICES3, max_length=200)
    topbottomtar = models.CharField(choices=CHOICES, max_length=200)
    nedgestar    = models.IntegerField()
    absvaltar    = models.BooleanField()
    topbottomtartf= models.CharField(choices=CHOICES, max_length=200)
    nedgestartf   = models.IntegerField()
    absvaltartf   = models.BooleanField()
    geneformtar   = models.CharField(max_length=LONGEST_LIST)
    goformtar     = models.CharField(max_length=200)
    gwasformtar   = models.CharField(max_length=200)

    def __str__(self):
       return self.name

    def natural_key(self):
       return self.my_natural_key

class difftarmod(models.Model):
    CHOICES   = [('Largest','Largest'),('Smallest','Smallest')]
    CHOICES3  = [('nosel','nosel'),('by gene','by gene'),('by GO','by GO'),('by GWAS','by GWAS')]
    CHOICES4  = [('Adipose_Subcutaneous','Adipose Subcutaneous'),('Adipose_Visceral','Adipose Visceral'),('Adrenal_Gland','Adrenal Gland'),('Artery_Aorta','Artery Aorta'),('Artery_Coronary','Artery Coronary'),('Artery_Tibial','Artery Tibial'),('Brain_Basal_Ganglia','Brain Basal Ganglia'),('Brain_Cerebellum','Brain Cerebellum'),('Brain_Other','Brain Other'),('Breast','Breast'),('Colon_Sigmoid','Colon Sigmoid'),('Colon_Transverse','Colon Transverse'),('Esophagus_Mucosa','Esophagus Mucosa'),('Esophagus_Muscularis','Esophagus Muscularis'),('Fibroblast_Cell_Line','Fibroblast Cell Line'),('Gastroesophageal_Junction','Gastroesophageal Junction'),('Heart_Atrial_Appendage','Heart Atrial Appendage'),('Heart_Left_Ventricle','Heart Left Ventricle'),('Intestine_Terminal_Ileum','Intestine Terminal Ileum'),('Kidney_Cortex','Kidney Cortex'),('Lymphoblastoid_Cell_Line','Lymphoblastoid Cell Line'),('Minor_Salivary_Gland','Minor Salivary Gland'),('Liver','Liver'),('Lung','Lung'),('Ovary','Ovary'),('Pancreas','Pancreas'),('Pituitary','Pituitary'),('Prostate','Prostate'),('Skeletal_Muscle','Skeletal Muscle'),('Skin','Skin'),('Spleen','Spleen'),('Stomach','Stomach'),('Testis','Testis'),('Thyroid','Thyroid'),('Tibial_Nerve','Tibial Nerve'),('Uterus','Uterus'),('Vagina','Vagina'),('Whole_Blood','Whole Blood'),('ACC','Adrenocortical carcinoma - ACC'),('BLCA','Bladder Urothelial Carcinoma - BLCA'),('CHOL','Cholangiocarcinoma - CHOL'),('COAD','Colon adenocarcinoma - COAD'),('DLBC','Lymphoid Neoplasm Diffuse Large B-cell Lymphoma - DLBC'),('ESCA','Esophageal carcinoma - ESCA'),('GBM','	Glioblastoma multiforme - GBM'),('HNSC','Head and Neck squamous cell carcinoma - HNSC'),('KICH','Kidney Chromophobe - KICH'),('KIRC','Kidney renal clear cell carcinoma - KIRC'),('KIRP','Kidney renal papillary cell carcinoma - KIRP'),('LAML','Acute Myeloid Leukemia - LAML'),('LGG','Brain Lower Grade Glioma - LGG'),('LIHC','Liver hepatocellular carcinoma - LIHC'),('LUAD','Lung adenocarcinoma - LUAD'),('LUSC','	Lung squamous cell carcinoma - LUSC'),('MESO','Mesothelioma - MESO'),('PAAD','Pancreatic adenocarcinoma - PAAD'),('PCPG','Pheochromocytoma and Paraganglioma - PCPG'),('READ','Rectum adenocarcinoma - READ'),('SARC','Sarcoma - SARC'),('SKCM','Skin Cutaneous Melanoma - SKCM'),('STAD','Stomach adenocarcinoma - STAD'),('THCA','Thyroid carcinoma - THCA'),('THYM','Thymoma - THYM'),('UVM','Uveal Melanoma - UVM')]
    CHOICES5  = [('ACC','Adrenocortical carcinoma - ACC'),('BLCA','Bladder Urothelial Carcinoma - BLCA'),('CHOL','Cholangiocarcinoma - CHOL'),('COAD','Colon adenocarcinoma - COAD'),('DLBC','Lymphoid Neoplasm Diffuse Large B-cell Lymphoma - DLBC'),('ESCA','Esophageal carcinoma - ESCA'),('GBM','	Glioblastoma multiforme - GBM'),('HNSC','Head and Neck squamous cell carcinoma - HNSC'),('KICH','Kidney Chromophobe - KICH'),('KIRC','Kidney renal clear cell carcinoma - KIRC'),('KIRP','Kidney renal papillary cell carcinoma - KIRP'),('LAML','Acute Myeloid Leukemia - LAML'),('LGG','Brain Lower Grade Glioma - LGG'),('LIHC','Liver hepatocellular carcinoma - LIHC'),('LUAD','Lung adenocarcinoma - LUAD'),('LUSC','	Lung squamous cell carcinoma - LUSC'),('MESO','Mesothelioma - MESO'),('PAAD','Pancreatic adenocarcinoma - PAAD'),('PCPG','Pheochromocytoma and Paraganglioma - PCPG'),('READ','Rectum adenocarcinoma - READ'),('SARC','Sarcoma - SARC'),('SKCM','Skin Cutaneous Melanoma - SKCM'),('STAD','Stomach adenocarcinoma - STAD'),('THCA','Thyroid carcinoma - THCA'),('THYM','Thymoma - THYM'),('UVM','Uveal Melanoma - UVM'),('Adipose_Subcutaneous','Adipose Subcutaneous'),('Adipose_Visceral','Adipose Visceral'),('Adrenal_Gland','Adrenal Gland'),('Artery_Aorta','Artery Aorta'),('Artery_Coronary','Artery Coronary'),('Artery_Tibial','Artery Tibial'),('Brain_Basal_Ganglia','Brain Basal Ganglia'),('Brain_Cerebellum','Brain Cerebellum'),('Brain_Other','Brain Other'),('Breast','Breast'),('Colon_Sigmoid','Colon Sigmoid'),('Colon_Transverse','Colon Transverse'),('Esophagus_Mucosa','Esophagus Mucosa'),('Esophagus_Muscularis','Esophagus Muscularis'),('Fibroblast_Cell_Line','Fibroblast Cell Line'),('Gastroesophageal_Junction','Gastroesophageal Junction'),('Heart_Atrial_Appendage','Heart Atrial Appendage'),('Heart_Left_Ventricle','Heart Left Ventricle'),('Intestine_Terminal_Ileum','Intestine Terminal Ileum'),('Kidney_Cortex','Kidney Cortex'),('Lymphoblastoid_Cell_Line','Lymphoblastoid Cell Line'),('Minor_Salivary_Gland','Minor Salivary Gland'),('Liver','Liver'),('Lung','Lung'),('Ovary','Ovary'),('Pancreas','Pancreas'),('Pituitary','Pituitary'),('Prostate','Prostate'),('Skeletal_Muscle','Skeletal Muscle'),('Skin','Skin'),('Spleen','Spleen'),('Stomach','Stomach'),('Testis','Testis'),('Thyroid','Thyroid'),('Tibial_Nerve','Tibial Nerve'),('Uterus','Uterus'),('Vagina','Vagina'),('Whole_Blood','Whole Blood')]
    comp11      = models.CharField(choices=CHOICES4, max_length=200)
    comp22      = models.CharField(choices=CHOICES5, max_length=200)
    tfgeneseltar = models.CharField(choices=CHOICES3, max_length=200)
    topbottomtar = models.CharField(choices=CHOICES, max_length=200)
    nedgestar    = models.IntegerField()
    absvaltar    = models.BooleanField()
    topbottomtartf= models.CharField(choices=CHOICES, max_length=200)
    nedgestartf   = models.IntegerField()
    absvaltartf   = models.BooleanField()
    geneformtar   = models.CharField(max_length=LONGEST_LIST)
    goformtar     = models.CharField(max_length=200)
    gwasformtar   = models.CharField(max_length=200)

    def __str__(self):
       return self.name

    def natural_key(self):
       return self.my_natural_key


class cluemod(models.Model):
    CHOICES3  = [('by gene','by gene'),('by tf','by tf')]
    tfgeneselclue = models.CharField(choices=CHOICES3, max_length=200)

    def __str__(self):
       return self.name

    def natural_key(self):
       return self.my_natural_key

class Document(models.Model):
    """A network a visitor uploaded (see uploads.py)."""
    docfile  = models.FileField()                        # where the network is, inside MEDIA_ROOT
    idd      = models.BigIntegerField(db_index=True)     # the number in the upload's address
    name     = models.CharField(max_length=255, default='')    # the visitor's name for the file
    uploaded = models.DateTimeField(default=timezone.now)
    rows     = models.IntegerField(default=0)            # regulators
    cols     = models.IntegerField(default=0)            # genes


class compmod(models.Model):
    CHOICES   = [('Largest','Largest'),('Smallest','Smallest')]
    CHOICES2  = [('no',''),('dtt',''),('bc','')]
    CHOICES3  = [('nosel','nosel'),('by gene','by gene'),('by tf','by tf'),('by GO','by GO'),('by GWAS','by GWAS')]
    CHOICES4  = [('Adipose_Subcutaneous','Adipose Subcutaneous'),('Adipose_Visceral','Adipose Visceral'),('Adrenal_Gland','Adrenal Gland'),('Artery_Aorta','Artery Aorta'),('Artery_Coronary','Artery Coronary'),('Artery_Tibial','Artery Tibial'),('Brain_Basal_Ganglia','Brain Basal Ganglia'),('Brain_Cerebellum','Brain Cerebellum'),('Brain_Other','Brain Other'),('Breast','Breast'),('Colon_Sigmoid','Colon Sigmoid'),('Colon_Transverse','Colon Transverse'),('Esophagus_Mucosa','Esophagus Mucosa'),('Esophagus_Muscularis','Esophagus Muscularis'),('Fibroblast_Cell_Line','Fibroblast Cell Line'),('Gastroesophageal_Junction','Gastroesophageal Junction'),('Heart_Atrial_Appendage','Heart Atrial Appendage'),('Heart_Left_Ventricle','Heart Left Ventricle'),('Intestine_Terminal_Ileum','Intestine Terminal Ileum'),('Kidney_Cortex','Kidney Cortex'),('Lymphoblastoid_Cell_Line','Lymphoblastoid Cell Line'),('Minor_Salivary_Gland','Minor Salivary Gland'),('Liver','Liver'),('Lung','Lung'),('Ovary','Ovary'),('Pancreas','Pancreas'),('Pituitary','Pituitary'),('Prostate','Prostate'),('Skeletal_Muscle','Skeletal Muscle'),('Skin','Skin'),('Spleen','Spleen'),('Stomach','Stomach'),('Testis','Testis'),('Thyroid','Thyroid'),('Tibial_Nerve','Tibial Nerve'),('Uterus','Uterus'),('Vagina','Vagina'),('Whole_Blood','Whole Blood'),('ACC','Adrenocortical carcinoma - ACC'),('BLCA','Bladder Urothelial Carcinoma - BLCA'),('CHOL','Cholangiocarcinoma - CHOL'),('COAD','Colon adenocarcinoma - COAD'),('DLBC','Lymphoid Neoplasm Diffuse Large B-cell Lymphoma - DLBC'),('ESCA','Esophageal carcinoma - ESCA'),('GBM','	Glioblastoma multiforme - GBM'),('HNSC','Head and Neck squamous cell carcinoma - HNSC'),('KICH','Kidney Chromophobe - KICH'),('KIRC','Kidney renal clear cell carcinoma - KIRC'),('KIRP','Kidney renal papillary cell carcinoma - KIRP'),('LAML','Acute Myeloid Leukemia - LAML'),('LGG','Brain Lower Grade Glioma - LGG'),('LIHC','Liver hepatocellular carcinoma - LIHC'),('LUAD','Lung adenocarcinoma - LUAD'),('LUSC','	Lung squamous cell carcinoma - LUSC'),('MESO','Mesothelioma - MESO'),('PAAD','Pancreatic adenocarcinoma - PAAD'),('PCPG','Pheochromocytoma and Paraganglioma - PCPG'),('READ','Rectum adenocarcinoma - READ'),('SARC','Sarcoma - SARC'),('SKCM','Skin Cutaneous Melanoma - SKCM'),('STAD','Stomach adenocarcinoma - STAD'),('THCA','Thyroid carcinoma - THCA'),('THYM','Thymoma - THYM'),('UVM','Uveal Melanoma - UVM')]
    CHOICES5  = [('ACC','Adrenocortical carcinoma - ACC'),('BLCA','Bladder Urothelial Carcinoma - BLCA'),('CHOL','Cholangiocarcinoma - CHOL'),('COAD','Colon adenocarcinoma - COAD'),('DLBC','Lymphoid Neoplasm Diffuse Large B-cell Lymphoma - DLBC'),('ESCA','Esophageal carcinoma - ESCA'),('GBM','	Glioblastoma multiforme - GBM'),('HNSC','Head and Neck squamous cell carcinoma - HNSC'),('KICH','Kidney Chromophobe - KICH'),('KIRC','Kidney renal clear cell carcinoma - KIRC'),('KIRP','Kidney renal papillary cell carcinoma - KIRP'),('LAML','Acute Myeloid Leukemia - LAML'),('LGG','Brain Lower Grade Glioma - LGG'),('LIHC','Liver hepatocellular carcinoma - LIHC'),('LUAD','Lung adenocarcinoma - LUAD'),('LUSC','	Lung squamous cell carcinoma - LUSC'),('MESO','Mesothelioma - MESO'),('PAAD','Pancreatic adenocarcinoma - PAAD'),('PCPG','Pheochromocytoma and Paraganglioma - PCPG'),('READ','Rectum adenocarcinoma - READ'),('SARC','Sarcoma - SARC'),('SKCM','Skin Cutaneous Melanoma - SKCM'),('STAD','Stomach adenocarcinoma - STAD'),('THCA','Thyroid carcinoma - THCA'),('THYM','Thymoma - THYM'),('UVM','Uveal Melanoma - UVM'),('Adipose_Subcutaneous','Adipose Subcutaneous'),('Adipose_Visceral','Adipose Visceral'),('Adrenal_Gland','Adrenal Gland'),('Artery_Aorta','Artery Aorta'),('Artery_Coronary','Artery Coronary'),('Artery_Tibial','Artery Tibial'),('Brain_Basal_Ganglia','Brain Basal Ganglia'),('Brain_Cerebellum','Brain Cerebellum'),('Brain_Other','Brain Other'),('Breast','Breast'),('Colon_Sigmoid','Colon Sigmoid'),('Colon_Transverse','Colon Transverse'),('Esophagus_Mucosa','Esophagus Mucosa'),('Esophagus_Muscularis','Esophagus Muscularis'),('Fibroblast_Cell_Line','Fibroblast Cell Line'),('Gastroesophageal_Junction','Gastroesophageal Junction'),('Heart_Atrial_Appendage','Heart Atrial Appendage'),('Heart_Left_Ventricle','Heart Left Ventricle'),('Intestine_Terminal_Ileum','Intestine Terminal Ileum'),('Kidney_Cortex','Kidney Cortex'),('Lymphoblastoid_Cell_Line','Lymphoblastoid Cell Line'),('Minor_Salivary_Gland','Minor Salivary Gland'),('Liver','Liver'),('Lung','Lung'),('Ovary','Ovary'),('Pancreas','Pancreas'),('Pituitary','Pituitary'),('Prostate','Prostate'),('Skeletal_Muscle','Skeletal Muscle'),('Skin','Skin'),('Spleen','Spleen'),('Stomach','Stomach'),('Testis','Testis'),('Thyroid','Thyroid'),('Tibial_Nerve','Tibial Nerve'),('Uterus','Uterus'),('Vagina','Vagina'),('Whole_Blood','Whole Blood')]
    comp1      = models.CharField(choices=CHOICES4, max_length=200)
    comp2      = models.CharField(choices=CHOICES5, max_length=200)
    dt        = models.CharField(choices=CHOICES2, max_length=200)
    topbottom = models.CharField(choices=CHOICES, max_length=200)
    brd       = models.BooleanField()
    nedges    = models.IntegerField()
    absval    = models.BooleanField()
    edgetargeting= models.BooleanField()
    tfgenesel = models.CharField(choices=CHOICES3, max_length=200)
    geneform  = models.CharField(max_length=LONGEST_LIST)
    tfform    = models.CharField(max_length=LONGEST_LIST)
    goform    = models.CharField(max_length=200)
    gwasform    = models.CharField(max_length=200)

    def __str__(self):
       return self.name

    def natural_key(self):
       return self.my_natural_key

class UsageCounter(models.Model):
    """Site usage statistics, e.g. the number of gene sets analyzed with CLUEreg.

    Stored in the separate 'stats' database (see grandapp/routers.py) so that
    replacing db.sqlite3 during a data update never resets the counts.
    Use grandapp.usage to read and update them.
    """
    name       = models.CharField(max_length=100, unique=True)
    count      = models.BigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return '{}: {}'.format(self.name, self.count)
