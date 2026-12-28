from django.shortcuts import render, redirect, get_object_or_404
from django.core.exceptions import ObjectDoesNotExist
from django.http import HttpResponse, HttpResponseRedirect
from django.http import Http404
from django.core import serializers
from .models import Cell, Disease, Cancer
from .models import Druglanding, DrugResultUp, DrugResultDown, Params, Tcgasample, Geosample, Genelanding
from .models import Tissue, Gwas, TissueEx, TissueTar, Tissuelanding, Tissuesample, Cancerlanding, Drugsample
from .models import Drugdesc, Breastsample, Cervixsample, Liversample, Ggbmd1sample, Ggbmd2sample, Ggnsample
from .models import Pancreassample, Drugcombsup, Drugcombsdown, Gobp, Cellpage, Celllanding, Cellsample, Gse197sample
from .models import Gobpbygene, Gwascata, Gwascatabygene, Pandaac, Dragonac, Sendto, Document, Tissueac, Cancerpheno
from .models import Enrichtfs, Enrichgenes, Otterac, Egret, Tissuesampleegret, Tissuesamplethy
from django.core.mail import BadHeaderError, EmailMessage, send_mail
from .forms import ContactForm, GeneForm, DiseaseForm, NetForm, BabelForm, TarForm, ClueForm, DocumentForm, CompForm, DiffTarForm
from . import usage
from django.conf import settings
from django.db import transaction
import csv
import json
import os
import random
import time
from django.core import serializers

# To expand queryset
from itertools import chain

# file upload
from django.urls import reverse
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

def _set_first_column_name(df, name):
    """Rename the first column of df, whatever its current name."""
    df.columns = [name] + list(df.columns[1:])

def _add_edge_labels(nodes, edges):
    """Add the labels of each edge's source and target nodes (one-element lists, shown on hover)."""
    labels = dict(zip(nodes['id'], nodes['label']))
    edges['sourcelabel'] = pd.Series([[labels[i]] for i in edges['from']], index=edges.index, dtype=object)
    edges['targetlabel'] = pd.Series([[labels[i]] for i in edges['to']], index=edges.index, dtype=object)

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

def convertGenelist(geneform,how='sym',mod='notfound',known=None,aliases=None):
    """The submitted names as the databases spell them, through mygene.info.

    known: the names a database uses.  A name already among them is kept as it is typed, so a
    database that still has a symbol mygene.info has since renamed (PRKRIR, now THAP12) keeps
    matching, and a gene mygene.info gives several Ensembl IDs for is given the one that
    database holds instead of being dropped.
    aliases: from databaseAliases, other names for those names, so that the query may also give
    the current symbol of a gene the database lists under an older one."""
    #geneform=str.split(geneform,'\r\n')
    # convert to gene symbols
    if len(geneform) == 0:
        return geneform
    known   = set() if known is None else set(known)
    aliases = {} if aliases is None else aliases
    geneform     = [g if g in known else aliases.get(g, g) for g in geneform]
    alreadyNamed = [g for g in geneform if g in known]
    toConvert    = [g for g in geneform if g not in known]
    if not toConvert:
        return np.array(alreadyNamed)
    if how=='ens':
        geneSyms = mg.querymany(toConvert , scopes=["ensemblgene", "symbol"], fields='ensembl.gene', species='human',as_dataframe=True, returnall=True)
    else:
        geneSyms = mg.querymany(toConvert , scopes=["ensemblgene", "symbol"], fields='symbol', species='human',as_dataframe=True, returnall=True)
    #remove nonconverted genes
    geneSyms = geneSyms['out']
    geneSyms = geneSyms[~geneSyms.index.duplicated(keep='first')]
    if mod=='notfound':
        if 'notfound' in geneSyms.columns:
            geneSyms=geneSyms[geneSyms.notfound != True]
    if geneSyms.empty:
        converted = []
    else:
        if how=='ens':
            converted = geneSyms['ensembl.gene'].dropna().values if 'ensembl.gene' in geneSyms.columns else np.array([])
            if 'ensembl' in geneSyms.columns:
                # A gene with several Ensembl IDs has them listed under 'ensembl' and nothing
                # under 'ensembl.gene', and was dropped by dropna() above: 857 of CLUEreg's
                # 12282 genes.  Take the ID the database holds, or the first one.
                several = geneSyms['ensembl'][geneSyms['ensembl'].map(lambda e: isinstance(e, list))]
                extra   = [next((d['gene'] for d in e if d.get('gene') in known), e[0].get('gene'))
                           for e in several if e and isinstance(e[0], dict)]
                converted = np.append(converted, [g for g in extra if g is not None])
        else:
            converted = geneSyms.symbol.values
    return np.append(np.array(alreadyNamed), converted)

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

def cell(request):
    cells = Cell.objects.all()
    cellspage = Cellpage.objects.all()
    data = serializers.serialize("json", cells)
    return render(request, 'cell.html', {'cells': cells,'data':data,'cellspage':cellspage})

def genes(request):
    geneslanding = Genelanding.objects.all()
    return render(request, 'genes.html',{'geneslanding':geneslanding})

def pathways(request):
    gobp = Gobp.objects.all()
    return render(request, 'pathways.html',{'gobp':gobp})

def gwascatalog(request):
    return render(request, 'gwas.html')

def networksagg(request,slug):
    d = {'TF': ['TF'], 'tar': [1]}
    tftarscore = pd.DataFrame(data=d)
    d = {'index': ['Gene'], 'tar': [1]}
    genetarscore = pd.DataFrame(data=d)
    genetarscore = genetarscore.to_json(orient='records')
    tftarscore   = tftarscore.to_json(orient='records')
    if len(slug.split('_')) > 2:
        slugsplit = slug.split('_')[2] 
    else:
        slugsplit = ''
    if request.method == 'GET':
        # network form
        form = NetForm({'dt':'no','topbottom':'Largest','nedges':100,'tfgenesel':'nosel'})
        if (slug.split('_')[-1] == 'PUMA') | (slug == 'mirnadragon') | (slugsplit == 'bonobo') :
            nodes = pd.DataFrame(data=['miRNA','Gene'])
        else:
            nodes = pd.DataFrame(data=['TF','Gene'])
        nodes['id']   = [0,1]
        nodes.columns = ['label','id']
        edges= pd.DataFrame(data=[0.5])
        edges.columns= ['value']
        if (slug.split('_')[-1] == 'PUMA') | (slug == 'mirnadragon') | (slugsplit == 'bonobo'):
            nodes['group']= ['mir','exp'] 
            edges['sourcelabel']='miRNA'
            edges['targetlabel']='gene'
        else:
            nodes['group']= ['tf','exp'] 
            edges['sourcelabel']='TF'
            edges['targetlabel']='gene'
        edges['from']= 0
        edges['to']  = 1
        edges['arrows']='to'
        edges['dispval'] =1
        nodes=nodes.to_json(orient='records')
        edges=edges.to_json(orient='records')
        object_key,ssagg,categorynet,regnetdisp,backpage,attr1,attr2,attr3,attr4,attr11,attr12,attr13,attr14,mid,fid=mapObjectkey(slug)
        # Targeting form 
        formtar  = TarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100,'tfgeneseltar':'nosel'})
        clueform = ClueForm({'tfgeneselclue':'by gene'})
        dataset,tfgenesel,found, ngwas, ngenesfound='','nosel','',0,0
    else:
        form = NetForm(request.POST, auto_id=True)
        # define form tar
        formtar  = TarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100,'tfgeneseltar':'nosel'})
        clueform = ClueForm({'tfgeneselclue':'by gene'})
        if form.is_valid():
            nedges     = int(request.POST['nedges'])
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
            if (slug[0:3]=='ACH') | (slug=='mirnadragon') | (slugsplit=='bonobo'):
                form.fields['edgetargeting'].widget.attrs['disabled']    = 'disabled'
            print('The number of edges is',nedges)
            object_key,ssagg,categorynet,regnetdisp,backpage,attr1,attr2,attr3,attr4,attr11,attr12,attr13,attr14,mid,fid=mapObjectkey(slug)
            print(object_key)
            print(dt)
            df=fetchNetwork(object_key)
            if dt=='dtt':
                tftar  = df.sum(axis=1) 
                genetar= df.sum(axis=0)
            if dt=='dee':
                object_key,ew1,ew2,ew3,ew4,attr1,attr2,attr3,attr4,attr11,attr12,attr13,attr14,mid,fid=mapObjectkey(slug,modality='expression')
                print(attr2)
                print(object_key)
                if attr2=='MALE':
                    deDf=fetchNetwork(object_key,sexind=mid)
                elif attr2=='FEMALE':
                    deDf=fetchNetwork(object_key,sexind=fid)
                else:
                    deDf=fetchNetwork(object_key)
                deDfmean = deDf.values.mean()
                deDf = deDf.mean(axis=1)
            df.index.name='TF'
            df,found,ngwas,ngenesfound=selectgenes(df,tfgenesel,geneform,tfform,goform,gwasform)
            df=df.stack().dropna().reset_index().rename(columns={'TF':'source','level_1':'target', 0:'value'})
            if edgetargeting == 'on':
                object_key,ew1,ew2,ew3,ew4,attr1,attr2,attr3,attr4,attr11,attr12,attr13,attr14,mid,fid=mapObjectkey(slug,modality='motif',sex=attr2)
                motif=fetchNetwork(object_key,how='motif')
                motif=motif[motif['value'] >0]
                df = pd.merge(df, motif, how ='left', on =['source', 'target'])
                df.columns=['source','target','value','dashes']
                df['dashes'] = df['dashes'].astype(object).fillna(False)
            if absval == 'on':
                df['sigval']=df['value']
                df['value'] =np.abs(df['value'])
            df=df.sort_values(by=['value'])
            if topbottom=='Smallest':
                df=df.iloc[0:nedges,]
            elif topbottom=='Largest':
                df=df.iloc[(len(df)-nedges):len(df),]
            b1, c1 = np.unique(df.source, return_inverse=True)    
            b2, c2 = np.unique(df.target, return_inverse=True)  
            nodes = pd.DataFrame(data=np.concatenate((b1,b2)))
            nodes['id']=list(range(0,len(b1)+len(b2)))
            nodes.columns  = ['label','id']
            # miRNA networks
            if (slug.split('_')[-1] == 'PUMA') | (slug == 'mirnadragon') | (slugsplit == 'bonobo'):
                nodes['group'] = ['mir']*len(b1) + ['exp']*len(b2)
            else:
                nodes['group'] = ['tf']*len(b1) + ['exp']*len(b2)
            if dt=='dee':
                nodes['value'] = deDfmean
                bb1  = np.intersect1d(b1,deDf.index)
                bb2  = np.intersect1d(b2,deDf.index)
                indInter = np.isin(nodes['label'], np.concatenate((bb1,bb2)))
                nodes.loc[indInter, 'value'] = np.concatenate((deDf[bb1],deDf[bb2]))
                bb1,bb2,deDf=[],[],[]
            if dt=='dtt':
                tff=(tftar[b1] - np.min(tftar[b1]))/(np.max(tftar[b1]) - np.min(tftar[b1]))
                gff=(genetar[b2] - np.min(genetar[b2]))/(np.max(genetar[b2]) - np.min(genetar[b2]))
                nodes['value'] = np.concatenate(( tff*100 ,gff*100 ))
            edges          = df
            edges['from']  = c1
            edges['to']    = np.max(c1)+1+c2
            edges['color'] = 'green'
            if absval == 'on':
                edges.loc[(df.sigval < 0).to_numpy(), 'color'] = 'red'
                edges['dispval'] = edges['sigval']
            elif absval == False:
                edges.loc[(df.value < 0).to_numpy(), 'color'] = 'red'
                edges['dispval'] = edges['value']
            if brd==False:
                edges['dispval'] = 1
                edges['title']=1
                del edges['value']
            elif brd=='on': # brd is weighted edges
                edges.value   = np.abs(edges.value)
                edges['title']=edges['dispval']
            if dt=='bc':
                # scale nodes by centrality
                nodes = buildNxGraph(nodes,edges,brd)
            # continue upping the df
            edges['arrows']= 'to'
            del edges['source'] 
            del edges['target']
            df=''
            # convert genes
            if nodes['label'].iloc[-1][0:4] == 'ENSG':    
                convertedgenes=convertGenelist(nodes['label'],how='sym',mod='found')
                indnan=np.argwhere(pd.isnull(convertedgenes)).ravel()
                convertedgenes[indnan] = nodes['label'].iloc[indnan]
                nodes['label'] = convertedgenes
            # build hover content
            titlearray = nodes['label'].values.copy() 
            for i in range(len(titlearray)):
                origtitle=titlearray[i]
                if i < len(b1):
                    titlearray[i] = 'Regulator name: ' + titlearray[i] 
                else:
                    titlearray[i] = 'Gene name: ' + titlearray[i]
                try:
                    gobpbygene     = Gobpbygene.objects.get(gene=origtitle)
                    if i < len(b1):
                        titlearray[i] += '\nGO terms:' + gobpbygene.termlist
                    else:
                        titlearray[i] += '\nGO terms:' + gobpbygene.termlist
                except:
                    print('gene not found')
                try:
                    gwascatabygene     = Gwascatabygene.objects.get(gene=origtitle)
                    if i < len(b1):
                        titlearray[i] += '\nGWAS traits:' + gwascatabygene.termlist
                    else:
                        titlearray[i] += '\nGWAS traits:' + gwascatabygene.termlist
                except:
                    print('gene not found')
            nodes['title'] = titlearray
            _add_edge_labels(nodes, edges)
            nodes=nodes.to_json(orient='records')
            edges=edges.to_json(orient='records')
            form.save()
    outputDict = {'netform':form, 'nodes':nodes, 'edges':edges, 'tarform':formtar, 'clueform':clueform, 'slug':slug, 'tfgeneseltar':tfgenesel, 'found':found, 'ngenesfound':ngenesfound, 'ngwas':ngwas, 'ssagg':ssagg, 'categorynet':categorynet,'regnetdisp':regnetdisp, 'backpage':backpage, 'genetarscore':genetarscore, 'tftarscore':tftarscore, 'attr1':attr1, 'attr2':attr2, 'attr3':attr3, 'attr4':attr4, 'attr11':attr11, 'attr12':attr12, 'attr13':attr13, 'attr14':attr14}
    return render(request, 'networksagg.html', outputDict)

