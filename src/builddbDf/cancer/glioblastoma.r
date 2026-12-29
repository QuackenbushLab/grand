# Glioblastoma LIONESS networks: one file per sample, and the table of all samples.
# dataset   input (s3://granddb/data/)   saved here as   samples   table written
# 'd1'      net_tcga1.RData              netd1.RData     522       Gbm_cancer_TCGA1_AllSamples.txt
# 'd2'      net_tcga2.RData              netd2.RData     431       Gbm_cancer_TCGA2_AllSamples.txt
# 'v'       net_ggn.RData                netv.RData       70       Gbm_cancer_GGN_AllSamples.txt
# sampleorder_fullnames<dataset>.txt, next to this script, names the sample columns of net in their order
# (the TCGA tables call their columns tcga.02.0001; the files carry the full barcode).
dataset='d1'
load(paste0('net',dataset,'.RData'))
generateNetworks=1
nTissues=dim(net)[2]
offset=2
nTFs=650
tissues = read.csv(paste0('sampleorder_fullnames',dataset,'.txt'),header=FALSE)
tissues=tissues[,1]
if(generateNetworks){
  k=1
  for(i in (1+offset):nTissues){
    d = net[,i]
    d <- matrix(d, nrow = nTFs) # the edges list the TF fastest, so fill the matrix by column
    rownames(d) = net[1:nTFs,1]
    colnames(d) = unique(net[,2])
    write.csv(d,paste0(tissues[k],".csv"))
    system(paste0('aws s3 cp ',tissues[k],'.csv s3://granddb/cancer/glioblastoma_cancer/networks/lioness/ --profile shared'))
    system(paste0('rm ', tissues[k], '.csv'))
    k=k+1
  }
}

# save full dataset
if(dataset=='v'){
  write.csv(net,'Gbm_cancer_GGN_AllSamples.txt')
}else if (dataset=='d1'){
  write.csv(net,'Gbm_cancer_TCGA1_AllSamples.txt')
}else if (dataset=='d2'){
  write.csv(net,'Gbm_cancer_TCGA2_AllSamples.txt') 
}
  
# annotate clinical data: clin, the clinical table of the data set, is not in net<dataset>.RData and has
# to be loaded before this point
if(exists('clin')){
  rownames(clin) = tissues
  write.csv(clin,paste0('~/Downloads/GBM_',dataset,'_clinvar.csv'))
}
