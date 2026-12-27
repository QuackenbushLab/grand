import pandas as pd
import os
from io import StringIO
import boto3
import numpy as np

geotcga=pd.read_csv('Colon_cancer_TCGA_AllSamples.txt',sep='\t')

# columns of the table: TF, gene, prior, panda, then one column per sample. The loop starts at 3, the
# aggregate PANDA network, which goes to networks/panda/Colon_cancer_TCGA.csv (GEO below:
# Colon_cancer_GEO.csv); the sample networks follow, in networks/lioness/.
# The files on the site were written with the number reader pandas had before 1.2, which is off in the last
# place for part of the numbers (-0.94943 came out as -0.9494299999999999). pandas 1.2 to 2.x with
# pd.read_csv(..., float_precision='legacy') gives the files of the site byte for byte (checked on both
# aggregates and six sample networks). The readers since then write the table's own digits: the same values
# to 4e-15, in smaller files
for i in range(3,geotcga.shape[1]):
    # the table lists the genes in the order of the expression file, and the values keep that order:
    # np.unique would sort the names and put 3,628 (TCGA) or 54 (GEO) of them over another gene's column
    sampleNet = pd.DataFrame(index=geotcga.iloc[0:661,0], columns=pd.unique(geotcga.iloc[:,1])
                         , data=geotcga.iloc[:, i].values.reshape((12817, 661)).T)
    if geotcga.columns[i] == 'panda':  # the aggregate network of the data set, served from networks/panda/
        key = 'cancer/colon_cancer/networks/panda/Colon_cancer_TCGA.csv'
    else:
        key = 'cancer/colon_cancer/networks/lioness/Colon_cancer_sample_' + geotcga.columns[i] + '.csv'
    bucket = 'granddb'  # already created on S3
    csv_buffer = StringIO()
    sampleNet.to_csv(csv_buffer)
    s3_resource = boto3.resource('s3')
    res = s3_resource.Object(bucket, key).put(Body=csv_buffer.getvalue())
    if res['ResponseMetadata']['HTTPStatusCode'] == 200:
        os.system(
            'aws s3api put-object-acl --bucket granddb --key ' + key + ' --acl public-read')
        resURL = 'https://granddb.s3.amazonaws.com/' + key
        print(resURL)
    else:
        print('error')

geotcga=pd.read_csv('Colon_cancer_GEO_AllSamples.txt',sep='\t')

for i in range(3,geotcga.shape[1]):
    # the table lists the genes in the order of the expression file, and the values keep that order:
    # np.unique would sort the names and put 3,628 (TCGA) or 54 (GEO) of them over another gene's column
    sampleNet = pd.DataFrame(index=geotcga.iloc[0:661,0], columns=pd.unique(geotcga.iloc[:,1])
                         , data=geotcga.iloc[:, i].values.reshape((12817, 661)).T)
    if geotcga.columns[i] == 'panda':  # the aggregate network of the data set, served from networks/panda/
        key = 'cancer/colon_cancer/networks/panda/Colon_cancer_GEO.csv'
    else:
        key = 'cancer/colon_cancer/networks/lioness/Colon_cancer_sample_' + geotcga.columns[i] + '.csv'
    bucket = 'granddb'  # already created on S3
    csv_buffer = StringIO()
    sampleNet.to_csv(csv_buffer)
    s3_resource = boto3.resource('s3')
    res = s3_resource.Object(bucket, key).put(Body=csv_buffer.getvalue())
    if res['ResponseMetadata']['HTTPStatusCode'] == 200:
        os.system(
            'aws s3api put-object-acl --bucket granddb --key ' + key + ' --acl public-read')
        resURL = 'https://granddb.s3.amazonaws.com/' + key
        print(resURL)
    else:
        print('error')

# left from an earlier version: the published tables networks/lioness/Colon_cancer_{TCGA,GEO}_AllSamples.csv
# keep the TF, gene, prior and panda columns, which these two lines would drop
gg=geotcga.iloc[:,4:]
gg.to_csv('Colon_cancer_GEO_AllSamples.csv',sep=',')