def netcomp(request,slug):
    d = {'TF': ['TF'], 'tar': [1]}
    tftarscore = pd.DataFrame(data=d)
    d = {'index': ['Gene'], 'tar': [1]}
    genetarscore = pd.DataFrame(data=d)
    genetarscore = genetarscore.to_json(orient='records')
    tftarscore   = tftarscore.to_json(orient='records')
    nodes = pd.DataFrame(data=['TF','Gene'])
    nodes['id']   = [0,1]
    nodes.columns = ['label','id']
    edges= pd.DataFrame(data=[0.5])
    edges.columns= ['value']
    nodes['group']= ['tf','exp'] 
    edges['sourcelabel']='TF'
    edges['targetlabel']='gene'
    edges['from']= 0
    edges['to']  = 1
    edges['arrows']='to'
    edges['dispval'] =1
    nodes=nodes.to_json(orient='records')
    edges=edges.to_json(orient='records')
    dataset,tfgenesel,found, ngwas, ngenesfound='','nosel','',0,0
    if request.method == 'GET':
        # network form
        formtar = DiffTarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100,'tfgeneseltar':'nosel'})
        form = CompForm({'dt':'no','topbottom':'Largest','nedges':100,'tfgenesel':'nosel'})
        # Targeting form 
        clueform = ClueForm({'tfgeneselclue':'by gene'})
    else:
        form = CompForm(request.POST, auto_id=True)
        # define form tar
        formtar = DiffTarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100,'tfgeneseltar':'nosel'})
        clueform = ClueForm({'tfgeneselclue':'by gene'})
        if form.is_valid():
            nedges     = int(request.POST['nedges'])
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
            print('The number of edges is',nedges)
            # compute differential network
            try:
                object_key1='tissues/networks/' + comp1 + '.csv'
                df1=fetchNetwork(object_key1)
            except:
                object_key1='cancer/aggnets/networks/panda_' + comp1 + '.csv'
                df1=fetchNetwork(object_key1)
            try:
                object_key2='cancer/aggnets/networks/panda_' + comp2 + '.csv'   
                df2=fetchNetwork(object_key2)
            except:
                object_key2='tissues/networks/' + comp2 + '.csv'
                df2=fetchNetwork(object_key2)
            df=df2-df1
            intergenes = np.intersect1d(df1.columns,df2.columns)
            df=df[intergenes]
            if dt=='dtt':
                tftar  = df.sum(axis=1) 
                genetar= df.sum(axis=0)
            df.index.name='TF'
            df,found,ngwas,ngenesfound=selectgenes(df,tfgenesel,geneform,tfform,goform,gwasform)
            df=df.stack().dropna().reset_index().rename(columns={'TF':'source','level_1':'target', 0:'value'})
            if edgetargeting == 'on':
                object_key='tissues/motif/tissues_motif.txt'
                motif=fetchNetwork(object_key,how='motif')
                motif=motif[motif['value'] >0]
                df = pd.merge(df, motif, how ='left', on =['source', 'target'])
                df.columns=['source','target','value','dashes']
                df['dashes'] = df['dashes'].fillna(0)
            if absval == 'on':
                df['sigval']=df['value']
                df['value'] =np.abs(df['value'])
            df=df.sort_values(by=['value'])
            if topbottom=='Smallest':
                df=df.iloc[0:nedges,]
            elif topbottom=='Largest':
                df=df.iloc[(len(df)-nedges):len(df),]
            b1, c1 = np.unique(df.source, return_inverse=True)    
            b2, c2 = np.unique(df.target, return_inverse=True)  
            nodes = pd.DataFrame(data=np.concatenate((b1,b2)))
            nodes['id']=list(range(0,len(b1)+len(b2)))
            nodes.columns  = ['label','id']
            # miRNA networks
            if (slug.split('_')[-1] == 'PUMA') | (slug == 'mirnadragon'):
                nodes['group'] = ['mir']*len(b1) + ['exp']*len(b2)
            else:
                nodes['group'] = ['tf']*len(b1) + ['exp']*len(b2)
            if dt=='dee':
                nodes['value'] = deDfmean
                bb1  = np.intersect1d(b1,deDf.index)
                bb2  = np.intersect1d(b2,deDf.index)
                indInter = np.isin(nodes['label'], np.concatenate((bb1,bb2)))
                nodes.loc[indInter, 'value'] = np.concatenate((deDf[bb1],deDf[bb2]))
                bb1,bb2,deDf=[],[],[]
            if dt=='dtt':
                tff=(tftar[b1] - np.min(tftar[b1]))/(np.max(tftar[b1]) - np.min(tftar[b1]))
                gff=(genetar[b2] - np.min(genetar[b2]))/(np.max(genetar[b2]) - np.min(genetar[b2]))
                nodes['value'] = np.concatenate(( tff*100 ,gff*100 ))
            edges          = df
            edges['from']  = c1
            edges['to']    = np.max(c1)+1+c2
            edges['color'] = 'green'
            if absval == 'on':
                edges.loc[(df.sigval < 0).to_numpy(), 'color'] = 'red'
                edges['dispval'] = edges['sigval']
            elif absval == False:
                edges.loc[(df.value < 0).to_numpy(), 'color'] = 'red'
                edges['dispval'] = edges['value']
            if brd==False:
                edges['dispval'] = 1
                edges['title']=1
                del edges['value']
            elif brd=='on': # brd is weighted edges
                edges.value   = np.abs(edges.value)
                edges['title']=edges['dispval']
            if dt=='bc':
                # scale nodes by centrality
                nodes = buildNxGraph(nodes,edges,brd)
                print(nodes)
            # continue upping the df
            edges['arrows']= 'to'
            del edges['source'] 
            del edges['target']
            df=''
            # convert genes
            if nodes['label'].iloc[-1][0:4] == 'ENSG':    
                convertedgenes=convertGenelist(nodes['label'],how='sym',mod='found')
                indnan=np.argwhere(pd.isnull(convertedgenes)).ravel()
                convertedgenes[indnan] = nodes['label'].iloc[indnan]
                nodes['label'] = convertedgenes
            # build hover content
            titlearray = nodes['label'].values.copy() 
            for i in range(len(titlearray)):
                origtitle=titlearray[i]
                if i < len(b1):
                    titlearray[i] = 'Regulator name: ' + titlearray[i] 
                else:
                    titlearray[i] = 'Gene name: ' + titlearray[i]
                try:
                    gobpbygene     = Gobpbygene.objects.get(gene=origtitle)
                    if i < len(b1):
                        titlearray[i] += '\nGO terms:' + gobpbygene.termlist
                    else:
                        titlearray[i] += '\nGO terms:' + gobpbygene.termlist
                except:
                    print('gene not found')
                try:
                    gwascatabygene     = Gwascatabygene.objects.get(gene=origtitle)
                    if i < len(b1):
                        titlearray[i] += '\nGWAS traits:' + gwascatabygene.termlist
                    else:
                        titlearray[i] += '\nGWAS traits:' + gwascatabygene.termlist
                except:
                    print('gene not found')
            nodes['title'] = titlearray
            _add_edge_labels(nodes, edges)
            nodes=nodes.to_json(orient='records')
            edges=edges.to_json(orient='records')
            form.save()
    outputDict = {'netform':form, 'nodes':nodes, 'edges':edges, 'tarform':formtar, 'clueform':clueform, 'slug':slug, 'tfgeneseltar':tfgenesel, 'found':found, 'ngenesfound':ngenesfound, 'ngwas':ngwas, 'genetarscore':genetarscore, 'tftarscore':tftarscore}
    return render(request, 'netcomp.html', outputDict)

