import pandas as pd
import os
import numpy as np
from netZooPy import dragon

# Builds the two files of the DRAGON miRNA network of the CCLE cell lines:
#   dragon_mirna_CCLE.csv   partial correlations between the miRNAs (rows) and the genes (columns)
#   merged_gene_mirna.csv   expression of these genes and miRNAs in the cell lines of the network
# Run it from a folder whose data/ holds sample_info.csv (the DepMap table of cell lines: it gives
# the DepMap ID of a CCLE name), CCLE_miRNA_20181103.gct and CCLE_expression.csv (both are in
# cells/expression/ of the bucket). The two files are written in that folder.

def Scale(X): #(temporaily)
    X_temp = X
    X_std = np.std(X_temp, axis=0)
    X_mean = np.mean(X_temp, axis=0)
    return (X_temp - X_mean) / X_std

def convertToDepMap(methyl,cellNames):
    # convert cell names to depmap IDs
    interListBool = np.in1d(methyl.columns, cellNames['CCLE_Name'])
    # Some cell lines do not exist in depmap so remove them
    methyl = methyl.loc[:, interListBool]
    # rename methyl columns
    interList = np.intersect1d(methyl.columns, cellNames['CCLE_Name'], return_indices=True)
    # intersect1d gives the common names sorted, with the place of each in both lists: put the
    # columns in that order first, so that every column gets the ID of its own cell line
    methyl = methyl.iloc[:, interList[1]]
    methyl.columns = cellNames['DepMap_ID'][interList[2]].values
    return methyl

def alignDF(expression, methyl, remove_std=0):
    # expression has the cell lines in rows, methyl has them in columns
    interListMerge = np.intersect1d(methyl.columns, expression.index, return_indices=True)
    methyl = methyl.iloc[:, interListMerge[1]]
    expression = expression.iloc[interListMerge[2], :]
    if remove_std==1:
        # remove columsn with zero std
        a = np.std(expression, axis=0)
        expression = expression.drop(labels=expression.columns[np.where(a == 0)[0]], axis=1)
    elif remove_std==2:
        # remove columsn with zero std
        a = np.std(methyl, axis=0)
        methyl = methyl.drop(labels=methyl.columns[np.where(a == 0)[0]], axis=1)
    return expression, methyl

def estimateDragonValues(ppiMat, expressionMat):
    lambdas_exp_ppi, lambdas_landscape_exp_ppi = dragon.estimate_penalty_parameters_dragon(ppiMat, expressionMat)
    print('lambdas are ', lambdas_exp_ppi)
    # compute partial correlation
    r_exp_ppi = dragon.get_partial_correlation_dragon(ppiMat, expressionMat, lambdas_exp_ppi)
    adj_p_vals_exp_ppi=[]
    return r_exp_ppi, adj_p_vals_exp_ppi

def createVisNet(methyl,expression,r_methyl_mrna,methylMat,layer1,layer2,nedges=2000):
    if methyl.shape[1]==expression.shape[0]:
        pdNames_methyl_mrna = methyl.index.append(expression.columns)
    elif methyl.shape[0]==expression.shape[1]: #>>> methyl.shape (255, 19138) >>> expression.shape (12755, 255)
        pdNames_methyl_mrna = methyl.columns.append(expression.index)
    elif methyl.shape[0] == expression.shape[0]:
        pdNames_methyl_mrna = methyl.columns.append(expression.columns)
    r_methyl_mrna_pd = pd.DataFrame(r_methyl_mrna,index=pdNames_methyl_mrna,columns=pdNames_methyl_mrna)
    r_methyl_mrna_pd = r_methyl_mrna_pd.iloc[:methylMat.shape[1],methylMat.shape[1]:]
    return r_methyl_mrna_pd

# Parameters
imputationMissing='zero'

# 0. Load metadata
cellNames=pd.read_csv('data/sample_info.csv')

# II. MiRna-mRNA
# 1. Read miRNA and mRNA
mirna=pd.read_csv('data/CCLE_miRNA_20181103.gct',sep='\t',comment='#',skiprows=2,index_col=1)
expression=pd.read_csv('data/CCLE_expression.csv',index_col=0)
# 2. remove unnecessary columns
mirna = mirna.iloc[:,1:]
# 3. convert cell names to depmap IDs
mirna=convertToDepMap(mirna,cellNames)
# 4. align dataframes
expression,mirna=alignDF(expression,mirna,remove_std=1)
print(mirna.shape,expression.shape)
# 5. Call DRAGON
mirnaMat     = mirna.values
expressionMat= expression.values
# 6. Transpose and scale arrays (do not transpose expression)
mirnaMat     = Scale(np.transpose(mirnaMat)) #replace by dragon.scale
expressionMat= Scale(expressionMat)
# 7. Estimate lambdas
r_mir_exp, adj_p_vals_mir_exp=estimateDragonValues(mirnaMat, expressionMat)
# 8. take mirna to mRNA network
mir_exp_edges=createVisNet(mirna,expression,r_mir_exp,mirnaMat,'mir','exp')

# clean up genes names
mirVec=[]
for mir in mir_exp_edges.columns:
    mirVec.append(str.split(mir,' ')[0])

mir_exp_edges.columns = mirVec

mir_exp_edges.to_csv('dragon_mirna_CCLE.csv')





# build merged gene and mirna expression
mirna = pd.read_csv('data/CCLE_miRNA_20181103.gct', sep='\t', comment='#', skiprows=2, index_col=1)
mirna = mirna.iloc[:, 1:]
expression = pd.read_csv('data/CCLE_expression.csv', index_col=0)

newvec=[]
for exp in expression.columns:
    newvec.append(str.split(exp,' ')[0])
expression.columns = newvec

mirna=convertToDepMap(mirna,cellNames)
# 4. align dataframes
expression,mirna=alignDF(expression,mirna,remove_std=1)
mirna=mirna.transpose()
a=pd.concat((expression, mirna) ,axis=1)
a.to_csv('merged_gene_mirna.csv')
