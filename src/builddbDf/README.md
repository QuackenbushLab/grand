# Scripts that build the files GRAND serves

One folder per class of network, as on the site: `tissues/`, `cancer/`, `cells/`, `drugs/`.
The scripts write the network files of the `granddb` bucket and the tables the site's database
is loaded from. The site imports nothing from this folder.

They were written to be run once, by hand, block by block: most have paths of the machine they
ran on, and several upload as they go. Read a script before running it.

## Which script writes which files

`Checked` says what was run in December 2026: the script as it is here, on the input named, with
the upload replaced by a comparison with the published object. "Identical" means the same size
and the same S3 ETag (the md5 of the content, or of its 8 MiB parts), or the same bytes after a
download where the ETag could not be recomputed.

### tissues/ (GTEx)

| Files in `s3://granddb/` | Script | Input | Checked |
|---|---|---|---|
| `tissues/networks/<Tissue>.csv`, 38 PANDA networks; `tissues/expression/<Tissue>.csv` | `buildTissueDf.r`, first part | `tissues/networks/GTEx_PANDA_tissues.RData` | 38 of 38 networks and 38 of 38 expression files identical |
| `tissues/networks/puma/`, 76 PUMA networks; `tissues/expression/puma/` | `buildTissueDf.r`, PUMA part | `GTEx_PUMA_tissues.RData`, not in the bucket | not run: no input |
| `tissues/networks/lioness/<Tissue>_AllSamples.csv`, 29 tables | `convertLionessRdata.r`, first block | one `<tissue>.RData` per tissue, not in the bucket | not run: no input |
| `tissues/networks/lioness/Artery_Aorta_AllSamples.csv` | `rebuildAortaTable.py`, checked by `validateAortaTable.py` | the 247 aorta sample files | the table was lost and was put together again from its sample files in 2026. Three samples: `generateSingleSample.py` gives the sample files back byte for byte (see "Number format" below) |
| `tissues/networks/lioness/singleSample/`, 8,279 sample networks | `generateSingleSample.py`; `regenSingleSamples.py` writes chosen samples only | the table of the tissue | Thyroid, six samples: see "Number format" below |
| the 193 `Pancreas_tissue_sample_*` files of that folder | `convertLionessRdata.r`, last block | `pancreas.RData`, not in the bucket | not run: no input. `generateSingleSample.py` would write them from `Pancreas_AllSamples.csv`, another export, whose values differ |
| `tissues/networks/panda_bonobo/`, 653 thyroid networks | `convertBonoboThyroid.py` | `s3://jqlabusers/esaha/LIGER/BONOBO_2023/networks/BonoboPanda_GTEx_thyroid/single_panda/` (376 of the 653 are in deep archive) | one network: identical |

`buildTissueDf.r` (rest), `augmentgtexdf.py` and `addcleangtexname.py` build the tissue and sample
tables of the site.

### cancer/

