# GTEx LIONESS networks, one file per sample: tissues/networks/lioness/singleSample/<Tissue>_tissue_sample_<sample>.csv,
# from the table of each tissue, tissues/networks/lioness/<Tissue>_AllSamples.csv (rows "TF::gene", one column per sample).
# The files of January 2021 were written with the number reader pandas had before 1.2, which is off by one or two
# units in the last place for about 3 numbers in 10: pandas 1.2 to 2.x with dd.read_csv(pathToFile,
# float_precision='legacy') gives them byte for byte. To write new files use pandas 3, or float_precision='round_trip'
# before it: these write the table's own digits, as regenSingleSamples.py does for chosen samples. The default reader
# of pandas 1.2 to 2.x is not exact either (see the README).
# The Pancreas files on the site were not written here but by the last block of convertLionessRdata.r, from
# another export of the pancreas networks; this script would replace them with the values of Pancreas_AllSamples.csv.
import boto3
import pandas as pd
import dask.dataframe as dd
from io import StringIO
import os

tissues=['Adipose_Subcutaneous_Tissue'
            ,'Adipose_Visceral_Tissue'
            ,'Adrenal_Gland_Tissue'
            ,'Artery_Aorta_Tissue'
            ,'Artery_Coronary_Tissue'
            ,'Artery_Tibial_Tissue'
            ,'Brain_Other_Tissue'
            ,'Brain_Cerebellum_Tissue'
            ,'Brain_Basal_Ganglia_Tissue'
            ,'Breast_Tissue'
            ,'Colon_Sigmoid_Tissue'
            ,'Colon_Transverse_Tissue'
            ,'Gastroesophageal_Junction_Tissue'
            ,'Esophagus_Mucosa_Tissue'
            ,'Esophagus_Muscularis_Tissue'
            ,'Heart_Atrial_Appendage_Tissue' ,'Heart_Left_Ventricle_Tissue'
            ,'Liver_Tissue' ,'Lung_Tissue'
            ,'Muscle_Skeletal_Tissue'
            ,'Tibial_Nerve_Tissue'
            ,'Pancreas_Tissue' ,'Pituitary_Tissue'
            ,'Skin_Tissue'
            ,'Intestine_Terminal_Ileum_Tissue'
            ,'Spleen_Tissue' ,'Stomach_Tissue' ,'Thyroid_Tissue'
            ,'Whole_Blood_Tissue']
tissuesCase=['Adipose_subcutaneous_tissue'
            ,'Adipose_visceral_tissue'
            ,'Adrenal_gland_tissue'
            ,'Artery_aorta_tissue'
            ,'Artery_coronary_tissue'
            ,'Artery_tibial_tissue'
            ,'Brain_other_tissue'
            ,'Brain_cerebellum_tissue'
            ,'Brain_basal_ganglia_tissue'
            ,'Breast_tissue'
            ,'Colon_sigmoid_tissue'
            ,'Colon_transverse_tissue'
            ,'Gastroesophageal_junction_tissue'
            ,'Esophagus_mucosa_tissue'
            ,'Esophagus_muscularis_tissue'
            ,'Heart_atrial_appendage_tissue' ,'Heart_left_ventricle_tissue'
            ,'Liver_tissue' ,'Lung_tissue'
            ,'Muscle_skeletal_tissue'
            ,'Tibial_nerve_tissue'
            ,'Pancreas_tissue' ,'Pituitary_tissue'
            ,'Skin_tissue'
            ,'Intestine_terminal_ileum_tissue'
            ,'Spleen_tissue' ,'Stomach_tissue' ,'Thyroid_tissue'
            ,'Whole_blood_tissue']
k=0
for slug3 in tissues:
    pathToFile = slug3[:-7] + '_AllSamples.csv'  # Adipose_Subcutaneous_AllSamples.csv
    generateSample=1
    if generateSample==1:
        os.system('aws s3 cp s3://granddb/tissues/networks/lioness/'+pathToFile+' .')
        df_train = dd.read_csv(pathToFile)
        df_train = df_train.compute()
        tfs   = pd.read_csv('src/tissue_tfs.csv' ,header=None)
        genes = pd.read_csv('src/tissue_genes.csv' ,header=None)
        tfs.columns   = ['' ,'']
        genes.columns = ['' ,'']
        # one file per sample column of the table; its first column holds the "TF::gene" row names.
        # A list of sample numbers per tissue stood here. It gave 335 for Thyroid, which has 355, so the
        # files of 20 thyroid samples were not written (they were added with regenSingleSamples.py)
        for sampleid in range(1, df_train.shape[1]):
            sampleNet  = pd.DataFrame(index=tfs.iloc[1: ,1] ,columns=genes.iloc[: ,1]
                                     ,data=df_train.iloc[: ,sampleid].values.reshape((644 ,30243)))
            fileName   = tissuesCase[k] + '_sample' + '_' + df_train.columns[sampleid] + '.csv'
            bucket     = 'granddb' # already created on S3
            csv_buffer = StringIO()
            sampleNet.to_csv(csv_buffer)
            s3_resource = boto3.resource('s3')
            res =s3_resource.Object(bucket, 'tissues/networks/lioness/singleSample/' + fileName).put(Body=csv_buffer.getvalue())
            if res['ResponseMetadata']['HTTPStatusCode'] == 200:
                os.system('aws s3api put-object-acl --bucket granddb --key tissues/networks/lioness/singleSample/' + fileName  + ' --acl public-read')
                resURL ='https://granddb.s3.amazonaws.com/tissues/networks/lioness/singleSample/' + fileName
                print(resURL)
            else:
                print('error')
        os.system('rm ' + pathToFile)
    k=k+1