def upload(request):
    if request.method == 'GET':
        # The upload form lives on the "Upload your network" page.
        return redirect('/ownnet/1/')
    else:
        activetab='uptab'
        # network form
        form = NetForm({'dt':'no','topbottom':'Largest','nedges':100,'tfgenesel':'nosel'})
        formtar = TarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100,'tfgeneseltar':'nosel'})
        nodes = pd.DataFrame(data=['TF','Gene'])
        nodes['id']   = [0,1]
        nodes.columns = ['label','id']
        nodes['group']= ['tf','exp'] 
        edges= pd.DataFrame(data=[0.5])
        edges.columns= ['value']
        edges['from']= 0
        edges['to']  = 1
        edges['arrows']='to'
        nodes=nodes.to_json(orient='records')
        edges=edges.to_json(orient='records')
        docform = DocumentForm(request.POST, request.FILES)
        if docform.is_valid():
            newdoc = Document(docfile = request.FILES['docfile'])
            slug   = random.randint(1,1000000)
            newdoc.idd=slug
            newdoc.save()
            #df=pd.read_csv('./' + newdoc.docfile.url)
            # Redirect to the document list after POST
            return redirect('/ownnet/'+str(slug)+'/')
    outputDict = {'netform':form,'nodes':nodes,'edges':edges, 'docform': docform, 'activetab':activetab, 'formtar':formtar}
    return render(request, 'ownnet.html', outputDict)

def ownnet(request,slug):
    d = {'TF': ['TF'], 'tar': [1]}
    tftarscore = pd.DataFrame(data=d)
    d = {'index': ['Gene'], 'tar': [1]}
    genetarscore = pd.DataFrame(data=d)
    genetarscore=genetarscore.to_json(orient='records')
    tftarscore=tftarscore.to_json(orient='records')
    if request.method == 'GET':
        activetab='uptab'
        # network form
        docform  = DocumentForm()
        documents= Document.objects.all()
        form  = NetForm({'dt':'no','topbottom':'Largest','nedges':100,'tfgenesel':'nosel'})
        nodes = pd.DataFrame(data=['TF','Gene'])
        nodes['id']   = [0,1]
        nodes.columns = ['label','id']
        #nodes['x'] = [100,110]
        #nodes['y'] = [200,200]
        edges= pd.DataFrame(data=[0.5])
        edges.columns= ['value']
        nodes['group']= ['tf','exp'] 
        edges['sourcelabel']='TF'
        edges['targetlabel']='gene'
        edges['from']= 0
        edges['to']  = 1
        edges['arrows']='to'
        edges['dispval'] =1
        nodes=nodes.to_json(orient='records')
        edges=edges.to_json(orient='records')
        # Targeting form 
        formtar = TarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100,'tfgeneseltar':'nosel'})
        clueform = ClueForm({'tfgeneselclue':'by gene'})
        found,ngwas,ngenesfound,tfgenesel='',0,0,'nosel'
    else:
        activetab='nettab'
        docform   = DocumentForm()
        documents = Document.objects.get(idd=int(slug))
        df        = pd.read_csv('./' + documents.docfile.url,index_col=0,sep=',')
        documents= Document.objects.all()
        form      = NetForm(request.POST, auto_id=True)
        # define form tar
        formtar  = TarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100,'tfgeneseltar':'nosel'})
        clueform = ClueForm({'tfgeneselclue':'by gene'})
        if form.is_valid():
            seconds = time.time()
            nedges    = int(request.POST['nedges'])
            topbottom  = request.POST['topbottom']
            dt         = request.POST.get('dt', False)
            brd        = request.POST.get('brd', False)
            absval     = request.POST.get('absval', False)
            tfgenesel  = request.POST.get('tfgenesel', False)
            geneform   = request.POST.get('geneform', False)
            tfform     = request.POST.get('tfform', False)
            goform     = request.POST.get('goform', False)
            gwasform   = request.POST.get('gwasform', False)
            print('The number of edges is',nedges)
            if dt=='dtt':
                tftar  = df.sum(axis=1) 
                genetar= df.sum(axis=0)
            df,found,ngwas,ngenesfound=selectgenes(df,tfgenesel,geneform,tfform,goform,gwasform)
            # Rename then name of the index column
            df.index.name='TF'
            df=df.stack().dropna().reset_index().rename(columns={'TF':'source','level_1':'target', 0:'value'})
            if absval == 'on':
                df['sigval']=df['value']
                df['value'] =np.abs(df['value'])
            df=df.sort_values(by=['value'])
            if topbottom=='Smallest':
                df=df.iloc[0:nedges,]
            elif topbottom=='Largest':
                df=df.iloc[(len(df)-nedges):len(df),]
            b1, c1 = np.unique(df.source, return_inverse=True)    
            b2, c2 = np.unique(df.target, return_inverse=True)  
            nodes = pd.DataFrame(data=np.concatenate((b1,b2)))
            nodes['id']=list(range(0,len(b1)+len(b2)))
            nodes.columns  = ['label','id']
            nodes['group'] = ['tf']*len(b1) + ['exp']*len(b2)
            titlearray = np.append(b1,b2)
            for i in range(len(titlearray)):
                origtitle=titlearray[i]
                if i < len(b1):
                    titlearray[i] = 'Regulator name: ' + titlearray[i] 
                else:
                    titlearray[i] = 'Gene name: ' + titlearray[i]
                try:
                    gobpbygene     = Gobpbygene.objects.get(gene=origtitle)
                    if i < len(b1):
                        titlearray[i] += '\nGO terms:' + gobpbygene.termlist
                    else:
                        titlearray[i] += '\nGO terms:' + gobpbygene.termlist
                except:
                    print('gene not found')
                try:
                    gwascatabygene     = Gwascatabygene.objects.get(gene=origtitle)
                    if i < len(b1):
                        titlearray[i] += '\nGWAS traits:' + gwascatabygene.termlist
                    else:
                        titlearray[i] += '\nGWAS traits:' + gwascatabygene.termlist
                except:
                    print('gene not found')
            nodes['title'] = titlearray
            if dt=='dtt':
                tff=(tftar[b1] - np.min(tftar[b1]))/(np.max(tftar[b1]) - np.min(tftar[b1]))
                gff=(genetar[b2] - np.min(genetar[b2]))/(np.max(genetar[b2]) - np.min(genetar[b2]))
                nodes['value'] = np.concatenate(( tff*100 ,gff*100 ))
            edges          = df
            edges['from']  = c1
            edges['to']    = np.max(c1)+1+c2
            edges['color'] = 'green'
            if absval == 'on':
                edges.loc[(df.sigval < 0).to_numpy(), 'color'] = 'red'
                edges['dispval'] = edges['sigval']
            elif absval == False:
                edges.loc[(df.value < 0).to_numpy(), 'color'] = 'red'
                edges['dispval'] = edges['value']
            print(brd)
            if brd==False:
                edges['dispval'] = 1
                edges['title']=1
                del edges['value']
            elif brd=='on':
                edges.value   = np.abs(edges.value)
                edges['title']=edges['dispval']
            if dt=='bc':
                # scale nodes by centrality
                nodes = buildNxGraph(nodes,edges,brd)
                print(nodes)
            # continue upping the df
            edges['arrows']= 'to'
            del edges['source'] 
            del edges['target']
            df=''
            # convert genes
            if nodes['label'].iloc[-1][0:4] == 'ENSG':    
                convertedgenes=convertGenelist(nodes['label'],how='sym',mod='found')
                indnan=np.argwhere(pd.isnull(convertedgenes)).ravel()
                convertedgenes[indnan] = nodes['label'].iloc[indnan]
                nodes['label'] = convertedgenes
            # build hover content
            titlearray = nodes['label'].values.copy() 
            for i in range(len(titlearray)):
                origtitle=titlearray[i]
                if i < len(b1):
                    titlearray[i] = 'Regulator name: ' + titlearray[i] 
                else:
                    titlearray[i] = 'Gene name: ' + titlearray[i]
                try:
                    gobpbygene     = Gobpbygene.objects.get(gene=origtitle)
                    if i < len(b1):
                        titlearray[i] += '\nGO terms:' + gobpbygene.termlist
                    else:
                        titlearray[i] += '\nGO terms:' + gobpbygene.termlist
                except:
                    print('gene not found')
                try:
                    gwascatabygene     = Gwascatabygene.objects.get(gene=origtitle)
                    if i < len(b1):
                        titlearray[i] += '\nGWAS traits:' + gwascatabygene.termlist
                    else:
                        titlearray[i] += '\nGWAS traits:' + gwascatabygene.termlist
                except:
                    print('gene not found')
            nodes['title'] = titlearray
            _add_edge_labels(nodes, edges)
            nodes=nodes.to_json(orient='records')
            edges=edges.to_json(orient='records')
            seconds2 = time.time()
            print(seconds2-seconds)
            form.save()
        else:
            print('form not valid')
    outputDict = {'netform':form, 'nodes':nodes, 'edges':edges, 'tarform':formtar, 'clueform':clueform,'docform':docform,'slug':int(slug), 'documents':documents, 'activetab':activetab, 'tfgeneseltar':tfgenesel, 'found':found, 'ngenesfound':ngenesfound, 'ngwas':ngwas, 'tftarscore':tftarscore, 'genetarscore':genetarscore}
    return render(request, 'ownnet.html', outputDict)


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
            if topbottom=='by gene':
                tarsense='Gene targeting'
                sendto = Sendto.objects.get(idd=2) # first cancel TFs
                sendto.preload = 0
                sendto.save()
                sendto = Sendto.objects.get(idd=1) # then fecth genes
                if sendto.preload == 1:
                    up=sendto.genelistup
                    down=sendto.genelistdown
            elif topbottom=='by tf':   
                tarsense='TF targeting'
                sendto = Sendto.objects.get(idd=1) # first cancel genes
                sendto.preload = 0
                sendto.save()
                sendto = Sendto.objects.get(idd=2) # then fetch TFs
                if sendto.preload == 1: 
                    up=sendto.genelistup
                    down=sendto.genelistdown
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
    outputDict = {'cancerType': cancerType, 'dataset':dataset, 'netform':netform, 'tarform':form2, 'clueform':clueform, 'geneform':form}
    return render(request,'analysis.html',outputDict)

