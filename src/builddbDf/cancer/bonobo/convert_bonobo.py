# Breast cancer BONOBO miRNA networks (cancer/breast_cancer/bonobo/networks/) and their expression file.
# The thyroid tissue networks made with BONOBO are converted in tissues/convertBonoboThyroid.py.
import os
import pandas as pd
import boto3
from io import StringIO # python3; python2: BytesIO

session = boto3.Session( aws_access_key_id='', aws_secret_access_key='')

s3 = session.resource('s3')

my_bucket = s3.Bucket('jqlabusers')

for my_bucket_object in my_bucket.objects.filter(Prefix="esaha/LIGER/BONOBO_2023/networks/GSE19783_bonobo_coexpression/"):
    if my_bucket_object.key=='esaha/LIGER/BONOBO_2023/networks/GSE19783_bonobo_coexpression/':
        continue
    print(my_bucket_object.key)
    # fetch with the account's credentials, as tissues/convertBonoboThyroid.py does, and stop if that fails.
    # The bucket is not public: "curl -O" on the https address saves S3's error page under the file's
    # name, and that page was then written out as a network of one 46-byte line (20 samples, July 2024).
    if os.system('aws s3 cp s3://jqlabusers/'+my_bucket_object.key+' .') != 0:
        raise RuntimeError('could not fetch '+my_bucket_object.key)
    filename=os.path.basename(my_bucket_object.key)
    df=pd.read_csv('/home/ubuntu/'+filename,sep='\t')
    mirIndex=19504
    # the source is a square matrix: 19,504 genes, then the miRNAs
    if df.shape[0]!=df.shape[1] or df.shape[1]<=mirIndex:
        raise RuntimeError('%s is not the gene and miRNA matrix: shape %s' % (filename, df.shape))
    mirNames =df.columns[mirIndex:]
    geneNames=df.columns[:mirIndex]
    newdf = df.iloc[mirIndex:,:mirIndex]
    newdf.index = mirNames
    newdf.to_csv('/home/ubuntu/Downloads/newnets/'+'BRCA_mirna_'+filename[:-4]+'.csv')
    os.system('rm /home/ubuntu/'+filename)

#expression
expfile='~/Downloads/GSE19783_miRNA_mRNA_expression.txt'
dfexp=pd.read_csv(expfile,sep=' ')
dfexp.to_csv('~/Downloads/GSE19783_miRNA_mRNA_expression.csv')
