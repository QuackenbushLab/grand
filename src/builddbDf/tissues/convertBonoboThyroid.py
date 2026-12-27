# GTEx thyroid networks made with BONOBO and PANDA (tissues/networks/panda_bonobo/): the sample table, and each
# network from a list of edges (tf, gene, motif, value) to a TF by gene matrix.
# This was the second half of cancer/bonobo/convert_bonobo.py, which keeps the breast cancer miRNA networks.
import os
import pandas as pd
import boto3
from io import StringIO # python3; python2: BytesIO

# remove redundant samples

df1=pd.read_csv('~/Downloads/GTEx_thyroid_allSex.txt',sep='\t')
df2=pd.read_csv('~/Downloads/GTEx_thyroid_phenotypes_GRAND.txt',sep=" ")

samples=df1.columns[1:]

newdf2=df2.loc[samples,]

newind=[]
for i in range(len(newdf2.index)):
    newind.append(str.split(newdf2.index[i],'.')[0])

newdf2.index = newind
newdf2.to_csv('~/granddb/static/data/GTEx_thyroid_phenotypes_GRAND_red.csv')


#reformat PAANDA from edges to matrix
session = boto3.Session( aws_access_key_id='', aws_secret_access_key='')

s3 = session.resource('s3')

my_bucket = s3.Bucket('jqlabusers')

for my_bucket_object in my_bucket.objects.filter(Prefix="esaha/LIGER/BONOBO_2023/networks/BonoboPanda_GTEx_thyroid/single_panda/"):
    if my_bucket_object.key=='esaha/LIGER/BONOBO_2023/networks/BonoboPanda_GTEx_thyroid/single_panda/':
        continue
    print(my_bucket_object.key)
    os.system('aws s3 cp s3://jqlabusers/'+my_bucket_object.key+' .')
    filename=os.path.basename(my_bucket_object.key)
    df2net=pd.read_csv('/home/ubuntu/'+filename,sep='\t')
    df2net = df2net.drop(['motif'], axis=1)
    unstacked_df2net = df2net.pivot_table(columns='gene',index = 'tf')
    newcols = [col[1] for col in unstacked_df2net.columns]
    unstacked_df2net.columns = newcols
    unstacked_df2net.index.names = ['TF']
    unstacked_df2net.to_csv('/home/ubuntu/Downloads/newnets/'+'THY_PANDA_BONOBO_'+filename[:-6]+'.csv')
    os.system('rm /home/ubuntu/'+filename)




client = boto3.client('s3')
bucket_name = 'granddb'
csv_obj = client.get_object(Bucket=bucket_name, Key='tissues/networks/panda_bonobo/THY_PANDA_BONOBO_GTEX-111CU-0226-SM-5GZXC.csv')
body = csv_obj['Body']
csv_string = body.read().decode('utf-8')
df = pd.read_csv(StringIO(csv_string),index_col=0,sep=',')

dff=df.stack().reset_index().rename(columns={'TF':'source','level_1':'target', 0:'value'})

dff.sort_values(by=['value'])