def drugtarg(request,slug):
    activetab='tar'
    if request.method == 'GET':
        form = TarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100,'tfgeneseltar':'nosel'})
        clueform = ClueForm({'tfgeneselclue':'by gene'})
        tfgeneseltar,found, ngwas, ngenesfound='nosel','',0,0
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
            tftarscore, foundslug, ngwasslug, ngenesfoundslug  = computetargeting(dftf,absvaltartf,topbottomtartf,nedgestartf,'tf',tfgeneseltar,geneformtar,goformtar,gwasformtar,modality='precompute')
            _set_first_column_name(tftarscore, 'TF')
            _set_first_column_name(genetarscore, 'index')
            upgenes     = genetarscore[genetarscore['tar'] > 0]
            downgenes   = genetarscore[genetarscore['tar'] < 0]
            upgenestf   = tftarscore[tftarscore['tar'] > 0]
            downgenestf = tftarscore[tftarscore['tar'] < 0]
            # populate send to enrichment button
            sendto = Sendto.objects.get(idd=0)
            sendto.preload = 1
            sendto.genelistup='\n'.join(tftarscore.iloc[:,0].values)
            sendto.save()
            sendto = Sendto.objects.get(idd=1) # genes
            sendto.preload = 1 
            sendto.genelistup='\n'.join(upgenes.iloc[:,0].values)
            sendto.genelistdown='\n'.join(downgenes.iloc[:,0].values)
            sendto.save()
            sendto = Sendto.objects.get(idd=2) # tfs
            sendto.preload = 1
            sendto.genelistup='\n'.join(upgenestf.iloc[:,0].values)
            sendto.genelistdown='\n'.join(downgenestf.iloc[:,0].values)
            sendto.save()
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
    outputDict = {'cancerType': cancerType, 'dataset':dataset, 'tarform':form,'activetab':activetab, 'tftarscore':tftarscore, 'genetarscore':genetarscore, 'clueform':clueform, 'slug':slug, 'tfgeneseltar':tfgeneseltar, 'found':found, 'ngenesfound':ngenesfound, 'ngwas':ngwas, 'ssagg':ssagg, 'categorynet':categorynet,'regnetdisp':regnetdisp, 'backpage':backpage, 'slug2':slug2, 'attr1':attr1,'attr2':attr2,'attr3':attr3,'attr4':attr4,'attr11':attr11,'attr12':attr12,'attr13':attr13,'attr14':attr14}
    page='drugtarg.html'
    return render(request, page, outputDict)

def taragg(request,slug):
    if request.method != 'POST':  # results of the Targeting form; send a refresh/bookmark back to the form
        return redirect('/networks/aggregate/%s/' % slug)
    activetab='tar'
    nodes = pd.DataFrame(data=['TF','Gene'])
    nodes['id']   = [0,1]
    nodes.columns = ['label','id']
    edges = pd.DataFrame(data=[0.5])
    edges.columns= ['value']
    nodes['group']= ['tf','exp'] 
    edges['sourcelabel']='TF'
    edges['targetlabel']='gene'
    edges['from']= 0
    edges['to']  = 1
    edges['arrows']='to'
    edges['dispval'] =1
    nodes=nodes.to_json(orient='records')
    edges=edges.to_json(orient='records')
    if request.method == 'GET':
        form = TarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100})
        netform = NetForm({'dt':'no','topbottom':'Largest','nedges':100,'tfgenesel':'nosel'})
        clueform = ClueForm({'tfgeneselclue':'by gene'})
        tfgeneseltar,found, ngwas='nosel','',0
        d = {'TF': ['TF'], 'tar': [1]}
        tftarscore = pd.DataFrame(data=d)
        d = {'index': ['Gene'], 'tar': [1]}
        genetarscore = pd.DataFrame(data=d)
        tftarscore=tftarscore.to_json(orient='records')
        genetarscore=genetarscore.to_json(orient='records')
    else:
        form = TarForm(request.POST, auto_id=True)
        netform = NetForm({'dt':'no','topbottom':'Largest','nedges':100,'tfgenesel':'nosel'})
        clueform = ClueForm({'tfgeneselclue':'by gene'})
        tfgeneseltar  = request.POST.get('tfgeneseltar', False)
        geneformtar   = request.POST.get('geneformtar', False)
        goformtar     = request.POST.get('goformtar', False)
        gwasformtar   = request.POST.get('gwasformtar', False)
        if form.is_valid():
            absvaltar      = request.POST.get('absvaltar', False)
            absvaltartf    = request.POST.get('absvaltartf', False)
            topbottomtar   = request.POST['topbottomtar']
            topbottomtartf = request.POST['topbottomtartf']
            nedgestar      = int(request.POST['nedgestar'])
            nedgestartf    = int(request.POST['nedgestartf'])
            # fetch network
            object_key,ssagg,categorynet,regnetdisp,backpage,attr1,attr2,attr3,attr4,attr11,attr12,attr13,attr14,_,_=mapObjectkey(slug)
            df=fetchNetwork(object_key)
            genetarscore, found, ngwas, ngenesfound = computetargeting(df,absvaltar,topbottomtar,nedgestar,'gene',tfgeneseltar,geneformtar,goformtar,gwasformtar)
            tftarscore, foundslug, ngwasslug, negensfoundslug    = computetargeting(df,absvaltartf,topbottomtartf,nedgestartf,'tf',tfgeneseltar,geneformtar,goformtar,gwasformtar)
            _set_first_column_name(tftarscore, 'TF')
            _set_first_column_name(genetarscore, 'index')
            upgenes     = genetarscore[genetarscore['tar'] > 0]
            downgenes   = genetarscore[genetarscore['tar'] < 0]
            upgenestf   = tftarscore[tftarscore['tar'] > 0]
            downgenestf = tftarscore[tftarscore['tar'] < 0]
            # populate send to enrichment button
            sendto = Sendto.objects.get(idd=0)
            sendto.preload = 1
            sendto.genelistup='\n'.join(tftarscore.iloc[:,0].values)
            sendto.save()
            sendto = Sendto.objects.get(idd=1) # genes
            sendto.preload = 1 
            sendto.genelistup='\n'.join(upgenes['index'].values)
            if downgenes.empty:
                sendto.genelistdown = ''
            else:
                sendto.genelistdown='\n'.join(downgenes['index'].values)
            sendto.save()
            sendto = Sendto.objects.get(idd=2) # tfs
            sendto.preload = 1
            sendto.genelistup='\n'.join(upgenestf.iloc[:,0].values)
            if downgenestf.empty:
                sendto.genelistdown = ''
            else:
                sendto.genelistdown='\n'.join(downgenestf.iloc[:,0].values)
            sendto.save()
            # convert genes
            if genetarscore['index'].iloc[0][0:4] == 'ENSG':    
                convertedgenes=convertGenelist(genetarscore['index'],how='sym',mod='found')
                indnan=np.argwhere(pd.isnull(convertedgenes)).ravel()
                convertedgenes[indnan] = genetarscore['index'].iloc[indnan]
                genetarscore['index'] = convertedgenes
            # trasnform df to json
            tftarscore=tftarscore.to_json(orient='records')
            genetarscore=genetarscore.to_json(orient='records')
        else:
            print('invalid form!')
    outputDict = {'nodes':nodes,'edges':edges,'tarform':form,'activetab':activetab, 'netform':netform, 'tftarscore':tftarscore, 'genetarscore':genetarscore, 'clueform':clueform, 'slug':slug, 'tfgeneseltar':tfgeneseltar, 'found':found, 'ngenesfound':ngenesfound, 'ngwas':ngwas, 'ssagg':ssagg, 'categorynet':categorynet,'regnetdisp':regnetdisp, 'backpage':backpage,'attr1':attr1,'attr2':attr2,'attr3':attr3,'attr4':attr4,'attr11':attr11,'attr12':attr12,'attr13':attr13,'attr14':attr14}
    page='networksagg.html'
    return render(request, page, outputDict)

def difftaragg(request,slug):
    activetab='tar'
    nodes = pd.DataFrame(data=['TF','Gene'])
    nodes['id']   = [0,1]
    nodes.columns = ['label','id']
    edges = pd.DataFrame(data=[0.5])
    edges.columns= ['value']
    nodes['group']= ['tf','exp'] 
    edges['sourcelabel']='TF'
    edges['targetlabel']='gene'
    edges['from']= 0
    edges['to']  = 1
    edges['arrows']='to'
    edges['dispval'] =1
    nodes=nodes.to_json(orient='records')
    edges=edges.to_json(orient='records')
    ngenesfound,ssagg,categorynet,regnetdisp,backpage,attr1,attr2,attr3,attr4,attr11,attr12,attr13,attr14='','','','','','','','','','','','',''
    if request.method == 'GET':
        form = DiffTarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100})
        clueform = ClueForm({'tfgeneselclue':'by gene'})
        netform = CompForm({'dt':'no','topbottom':'Largest','nedges':100,'tfgenesel':'nosel'})
        tfgeneseltar,found, ngwas='nosel','',0
        d = {'TF': ['TF'], 'tar': [1]}
        tftarscore = pd.DataFrame(data=d)
        d = {'index': ['Gene'], 'tar': [1]}
        genetarscore = pd.DataFrame(data=d)
        tftarscore=tftarscore.to_json(orient='records')
        genetarscore=genetarscore.to_json(orient='records')
    else:
        form = DiffTarForm(request.POST, auto_id=True)
        clueform = ClueForm({'tfgeneselclue':'by gene'})
        netform = CompForm({'dt':'no','topbottom':'Largest','nedges':100,'tfgenesel':'nosel'})
        tfgeneseltar  = request.POST.get('tfgeneseltar', False)
        geneformtar   = request.POST.get('geneformtar', False)
        goformtar     = request.POST.get('goformtar', False)
        gwasformtar   = request.POST.get('gwasformtar', False)
        if form.is_valid():
            absvaltar      = request.POST.get('absvaltar', False)
            absvaltartf    = request.POST.get('absvaltartf', False)
            topbottomtar   = request.POST['topbottomtar']
            topbottomtartf = request.POST['topbottomtartf']
            nedgestar      = int(request.POST['nedgestar'])
            nedgestartf    = int(request.POST['nedgestartf'])
            comp1      = request.POST.get('comp11', False)
            comp2      = request.POST.get('comp22', False)
            # fetch network
            try:
                object_key1='tissues/networks/' + comp1 + '.csv'
                df1=fetchNetwork(object_key1)
            except:
                object_key1='cancer/aggnets/networks/panda_' + comp1 + '.csv'
                df1=fetchNetwork(object_key1)
            try:
                object_key2='cancer/aggnets/networks/panda_' + comp2 + '.csv'   
                df2=fetchNetwork(object_key2)
            except:
                object_key2='tissues/networks/' + comp2 + '.csv'
                df2=fetchNetwork(object_key2)
            df=df2-df1
            intergenes = np.intersect1d(df1.columns,df2.columns)
            df=df[intergenes]
            object_key,ssagg,categorynet,regnetdisp,backpage,attr1,attr2,attr3,attr4,attr11,attr12,attr13,attr14='','','','','','','','','','','','',''
            genetarscore, found, ngwas, ngenesfound = computetargeting(df,absvaltar,topbottomtar,nedgestar,'gene',tfgeneseltar,geneformtar,goformtar,gwasformtar)
            tftarscore, foundslug, ngwasslug, negensfoundslug    = computetargeting(df,absvaltartf,topbottomtartf,nedgestartf,'tf',tfgeneseltar,geneformtar,goformtar,gwasformtar)
            _set_first_column_name(tftarscore, 'TF')
            _set_first_column_name(genetarscore, 'index')
            upgenes     = genetarscore[genetarscore['tar'] > 0]
            downgenes   = genetarscore[genetarscore['tar'] < 0]
            upgenestf   = tftarscore[tftarscore['tar'] > 0]
            downgenestf = tftarscore[tftarscore['tar'] < 0]
            # populate send to enrichment button
            sendto = Sendto.objects.get(idd=0)
            sendto.preload = 1
            sendto.genelistup='\n'.join(tftarscore.iloc[:,0].values)
            sendto.save()
            sendto = Sendto.objects.get(idd=1) # genes
            sendto.preload = 1 
            sendto.genelistup='\n'.join(upgenes['index'].values)
            if downgenes.empty:
                sendto.genelistdown = ''
            else:
                sendto.genelistdown='\n'.join(downgenes['index'].values)
            sendto.save()
            sendto = Sendto.objects.get(idd=2) # tfs
            sendto.preload = 1
            sendto.genelistup='\n'.join(upgenestf.iloc[:,0].values)
            if downgenestf.empty:
                sendto.genelistdown = ''
            else:
                sendto.genelistdown='\n'.join(downgenestf.iloc[:,0].values)
            sendto.save()
            # convert genes
            if genetarscore['index'].iloc[0][0:4] == 'ENSG':    
                convertedgenes=convertGenelist(genetarscore['index'],how='sym',mod='found')
                indnan=np.argwhere(pd.isnull(convertedgenes)).ravel()
                convertedgenes[indnan] = genetarscore['index'].iloc[indnan]
                genetarscore['index'] = convertedgenes
            # trasnform df to json
            tftarscore=tftarscore.to_json(orient='records')
            genetarscore=genetarscore.to_json(orient='records')
        else:
            print('invalid form!')
    outputDict = {'nodes':nodes,'edges':edges,'tarform':form,'activetab':activetab, 'netform':netform, 'tftarscore':tftarscore, 'genetarscore':genetarscore, 'clueform':clueform, 'slug':slug, 'tfgeneseltar':tfgeneseltar, 'found':found, 'ngenesfound':ngenesfound, 'ngwas':ngwas, 'ssagg':ssagg, 'categorynet':categorynet,'regnetdisp':regnetdisp, 'backpage':backpage,'attr1':attr1,'attr2':attr2,'attr3':attr3,'attr4':attr4,'attr11':attr11,'attr12':attr12,'attr13':attr13,'attr14':attr14}
    page='netcomp.html'
    return render(request, page, outputDict)