| Files in `s3://granddb/cancer/` | Script | Input | Checked |
|---|---|---|---|
| `colon_cancer/networks/panda/Colon_cancer_{TCGA,GEO}.csv`; `colon_cancer/networks/lioness/Colon_cancer_sample_*.csv`, 445 and 1,193 | `ColontcgaGEOSamples.py` | `Colon_cancer_{TCGA,GEO}_AllSamples.txt`, tab separated; the bucket has them comma separated, `colon_cancer/networks/lioness/Colon_cancer_{TCGA,GEO}_AllSamples.csv` | both aggregates and three samples of each data set, from the columns of the published tables: identical, with the number reader of the time (see below) |
| `glioblastoma_cancer/networks/lioness/GSM*.csv`, 70, and `Gbm_cancer_GGN_AllSamples.txt` | `glioblastoma.r`, `dataset='v'` | `data/net_ggn.RData`; `sampleorder_fullnamesv.txt`, the column names of its table | 70 of 70 samples and the table identical |
| `glioblastoma_cancer/networks/lioness/TCGA-*.csv`, 522 and 431, and `Gbm_cancer_TCGA{1,2}_AllSamples.txt` | `glioblastoma.r`, `dataset='d1'`, `'d2'` | `data/net_tcga1.RData`, `data/net_tcga2.RData`; `sampleorder_fullnamesd1.txt`, `sampleorder_fullnamesd2.txt` | three samples of each, from the columns of the published table: identical. The two lists of names were lost; they are rebuilt here from the published files, each of which matches exactly one column of the two tables |
| `glioblastoma_cancer/networks/panda/`, expression | `convertgbm.m` | `motif.txt`, `expression.txt` of each data set | not run (MATLAB) |
| `pancreas_cancer/networks/lioness/`, 150 samples and `Pancreas_cancer_AllSamples.txt` | `pancreas_cancer.r` | `data/lioness_pdac.RData`; `static/data/pancreas_tcga.csv` of the site | 151 of 151 identical |
| `breast_cancer/bonobo/networks/`, miRNA networks | `bonobo/convert_bonobo.py`; `bonobo/rebuildBonoboMirna.py` for single samples | source matrices in `s3://jqlabusers/` | `rebuildBonoboMirna.py test` gives the published files byte for byte |
| OTTER networks of breast, cervix and liver cancer | `otter/createOTTERnetworks.m`, `otter/annotateOTTERnetworks.m`, `otter/annotateLiverNetwork.r` | files of the OTTER publication | not run (MATLAB) |
| `<cancer>/lioness_tcga_<code>/`, the ten TCGA sets of 2024 | none here: built with [tcga-data-nf](https://github.com/QuackenbushLab/tcga-data-nf); `tcgadatanf/cleanfilenames.py` renamed the files and built the sample tables | | |
| `aggnets/`, aggregate TCGA and GTEx networks | none here | | |

`buildcancerpage.py`, `addPhenoVar.r`, `goenrichment.py` and `otter/otteracc.py` build tables of the
cancer pages (samples, clinical variables, enrichment, benchmark accuracy).

### cells/

There is no converter here for the network files (`cells/networks/ccle/`, 1,376 cell lines;
`LCL/`, `iPSC/`, `CM/`, 119 EGRET networks and one PANDA network each; `mirna/`). The scripts
build what the cell line pages show: `processCellinfo.py` and `processEgretInfo.py` the cell line tables, `buildDiffReg.py`
and `buildDiffRegEgret.py` the differential targeting plots, `buildegret_gtex.py` the EGRET sample
table, `generatemirnadragon.py` the DRAGON miRNA network.

### drugs/

| Files in `s3://granddb/drugs/` | Script | Input | Checked |
|---|---|---|---|
| `drugNetwork/PANDA/TFsig/TFtargeting_<sample>.csv`, `genesig/Genetargeting_<sample>.csv`, 173,013 each | `generateSingleSig.py` | `drugNetwork/PANDA/Drugs_TF_Targeting_AllSamples.csv`, `Drugs_Gene_Targeting_AllSamples.csv` | all 173,013 TF files identical; gene files: 44 of 44 samples identical |
| the two targeting tables and `drugExpression/` | none here | | |

`buildDrugDf.py`, `generateDrugStructure.py` and `generateDrugStructureCluereg.py` build the drug
tables and structure pictures of the site.

### Top level

- `fixNetworkLayout.py`, `fixGeneLabels.py`: the repairs of December 2026, each described at its
  top. The scripts above have the same corrections, and the checks above were made against the
  repaired files.
- `createReproScript.m` writes the "reproduce this network" scripts of `<class>/scripts/`.
- `cleanGO.py`, `convertTissueExp.py`: the gene set tables of the enrichment tools and the tissue
  expression and targeting tables.

## Number format of the Python writers

`generateSingleSample.py` and `ColontcgaGEOSamples.py` read a table with pandas and write its
columns back as text, so what they write depends on how pandas reads a number:

| pandas | A 15-digit number of a table comes back |
|---|---|
| before 1.2 (December 2020); 1.2 to 2.x with `float_precision='legacy'` | off by one or two units in the last place for about 3 numbers in 10: `-0.94943` is written as `-0.9494299999999999` |
| 1.2 to 2.x, default | off for a similar share, and numbers under 0.01 lose their last digits (up to 1e-12 of the value) |
| 1.2 to 2.x with `float_precision='round_trip'`; 3.x, whatever the option | unchanged |

- The GTEx sample files of January 2021 and the colon files were written with the first reader.
  With `float_precision='legacy'` under pandas 2.2 the two scripts give them byte for byte (three
  thyroid samples; both colon aggregates and six colon samples).
- An exact reader writes the digits of the table, in files about 3 % (GTEx) to 20 % (colon)
  smaller. The 24 GTEx sample files added in December 2026 are of this kind: `regenSingleSamples.py`
  copied their values from the tables, and `generateSingleSample.py` under pandas 3.1 gives the
  same bytes (three thyroid samples).
- `Artery_Aorta_AllSamples.csv` was put together from its sample files, so it has the digits the
  first reader left in them. With an exact reader `generateSingleSample.py` gives the aorta sample
  files back byte for byte (three samples).

To write new files, use pandas 3, or `float_precision='round_trip'` before it.

`drugs/generateSingleSig.py` writes with the format of its tables (`%.9g`), so its files do not
depend on the version of pandas.

## Scripts that do not run as they are

- `drugs/buildDiffDrugreg.py`: `exprs.tranpose()` and an undefined `zexp`.
- `drugs/buildNtfgene.m`: reads `drugs/drugNetworks/`, which is no longer in the bucket.
- `drugs/buildDrugDf.py`: builds links the site no longer has.
- `cells/processCellinfo.py`, `cells/generatemirnadragon.py`: use functions of another repository.
- `cancer/glioblastoma.r`: its last block needs `clin`, a clinical table that is in none of its
  inputs; it is skipped when `clin` is not there.
- `tissues/buildTissueDf.r`, `cancer/buildcancerpage.py`, `cancer/addPhenoVar.r` and others have
  absolute paths under `/Users/mab8354/granddb/` or `~/Downloads/`.