def owntaragg(request,slug):
    if request.method != 'POST':  # results of the Targeting form; send a refresh/bookmark back to the form
        return redirect('/ownnet/%s/' % slug)
    activetab='tar'
    nodes = pd.DataFrame(data=['TF','Gene'])
    nodes['id']   = [0,1]
    nodes.columns = ['label','id']
    edges = pd.DataFrame(data=[0.5])
    edges.columns= ['value']
    nodes['group']= ['tf','exp'] 
    edges['sourcelabel']='TF'
    edges['targetlabel']='gene'
    edges['from']= 0
    edges['to']  = 1
    edges['arrows']='to'
    edges['dispval'] =1
    nodes=nodes.to_json(orient='records')
    edges=edges.to_json(orient='records')
    if request.method == 'GET':
        form = TarForm({'topbottomtar':'Largest','nedgestar':100,'topbottomtartf':'Largest','nedgestartf':100})
        netform = NetForm({'dt':'no','topbottom':'Largest','nedges':100,'tfgenesel':'nosel'})
        clueform = ClueForm({'tfgeneselclue':'by gene'})
        tfgeneseltar,found, ngwas='','','nosel','',0
        d = {'TF': ['TF'], 'tar': [1]}
        tftarscore = pd.DataFrame(data=d)
        d = {'index': ['Gene'], 'tar': [1]}
        genetarscore = pd.DataFrame(data=d)
        tftarscore=tftarscore.to_json(orient='records')
        genetarscore=genetarscore.to_json(orient='records')
    else:
        form = TarForm(request.POST, auto_id=True)
        docform   = DocumentForm()
        netform = NetForm({'dt':'no','topbottom':'Largest','nedges':100,'tfgenesel':'nosel'})
        clueform = ClueForm({'tfgeneselclue':'by gene'})
        tfgeneseltar  = request.POST.get('tfgeneseltar', False)
        geneformtar   = request.POST.get('geneformtar', False)
        goformtar     = request.POST.get('goformtar', False)
        gwasformtar   = request.POST.get('gwasformtar', False)
        if form.is_valid():
            absvaltar      = request.POST.get('absvaltar', False)
            absvaltartf    = request.POST.get('absvaltartf', False)
            topbottomtar   = request.POST['topbottomtar']
            topbottomtartf = request.POST['topbottomtartf']
            nedgestar      = int(request.POST['nedgestar'])
            nedgestartf    = int(request.POST['nedgestartf'])
            # fetch network
            documents = Document.objects.get(idd=int(slug))
            df        = pd.read_csv('./' + documents.docfile.url,index_col=0,sep=',')
            documents = Document.objects.all()
            genetarscore, found, ngwas, ngenesfound = computetargeting(df,absvaltar,topbottomtar,nedgestar,'gene',tfgeneseltar,geneformtar,goformtar,gwasformtar)
            tftarscore, foundslug, ngwasslug, ngenesfoundslug  = computetargeting(df,absvaltartf,topbottomtartf,nedgestartf,'tf',tfgeneseltar,geneformtar,goformtar,gwasformtar)
            _set_first_column_name(tftarscore, 'TF')
            _set_first_column_name(genetarscore, 'index')
            upgenes     = genetarscore[genetarscore['tar'] > 0]
            downgenes   = genetarscore[genetarscore['tar'] < 0]
            upgenestf   = tftarscore[tftarscore['tar'] > 0]
            downgenestf = tftarscore[tftarscore['tar'] < 0]
            # populate send to enrichment button
            sendto = Sendto.objects.get(idd=0)
            sendto.preload = 1
            sendto.genelistup='\n'.join(tftarscore.iloc[:,0].values)
            sendto.save()
            sendto = Sendto.objects.get(idd=1) # genes
            sendto.preload = 1 
            sendto.genelistup='\n'.join(upgenes['index'].values)
            if downgenes.empty:
                sendto.genelistdown = ''
            else:
                sendto.genelistdown='\n'.join(downgenes['index'].values)
            sendto.save()
            sendto = Sendto.objects.get(idd=2) # tfs
            sendto.preload = 1
            sendto.genelistup='\n'.join(upgenestf.iloc[:,0].values)
            if downgenestf.empty:
                sendto.genelistdown = ''
            else:
                sendto.genelistdown='\n'.join(downgenestf.iloc[:,0].values)
            sendto.save()
            # trasnform df to json
            tftarscore=tftarscore.to_json(orient='records')
            genetarscore=genetarscore.to_json(orient='records')
        else:
            print('invalid form!')
    slug=int(slug)
    outputDict = {'nodes':nodes, 'edges':edges, 'netform':netform, 'tarform':form, 'clueform':clueform,'docform':docform,'slug':int(slug), 'documents':documents, 'activetab':activetab, 'tftarscore':tftarscore, 'genetarscore':genetarscore, 'tfgeneseltar':tfgeneseltar, 'found':found, 'ngenesfound':ngenesfound, 'ngwas':ngwas}
    page='ownnet.html'
    return render(request, page, outputDict)

def drug(request):
    drugslanding = Druglanding.objects.all()
    data = serializers.serialize("json", drugslanding)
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
    drugdesc.save()
    drugslanding = drugslanding.filter(drug=query)
    drugsample2   = drugsample.filter(pert_iname=query)[1:] # remove 'All' from display
    drugsample   = drugsample.filter(pert_iname=query)
    for dd in drugsample:
        try:
            dd.infl = str(round(float(dd.infl),4))
            dd.save()
        except:
            print('conversion failed')
    data = serializers.serialize("json", drugsample2)
    return render(request, 'drugslanding.html', {'drugslanding': drugslanding,'drugsample':drugsample,'drugdesc':drugdesc,'data':data})

def disease(request):
    if request.method == 'GET':
         sendto = Sendto.objects.get(idd=0)
         if sendto.preload == 1:
            form = DiseaseForm({'content':sendto.genelistup})
            # remove preload
            sendto.preload=0
            sendto.genelistup=''
            sendto.genelistdown=''
            sendto.save()
         else:
            form = DiseaseForm()
    else:
         form = DiseaseForm(request.POST, auto_id=True)
         if form.is_valid():
             content   = request.POST['content']
             data = content.split('\r\n')
             data = list(filter(None, data))
             tfNames = enrichmentTfNames()
             data = convertGenelist(data,known=tfNames,aliases=databaseAliases(ENRICHMENT_TFS, tfNames))
             contentdf = pd.DataFrame(data, columns = ['Gene'])
             try:
                 result  = tfEnrichmentResults(contentdf)
                 randid  = random.randint(1,1000000)
                 max_display=100
                 newID   = usage.next_result_slot()
                 rows    = []
                 for i, found in enumerate(result['phenotypes'][:max_display]):
                     disease = Disease.objects.get(idd=i+1, nuser=newID)
                     disease.disease  =found['disease']
                     disease.count    =found['count']
                     disease.intersect=found['intersect']
                     disease.pval     =round(found['pval'],5)
                     disease.qval     =round(found['qval'],5)
                     disease.hpoId    ='https://hpo.jax.org/app/browse/term/' + found['hpoId']
                     disease.query    =randid
                     rows.append(disease)
                 for i, found in enumerate(result['gwas']):
                     gwas   = Gwas.objects.get(idd=i+1, nuser=newID)
                     gwas.disease     =SHORT_GWAS_NAMES.get(found['disease'], found['disease'])
                     gwas.count       =found['count']
                     gwas.intersect   =found['intersect']
                     gwas.pval        =round(found['pval'],5)
                     gwas.qval        =round(found['qval'],5)
                     gwas.query       =randid
                     rows.append(gwas)
                 for i, found in enumerate(result['tissue_expression']):
                     tissueex   = TissueEx.objects.get(idd=i+1, nuser=newID)
                     tissueex.tissue      = found['tissue']
                     tissueex.count       = found['count']
                     tissueex.intersect   = found['intersect']
                     tissueex.pval        = round(found['pval'],5)
                     tissueex.qval        = round(found['qval'],5)
                     tissueex.tissueLink  = found['tissueLink']
                     tissueex.query       =randid
                     rows.append(tissueex)
                 for i, found in enumerate(result['tissue_targeting']):
                     tissuett   = TissueTar.objects.get(idd=i+1, nuser=newID)
                     tissuett.tissue      = found['tissue']
                     tissuett.count       = found['count']
                     tissuett.intersect   = found['intersect']
                     tissuett.pval        = round(found['pval'],5)
                     tissuett.qval        = round(found['qval'],5)
                     tissuett.tissueLink  = found['tissueLink']
                     tissuett.query       = randid
                     rows.append(tissuett)
                 accessKey = randid
                 param=Params.objects.get(id=newID)
                 param.genesdownin   =result['recognized']
                 param.genesupin     =result['submitted']
                 param.query         =randid
                 # One transaction for the whole result, instead of one per row.
                 with transaction.atomic():
                     for row in rows:
                         row.save()
                     param.save()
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

def babelomic(request):
    if request.method == 'GET':
        form = BabelForm({'topbottom':'Largest','nedges':70,'mir':'on'})
        nodes = pd.DataFrame(data=['CNV','Methylation','Histone marks','miRNA','Gene','Protein','Metabolite','Drug','Dependency'])
        nodes['id']    = [0,1,2,3,4,5,6,7,8]
        nodes.columns  = ['label','id']
        nodes['group'] = ['cnv','methyl','hm','mir','exp','prot','met','drugs','dep'] 
        edges= pd.DataFrame(data=[0.5,0.5,0.5,0.5,0.5,0.5,0.5,0.5])
        edges.columns  = ['value']
        edges['from']  = [0,1,2,3,4,5,5,5]
        edges['to']    = [4,4,4,4,5,6,7,8]
        edges['arrows']= 'to'
        nodes=nodes.to_json(orient='records')
        edges=edges.to_json(orient='records')
    else:
        form = BabelForm(request.POST, auto_id=True)
        print(form.is_valid())
        if form.is_valid():
            # Read form
            nedges    = int(request.POST['nedges'])
            topbottom = request.POST['topbottom']
            agg       = request.POST.get('agg', False)
            exp       = request.POST.get('exp', False)
            methyl    = request.POST.get('methyl', False)
            cnv       = request.POST.get('cnv', False)
            hm        = request.POST.get('hm', False)
            prot      = request.POST.get('prot', False)
            met       = request.POST.get('met', False)
            dep       = request.POST.get('dep', False)
            mir       = request.POST.get('mir', False)
            absval    = request.POST.get('absval', False)
            gp        = request.POST.get('gp', False)
            allay     = request.POST.get('allay', False)
            connex = request.POST['connex']
            # Read data
            edges=pd.read_csv('data/finalMatEdges.csv',index_col=0)
            edges['absvalue']=np.abs(edges['value'])
            print(connex)
            print(gp)
            if gp=='on':
                form.fields['mir'].widget.attrs['disabled']    = 'disabled'
                form.fields['exp'].widget.attrs['disabled']    = 'disabled'
                form.fields['methyl'].widget.attrs['disabled'] = 'disabled'
                form.fields['prot'].widget.attrs['disabled']   = 'disabled'
                form.fields['met'].widget.attrs['disabled']    = 'disabled'
                form.fields['hm'].widget.attrs['disabled']     = 'disabled'
                form.fields['agg'].widget.attrs['disabled']    = 'disabled'
                form.fields['allay'].widget.attrs['disabled']  = 'disabled'
                form.fields['cnv'].widget.attrs['disabled']    = 'disabled'
                form.fields['dep'].widget.attrs['disabled']    = 'disabled'
                if connex=='Methylation':
                    methylEdges=edges[edges.sourcegroup=='methyl']
                    methylEdges=selectEdges(methylEdges,topbottom,nedges,absval)
                    expdf=findTarget(methylEdges,edges)
                    expEdges=selectEdges(expdf,topbottom,nedges,absval)
                    #print(expEdges)
                    protdf=findTarget(expEdges,edges)
                    protEdges=selectEdges(protdf,topbottom,nedges,absval)
                    #print(protEdges)
                    mirEdges=pd.DataFrame(data=[])
                elif connex=='Histone':
                    methylEdges=edges[edges.sourcegroup=='hm']
                    methylEdges=selectEdges(methylEdges,topbottom,nedges,absval)
                    expdf=findTarget(methylEdges,edges)
                    expEdges=selectEdges(expdf,topbottom,nedges,absval)
                    #print(expEdges)
                    protdf=findTarget(expEdges,edges)
                    protEdges=selectEdges(protdf,topbottom,nedges,absval)
                    #print(protEdges)
                    mirEdges=pd.DataFrame(data=[])
                elif connex=='CNV':
                    methylEdges=edges[edges.sourcegroup=='cnv']
                    methylEdges=selectEdges(methylEdges,topbottom,nedges,absval)
                    expdf=findTarget(methylEdges,edges)
                    expEdges=selectEdges(expdf,topbottom,nedges,absval)
                    #print(expEdges)
                    protdf=findTarget(expEdges,edges)
                    protEdges=selectEdges(protdf,topbottom,nedges,absval)
                    #print(protEdges)
                    mirEdges=pd.DataFrame(data=[])
                elif connex=='miRNA':
                    mirEdges=edges[edges.sourcegroup=='mir']
                    mirEdges=selectEdges(mirEdges,topbottom,nedges,absval)
                    expdf=findTarget(mirEdges,edges)
                    expEdges=selectEdges(expdf,topbottom,nedges,absval)
                    #print(expEdges)
                    protdf=findTarget(expEdges,edges)
                    protEdges=selectEdges(protdf,topbottom,nedges,absval)
                    #print(protEdges)
                    methylEdges=pd.DataFrame(data=[])
                elif connex=='mRNA':
                    #down
                    expEdges=edges[edges.targetgroup=='exp']
                    expEdges=selectEdges(expEdges,topbottom,nedges,absval)
                    #up
                    protEdges=edges[edges.sourcegroup=='exp']
                    protEdges=selectEdges(protEdges,topbottom,nedges,absval)
                    expdf=findTarget(protEdges,edges)
                    methylEdges=selectEdges(expdf,topbottom,nedges,absval)
                    mirEdges=pd.DataFrame(data=[])
                elif connex=='Protein':
                    protEdges=edges[edges.sourcegroup=='prot']
                    protEdges=selectEdges(protEdges,topbottom,nedges,absval)
                    expEdges=edges[edges.targetgroup=='prot']
                    expEdges=selectEdges(expEdges,topbottom,nedges,absval)
                    expdf=findTarget(expEdges,edges,'source')
                    methylEdges=selectEdges(expdf,topbottom,nedges,absval)
                    mirEdges=pd.DataFrame(data=[])
                elif connex=='Metabolism':
                    protEdges=edges[edges.targetgroup=='met']
                    protEdges=selectEdges(protEdges,topbottom,nedges,absval)
                    protdf=findTarget(protEdges,edges,'source')
                    expEdges=selectEdges(protdf,topbottom,nedges,absval)
                    expdf=findTarget(expEdges,edges,'source')
                    methylEdges=selectEdges(expdf,topbottom,nedges,absval)
                    mirEdges=pd.DataFrame(data=[])
                elif connex=='Drugs':
                    protEdges=edges[edges.targetgroup=='drugs']
                    protEdges=selectEdges(protEdges,topbottom,nedges,absval)
                    protdf=findTarget(protEdges,edges,'source')
                    expEdges=selectEdges(protdf,topbottom,nedges,absval)
                    expdf=findTarget(expEdges,edges,'source')
                    methylEdges=selectEdges(expdf,topbottom,nedges,absval)
                    mirEdges=pd.DataFrame(data=[])
                elif connex=='Dependency':
                    protEdges=edges[edges.targetgroup=='dep']
                    protEdges=selectEdges(protEdges,topbottom,nedges,absval)
                    protdf=findTarget(protEdges,edges,'source')
                    expEdges=selectEdges(protdf,topbottom,nedges,absval)
                    expdf=findTarget(expEdges,edges,'source')
                    methylEdges=selectEdges(expdf,topbottom,nedges,absval)
                    mirEdges=pd.DataFrame(data=[])
                edges=pd.concat((methylEdges,mirEdges,expEdges,protEdges))
                print(edges)
            elif gp==False:
                if agg==False:
                    if (hm=='on') | (allay=='on'):
                        hmEdges=edges[edges.sourcegroup=='hm']
                        hmEdges=selectEdges(hmEdges,topbottom,nedges,absval)
                    elif hm==False: 
                        hmEdges=pd.DataFrame(data=[])
                    if (cnv=='on') | (allay=='on'):
                        cnvEdges=edges[edges.sourcegroup=='cnv']
                        cnvEdges=selectEdges(cnvEdges,topbottom,nedges,absval)
                    elif cnv==False: 
                        cnvEdges=pd.DataFrame(data=[])
                    if (methyl=='on') | (allay=='on'):
                        methylEdges=edges[edges.sourcegroup=='methyl']
                        methylEdges=selectEdges(methylEdges,topbottom,nedges,absval)
                    elif methyl==False: 
                        methylEdges=pd.DataFrame(data=[])
                    if (mir=='on') | (allay=='on'):
                        mirEdges=edges[edges.sourcegroup=='mir']
                        mirEdges=selectEdges(mirEdges,topbottom,nedges,absval)
                    elif mir==False:
                        mirEdges=pd.DataFrame(data=[])
                    if (exp=='on') | (allay=='on'):
                        expEdges=edges[edges.sourcegroup=='exp']
                        expEdges=selectEdges(expEdges,topbottom,nedges,absval)
                    elif exp==False:
                        expEdges=pd.DataFrame(data=[])
                    if (prot=='on') | (allay=='on'):
                        protEdges=edges[edges.sourcegroup=='prot']
                        protEdges=selectEdges(protEdges,topbottom,nedges,absval)
                    elif prot==False:
                        protEdges=pd.DataFrame(data=[])
                    if allay=='on':
                        form.fields['agg'].widget.attrs['disabled']  = 'disabled'
                    if (methyl==False) & (mir==False) & (allay==False) & (exp==False) & (prot==False) & (cnv==False) & (hm==False):
                        agg='on'
                        form.fields['agg'].widget.attrs['checked']    = 'checked'
                    else:
                        edges=pd.concat((cnvEdges,methylEdges,mirEdges,expEdges,protEdges,hmEdges))
                if agg=='on':
                    form.fields['mir'].widget.attrs['disabled']    = 'disabled'
                    form.fields['exp'].widget.attrs['disabled']    = 'disabled'
                    form.fields['methyl'].widget.attrs['disabled'] = 'disabled'
                    form.fields['prot'].widget.attrs['disabled']   = 'disabled'
                    form.fields['met'].widget.attrs['disabled']    = 'disabled'
                    form.fields['hm'].widget.attrs['disabled']     = 'disabled'
                    form.fields['allay'].widget.attrs['disabled']  = 'disabled'
                    form.fields['cnv'].widget.attrs['disabled']    = 'disabled'
                    form.fields['dep'].widget.attrs['disabled']    = 'disabled'
                    if absval=='on':
                        edges=edges.sort_values(by=['absvalue'])
                    elif absval==False:
                        edges=edges.sort_values(by=['value'])
                    if topbottom=='Smallest':
                        edges=edges.iloc[0:nedges,]
                    elif topbottom=='Largest':
                        edges=edges.iloc[(len(edges)-nedges):len(edges),]
            print('The number of edges is',edges.shape)
            b1, c1 = np.unique(pd.concat((edges.source,edges.target)), return_inverse=True)    
            #b2, c2 = np.unique(edges.target, return_inverse=True)  
            nodes = pd.DataFrame(data=b1)
            nodes['id']    = list(range(0,len(b1)))
            nodes.columns  = ['label','id']
            aa,bb = np.unique(c1, return_index=True)
            #aa1,bb1= np.unique(c2, return_index=True)
            vv = pd.concat((edges.sourcegroup,edges.targetgroup))
            vv.index=range(0,len(vv))
            nodes['group'] = vv.iloc[bb].values
            edges['from']  = c1[:edges.shape[0]]
            edges['to']    = c1[edges.shape[0]:]
            edges['arrows']= 'to'
            edges['color'] = 'green'
            edges.loc[(edges.value < 0).to_numpy(), 'color'] = 'red'
            edges['value'] = np.abs(edges['value'])
            del edges['source'] 
            del edges['target']
            del edges['absvalue']
            print(edges)
            nodes=nodes.to_json(orient='records')
            edges=edges.to_json(orient='records')
            form.save()
    outputDict = {'netform':form, 'nodes':nodes, 'edges':edges}
    return render(request, 'babelomic.html', outputDict)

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
        for model in tissuelanding2:
            if model.tool=='PANDA-LIONESS':
                nsamples = model.samples
    ndata,nagg=1,3
    data = serialize_samples(tissuesample)
    datathy = serialize_samples(tissuesamplethy)
    name= 'yes'
    if slug in TISSUES_WITHOUT_SAMPLE_NETWORKS:
        name='no'
    return render(request, "tissueslanding.html", {'datathy': datathy, 'tissuesamplethy': tissuesamplethy,'tissuelanding': tissuelanding, 'slug':slug,'tissuesample':tissuesample, 'name':name, 'data':data, 'ndata':ndata, 'nagg':nagg, 'nsamples':nsamples, 'slug2':slug2, 'unavailable_downloads': UNAVAILABLE_DOWNLOADS})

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

def selectEdges(edges,topbottom,nedges,absval):
    if absval=='on':
        edges=edges.sort_values(by=['absvalue'])
    elif absval==False:
        edges=edges.sort_values(by=['value'])
    if topbottom=='Smallest':
        edges=edges.iloc[0:nedges,]
    elif topbottom=='Largest':
        edges=edges.iloc[(len(edges)-nedges):len(edges),]
    return edges

def findTarget(methylEdges,edges,source='target'):
    if source=='source':
        dd=np.unique(methylEdges.source)
        ss=np.isin(edges.target, dd)
    elif source=='target':
        dd=np.unique(methylEdges.target)
        ss=np.isin(edges.source, dd)
    expEdges=edges[ss]
    return expEdges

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
        dictsample = {'LUAD_cancer': 512, 'LUSC_cancer':497, 'KIRC_cancer':512, 'PRAD_cancer':496, 'SKCM_cancer':451, 'STAD_cancer':419}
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
    returntupl = {'cancerlanding': cancerlanding, 'slug':slug[0:(len(slug)-7)], 'geo':geo, 'tool':tool, 
                  'geosample':geosample,'tcgasample':tcgasample, 'nsamples':nsamples,'ndata':ndata, 'nagg':nagg, 'data':data, 'data4tfs':data4tfs, 'data4genes':data4genes}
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
            cells.save()
        if (slug == 'ipsc') or (slug == 'cm'):
            data = serialize_samples(cellsampleEgret)
        else:
            data = serialize_samples(cellsample)
    returntupl = {'celllanding': celllanding, 'slug':slug, 'slug2':slug2,
                  'nsamples':nsamples,'ndata':ndata, 'nagg':nagg, 'data':data, 'cellsample':cellsample, 'name':name, 'tool':tool, 'tooldrag':tooldrag, 'slugname':slugname, 'cellsampleegret':cellsampleegret, 'data3':data3}
    return render(request, "celllanding.html", returntupl)

def analysis(request):
    if request.method == 'GET':
        form = GeneForm({'tfgene':''}, auto_id=True)
        combin = False
    else:
         form = GeneForm(request.POST)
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
             data = contentup.split('\r\n')
             data = list(filter(None, data))
             data = convertGenelist(data,how=how,known=dbNames,aliases=dbAliases)
             sampleUp = pd.DataFrame(data, columns = ['Gene'])
             data = contentdown.split('\r\n')
             data = list(filter(None, data))
             data = convertGenelist(data,how=how,known=dbNames,aliases=dbAliases)
             sampleDown = pd.DataFrame(data, columns = ['Gene'])
             try:
                 result  = clueregResults(gene,sampleUp,sampleDown,brd,max_display,combin)
                 randid  = random.randint(1,1000000)
                 newID   = usage.next_result_slot()
                 rowsUp,rowsDown,rowsCombUp,rowsCombDown=[],[],[],[]
                 for i in range(max_display):
                     for model, found, rows in ((DrugResultUp, result['similar'][i], rowsUp),
                                                (DrugResultDown, result['reverse'][i], rowsDown)):
                         drug = model.objects.get(idd=i+1, nuser=newID)
                         for field, value in found.items():
                             setattr(drug, field, value)
                         drug.query = randid
                         rows.append(drug)
                     if combin=='on':
                         for model, combs, rows in ((Drugcombsup, result['combup'], rowsCombUp),
                                                    (Drugcombsdown, result['combdown'], rowsCombDown)):
                             drugcomb = model.objects.get(idd=i+1, nuser=newID)
                             drugcomb.drug1 = combs['drug1'].iloc[i]
                             drugcomb.drug2 = combs['drug2'].iloc[i]
                             drugcomb.cosine= round(combs['cosine'].iloc[i],4)
                             drugcomb.abscosine= np.abs(drugcomb.cosine)
                             drugcomb.query = randid
                             rows.append(drugcomb)
                 accessKey = randid
                 param  = Params.objects.get(id=newID)
                 param.genesupin   = result['stats'][0]
                 param.genesdownin = result['stats'][1]
                 param.genesup     = result['stats'][2]
                 param.genesdown   = result['stats'][3]
                 param.query       = randid
                 param.combin     = combin
                 # One transaction for the whole result, instead of one per row.
                 with transaction.atomic():
                     for row in rowsUp+rowsDown+rowsCombUp+rowsCombDown:
                         row.save()
                     param.save()
                 usage.increment(usage.GENE_SETS_ANALYZED)
             except BadHeaderError: #find a better exception
                 return HttpResponse('Invalid header found.')
             return redirect('/drugresult/' + str(accessKey) + '/reverse/')
    analyses_count = usage.get_count(usage.GENE_SETS_ANALYZED)
    return render(request, 'analysis.html', {'geneform':form, 'analyses_count':analyses_count})

def drugresult(request, id):
    params   = Params.objects.filter(query=id)
    drugdown = DrugResultDown.objects.filter(query=id)
    drugdowncomb = Drugcombsdown.objects.filter(query=id)
    data = serializers.serialize("json", drugdown)
    sense='reverse'
    return render(request, 'drugresult.html', {'params':params,'drugdown':drugdown,'id':id, 'data': data, 'sense':sense, 'drugdowncomb':drugdowncomb})

def drugresultsimilar(request, id):
    params = Params.objects.filter(query=id)
    drugup = DrugResultUp.objects.filter(query=id)
    drugupcomb = Drugcombsup.objects.filter(query=id)
    data = serializers.serialize("json", drugup)
    sense='similar'
    return render(request, 'drugresultsimilar.html', {'params':params,'drugup':drugup,'id':id, 'data': data, 'sense':sense, 'drugupcomb':drugupcomb})

# Phenotype names too long for the results table.
SHORT_GWAS_NAMES = {
    'Response to anti-retroviral therapy ddI d4T in HIV-1 infection grade 3 peripheral neuropathy':
        'Response to anti-retroviral therapy',
    'Primary tooth development time to first tooth eruption':
        'Primary tooth to first tooth eruption',
}

def setLogpvals(rows):
    """Fill in the -log10 p-value the result pages plot, writing only the rows that need it.
    A p-value that rounded to 0 has no logarithm; cap it, or the page embeds an Infinity that
    the browser cannot parse as JSON and the plot does not appear."""
    changed = []
    for row in rows:
        logpval = -np.log10(row.pval) if row.pval > 0 else 10
        if np.isinf(logpval):
            logpval = 10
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

def about(request):
    if request.method == 'GET':
        form = ContactForm()
    else:
        form = ContactForm(request.POST)
        if form.is_valid():
            contact_name    = request.POST['contact_name']
            contact_email   = request.POST['contact_email']
            contact_subject = request.POST['contact_subject']
            content         = request.POST['content']
            print(settings.EMAIL_HOST_USER)
            try:
                send_mail(subject=contact_subject, message=content, from_email=settings.EMAIL_HOST_USER, recipient_list=['marouen.b.guebila@gmail.com',], fail_silently=False)
            except BadHeaderError:
                return HttpResponse('Invalid header found.')
            return redirect('thanks')
        else:
            return redirect('erroremail')
    return render(request, "about.html", {'contactform': form})

def thanks(request):
    if request.method == 'GET':
        form = ContactForm()
    else:
        form = ContactForm(request.POST)
        if form.is_valid():
            contact_name    = request.POST['contact_name']
            contact_email   = request.POST['contact_email']
            contact_subject = request.POST['contact_subject']
            content         = request.POST['content']
            try:
                send_mail(subject=contact_subject, message=content, from_email=settings.EMAIL_HOST_USER, recipient_list=['marouen.b.guebila@gmail.com',], fail_silently=False)
            except BadHeaderError:
                return HttpResponse('Invalid header found.')
            return redirect('thanks')
        else:
            return HttpResponse('Error')
    return render(request, "thankyou.html", {'contactform': form})

def erroremail(request):
    if request.method == 'GET':
        form = ContactForm()
    else:
        form = ContactForm(request.POST)
        if form.is_valid():
            contact_name    = request.POST['contact_name']
            contact_email   = request.POST['contact_email']
            contact_subject = request.POST['contact_subject']
            content         = request.POST['content']
            try:
                send_mail(subject=contact_subject, message=content, from_email=settings.EMAIL_HOST_USER, recipient_list=['marouen.b.guebila@gmail.com',], fail_silently=False)
            except BadHeaderError:
                return HttpResponse('Invalid header found.')
            return redirect('thanks')
        else:
            return redirect('erroremail')
    return render(request, "erroremail.html", {'contactform': form})

ENRICHMENT_TFS = 'src/diseaseEnr/TF_names_v_1.01.csv'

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
    tfdbgwas = pd.read_csv('src/diseaseEnr/TF-disease-data_Fig4_GWAS.csv')
    tfdbgwas = tfdbgwas.iloc[:170,:]

    #Compute p-values
    pvalVec = np.zeros(len(tfdbgwas))
    nCondVec= np.zeros(len(tfdbgwas))
    totPop  = 1639 #total number in population according to Lambert et al, Cell, 2018.
    #totCond = np.zeros()#total number with condition in population
    nSubset = nQueryTfs#size of subset
    #nCond   = #n condition in subset
    for i in range(len(tfdbgwas)):
        totCond       = tfdbgwas.iloc[i,3]
        gt            = tfSet(tfdbgwas.iloc[i, 4])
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
    name, count, tfs = (tfdb1.iloc[:,column].values for column in (0, 3, 4))
    gwas       = [{'disease': name[i], 'count': count[i], 'intersect': nCondVec1[i], 'pval': pvalVec1[i],
                   'qval': qval1[i], 'tfs': tfs[i]} for i in range(len(qval1))]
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

_drugDatabase = {}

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
        half = 12282 if gene==1 else 644
        _drugDatabase[gene] = (sparse_matrix, sparse_matrix[:half,:] + sparse_matrix[half:,:], genNames, drugDF)
    return _drugDatabase[gene]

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
    intersectUp     = np.array(np.isin(genNames,sampleGenesUp).ravel(), dtype=int)
    intersectDown   = np.array(np.isin(genNames,sampleGenesDown).ravel(), dtype=int)
    intersectUpOv   = np.concatenate([intersectUp, intersectUp])
    intersectDownOv = np.concatenate([intersectDown, intersectDown])

    # Compute overlap
    overlap         = intersectDownOv * sparse_matrix -intersectUpOv * sparse_matrix

    # Compute cosine similarity
    inputSig = intersectUp-intersectDown
    cosDist  = cosine_similarity(inputSig.reshape(1,-1), sparse_matrix_combined.transpose())
    cosDist  = cosDist.transpose()
    cosDist  = np.concatenate( cosDist, axis=0 )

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

def clueregResults(gene,sampleUp,sampleDown,brd,max_display,combin):
    """The answer of a CLUEreg query as plain values, for its result pages and for the API.

    Returns 'similar', the compounds whose signature the query resembles, and 'reverse', the ones
    that reverse it: max_display of each, best first, each a dict of the fields of a result row
    (orig, drug, cosine, pval, tval, overlap, the identifiers of the compound, and qval).  Also
    'combup' and 'combdown', the tables of combinations ([] unless asked for), 'stats', the four
    counts enrichCmapReg gives for the query, and 'searched', the number of compounds it was
    compared with."""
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
        pvalsUp.append(drug['pval'])
        drug['tval']    = round(np.sum( tvalUp[i,:] >= drug['cosine'] )/tvalUp.shape[1],4)
        drug['overlap'] = overlap[indSort[i]]
        drug['altid']           =drugDF.iloc[indSort[i],1]
        drug['inchi_key_prefix']=drugDF.iloc[indSort[i],5]
        drug['inchi_key']       =drugDF.iloc[indSort[i],6]
        drug['canonical_smiles']=drugDF.iloc[indSort[i],7]
        drug['pubchem_cid']     =drugDF.iloc[indSort[i],8]
        rowsUp.append(drug)
        drug = {}
        currDrugName = drugNames[indSort[-1-i]]
        drug['orig']    = currDrugName
        drug['drug']    = currDrugName[0].upper() + currDrugName[1:]
        drug['cosine']  = round(cosDist[indSort[-1-i]],4)
        drug['pval']    = np.sum( pvalDown[i,:] <= drug['cosine'] )/pvalDown.shape[1]
        drug['tval']    = round(np.sum( tvalDown[i,:] <= drug['cosine'] )/tvalDown.shape[1],4)
        pvalsDown.append(drug['pval'])
        drug['overlap'] = overlap[indSort[-1-i]]
        drug['altid']           =drugDF.iloc[indSort[-1-i],1]
        drug['inchi_key_prefix']=drugDF.iloc[indSort[-1-i],5]
        drug['inchi_key']       =drugDF.iloc[indSort[-1-i],6]
        drug['canonical_smiles']=drugDF.iloc[indSort[-1-i],7]
        drug['pubchem_cid']     =drugDF.iloc[indSort[-1-i],8]
        rowsDown.append(drug)
    # False discovery rate over every compound the query searched, not only the ones
    # it shows: take each compound's p-value, correct them together, and keep the ones
    # the result rows need.  The two directions are separate questions, so each is
    # corrected on its own.  Without the p-value array, correct over the rows shown.
    roundedCos = np.round(cosDist,4)
    for rows, sense, shown, pvalsShown in ((rowsUp, 'similar', indSort[0:max_display], pvalsUp),
                                           (rowsDown, 'reverse', indSort[-max_display:][::-1], pvalsDown)):
        everyPval = allPvals(name, np.asarray(drugDF.index), roundedCos, sense)
        if everyPval is None:
            qvals = multitest.fdrcorrection(pvalsShown)[1]
        else:
            qvals = multitest.fdrcorrection(everyPval)[1][shown]
        for i in range(max_display):
            rows[i]['qval'] = round(qvals[i],4)
    return {'similar': rowsUp, 'reverse': rowsDown, 'combup': resdfcombup, 'combdown': resdfcombdown,
            'stats': (stat1, stat2, stat3, stat4), 'searched': len(cosDist)}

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
    G = nx.Graph()
    G.add_nodes_from(nodes['id'])
    for i in range(len(edges)):
        if brd=='on':
            G.add_edge(edges['from'].iloc[i], edges['to'].iloc[i], weight=edges['value'].iloc[i])
            nodesbs = nx.betweenness_centrality(G, weight='weight')
        elif brd==False:
            G.add_edge(edges['from'].iloc[i], edges['to'].iloc[i])
            nodesbs = nx.betweenness_centrality(G)
    dictlist=[]
    for key, value in nodesbs.items():
        temp = [key,value]
        dictlist.append(value)
    nodes['value']=dictlist
    return nodes

def computetargeting(df,absvaltartf,topbottomtartf,nedgestartf,how,tfgenesel,geneform,goform,gwasform,modality='compute'):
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

def selectgenes(df,tfgenesel,geneform,tfform,goform,gwasform):
    found,ngwas, ngenesfound='',0,0
    if tfgenesel=='by gene':
        geneform=str.split(geneform,'\r\n')
        ngwas = len(geneform)
        try:
            if df.columns[0][0:4]=='ENSG':
                geneform = convertGenelist(geneform,how='ens')
            else:
                geneform = convertGenelist(geneform)
            found='found'
        except:
            print('no intersection')
        intergenes=np.intersect1d(geneform,df.columns)
        ngenesfound = intergenes.size
        if intergenes.size > 0:
            found='found'
            df=df.loc[:,intergenes]
    elif tfgenesel=='by tf':
        tfform=str.split(tfform,'\r\n')
        ngwas = len(tfform)  
        try:
            tfform=str.split(tfform,'\r\n')
            tfform = convertGenelist(tfform)          
            found='found'
            print('hello')
        except:
            print('no intersection')
        intertfs=np.intersect1d(tfform,df.index)
        ngenesfound = intertfs.size
        if intertfs.size> 0:
            found='found'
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

def fetchNetwork(object_key,how='net',sexind=[]):
    pathsys = '/home/ubuntu/' #'/Users/mab8354/Downloads/' 
    client = boto3.client('s3')
    bucket_name = 'granddb'
    csv_obj = client.get_object(Bucket=bucket_name, Key=object_key)
    body = csv_obj['Body']
    if object_key[-3:]=='.h5':
        client.download_file(bucket_name, object_key, pathsys+object_key.split('/')[-1]) 
    else:
        csv_string = body.read().decode('utf-8')
    if how=='net':
        if (object_key in ['cancer/colon_cancer/cancer_colon_expression_tcga.txt','cancer/colon_cancer/cancer_colon_expression_geo.txt','cancer/pancreas_cancer/pdac_expression_sd_log_04.txt']) | (str.split(object_key,'_')[0] == 'cancer/aggnets/expression/expression') | (str.split(object_key,'_')[0] == 'cancer/aggnets/expression/recount3'):
            df = pd.read_csv(StringIO(csv_string),index_col=0,sep='\t')  
        elif object_key[-3:]=='.h5':
            df = pd.read_hdf(pathsys+object_key.split('/')[-1])
            os.system('rm '+pathsys+object_key.split('/')[-1])
        else:
            df = pd.read_csv(StringIO(csv_string),index_col=0,sep=',')
            if len(sexind) != 0:
                df=df.iloc[:,sexind]
    elif how=='motif':
        if (str.split(object_key,'_')[-2] == 'otter') | (str.split(object_key,'/')[-1][0:3]=='GSM'):
            df = pd.read_csv(StringIO(csv_string), sep=',',index_col=0)
            df=df.stack().dropna().reset_index().rename(columns={'TF':'source','level_1':'target', 0:'value'})
        else:
            df = pd.read_csv(StringIO(csv_string), sep='\t', header=None)
        df.columns=['source','target','value']
    elif how=='sig':
        df = pd.read_csv(StringIO(csv_string),index_col=1,sep=',')
    return df

def selectgenestar(genetarscore,tfgenesel,geneform,goform,gwasform):
    found,ngwas,ngenesfound='',0,0
    if tfgenesel=='by gene':
        geneform=str.split(geneform,'\r\n')
        ngwas = len(geneform)
        try:
            if genetarscore.iloc[0,0][0:4]=='ENSG':
                geneform = convertGenelist(geneform,how='ens')
            else:
                geneform = convertGenelist(geneform)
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
    elif slug[:6] in ['COAD_1','COAD_2']: # colon cancer
        ssagg='Aggregate'
        categorynet='Cancer'
        if slug[:6]=='COAD_1':
            object_key = 'cancer/colon_cancer/networks/panda/Colon_cancer_TCGA.csv'
            if modality == 'motif':
                object_key='cancer/colon_cancer/cancer_colon_motif.txt'
            elif modality == 'expression':
                object_key='cancer/colon_cancer/cancer_colon_expression_tcga.txt'
        elif slug[:6]=='COAD_2':
            object_key = 'cancer/colon_cancer/networks/panda/Colon_cancer_GEO.csv'
            if modality == 'motif':
                object_key='cancer/colon_cancer/cancer_colon_motif_geo.txt'
            elif modality == 'expression':
                object_key='cancer/colon_cancer/cancer_colon_expression_geo.txt'
        backpage   = 'cancers/GBM_cancer'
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
            if str.split(slug,'_')[1] == '1':
                object_key = 'cancer/colon_cancer/networks/lioness/Colon_cancer_sample_' + tcganame + '.csv'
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
                    object_key='cancer/colon_cancer/cancer_colon_motif.txt'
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