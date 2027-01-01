# Scripts that build the files GRAND serves

One folder per class of network, as on the site: `tissues/`, `cancer/`, `cells/`, `drugs/`.
The scripts write the network files of the `granddb` bucket and the tables the site's database
is loaded from. The site imports nothing from this folder.

They were written to be run once, by hand, block by block: most have paths of the machine they
ran on, and several upload as they go. Read a script before running it.

## Can every network be built again?

For each family: where its input is, what turns the input into the served files, and whether that
was run again and compared with the served files in December 2026. "Identical" means the same
size and the same S3 ETag (the md5 of the content, or of its parts), or the same bytes after a
download where the ETag could not be recomputed. The tables of the next section give the detail.

| Networks | Input, and where it is | Tool | Run again and compared |
|---|---|---|---|
| GTEx PANDA, 38 tissues | `GTEx_PANDA_tissues.RData`: Zenodo record 838734, same file as `tissues/networks/` of the bucket | R, `tissues/buildTissueDf.r` | all identical |
| GTEx PUMA, 76 networks | `GTEx_PUMA_tissues.RData`: Zenodo record 1313768 only (not in the bucket) | R, `tissues/buildTissueDf.r` | all identical |
| GTEx LIONESS, 29 tissue tables | one `<tissue>.RData` per tissue, the full-precision networks of the study of sex differences across tissues; lab storage, not public | R, `tissues/convertLionessRdata.r` | two tissues (297 samples): identical |
| GTEx LIONESS, 8,279 sample files | the tissue tables | Python, `tissues/generateSingleSample.py` | samples of two tissues identical |
| the 193 GTEx pancreas sample files | `pancreas.RData` of the 4-decimal export of the 38 tissues; lab storage, archived (Glacier Deep Archive, hours to retrieve) | R, `tissues/convertLionessRdata.r`, last block | 193 of 193 identical |
| GTEx BONOBO, 653 thyroid networks | lab storage, 376 of the 653 archived; or the expression, priors and PPI of the bucket | Python, `tissues/convertBonoboThyroid.py`; from the public inputs, `tissues/reproduceBonoboThyroid.py` | one network identical; from the public inputs see "The scripts behind the Code buttons" |
| Lung and lung adenocarcinoma, networks of men and of women: 3,425 PANDA-LIONESS and 16 PANDA, eight sets | what the runs wrote; lab storage, archived (Glacier Deep Archive). Or the expression, priors and PPI of the bucket | Python, `convertLungNetworks.py`; from the public inputs, `reproduceLungNetworks.py` | all of them against the publications' targeting scores; from the public inputs, the 16 PANDA networks and one sample network each: see "The lung networks of men and of women" |
| Colon cancer, PANDA and LIONESS | the two tables of all samples, in the bucket | Python, `cancer/ColontcgaGEOSamples.py` | aggregates and six samples identical |
| Glioblastoma LIONESS, 3 data sets | `data/net_{ggn,tcga1,tcga2}.RData` of the bucket | R, `cancer/glioblastoma.r` | 70 of 70, and six samples of the two TCGA sets, identical |
| Glioblastoma PANDA, 3 networks | motif, PPI and expression of each data set, in the bucket | MATLAB: netZooM 0.1 `panda_run`, then `cancer/convertgbm.m` | in MATLAB R2024b: the three networks come out the same to 10 decimals, the three expression files byte for byte |
| Pancreatic cancer LIONESS, 150 samples | `data/lioness_pdac.RData` of the bucket | R, `cancer/pancreas_cancer.r` | 151 of 151 identical |
| Breast cancer BONOBO miRNA | lab storage; or the expression table of the bucket | Python, `cancer/bonobo/`; from the expression table, `cancer/bonobo/reproduceBonoboBreast.py` | identical; from the expression table see "The scripts behind the Code buttons" |
| OTTER: breast, cervix, liver | motif, PPI and expression of each tissue, in the bucket | MATLAB: netZooM 0.5.2 `otter` (the site said 0.5.1 until migration 0277); the networks served were computed by the authors of OTTER and labelled by `cancer/otter/` | in MATLAB R2024b, netZooM 0.5.2: liver and breast come out the same to rounding; cervix does for 29,732 of its 30,119 genes and does not for the 384 genes without an edge in the prior, 3 genes with a few, and the 56 TFs without a target (over all edges: half of the values within 0.05 %, 63 % within 0.1 %, correlation 0.985) |
| TCGA 2024, ten sets, and their ten aggregates | built with [tcga-data-nf](https://github.com/QuackenbushLab/tcga-data-nf) | not here | no |
| `cancer/aggnets/`, 26 aggregate TCGA networks of April 2021 | the expression of each cancer type (`cancer/aggnets/expression/expression_tcga_<CODE>.txt`) and the motif and PPI of the tissues, in the bucket | R: netZooR 0.9, `panda(motif, exp, ppi, mode="intersection")`; the steps are the notebook [tcga_networks](https://github.com/netZoo/netbooks/blob/main/netbooks/netZooR/tcga_networks.ipynb) | not run again; the 26 networks and the 26 expression files are, by size and ETag, those of the folder of that run (lab storage, not public) |
| CCLE, 1,376 cell lines | expression, motif and PPI, in the bucket (`cells/expression/CCLE_expression_withinSample.csv`, `cells/motif/regMatCont2ProcessedEdges.csv`, `optPANDA/ppi/ppi_complete.txt`) | MATLAB: netZooM `panda_run`, `lioness_run`; the calls are in `cells/scripts/reproduceccleNetwork.m` of the bucket | in MATLAB R2024b, netZooM 0.5.3: the first two cell lines come out the same to 9 decimals |
| EGRET: LCL, iPSC, cardiomyocytes | genotypes, eQTL, QBiC, motif, PPI and expression, in the bucket | R, `cells/reproduceEgretBanovich.R` | for each cell type, the PANDA network and one EGRET network come out the same to 11 decimals |
| EGRET: GM12878, K562 | genotype of each cell line, eQTL, QBiC table, motif, PPI and expression, in the bucket | R, `cells/reproduceEgretCellLines.R` | the steps of the script in Python: both, and the PANDA network of the same expression, come out the same to 11 decimals; see "The scripts behind the Code buttons" |
| DRAGON miRNA of CCLE | `cells/expression/CCLE_miRNA_20181103.gct` and `CCLE_expression.csv` of the bucket; DepMap's `sample_info.csv` (not in the bucket) | Python, `cells/generatemirnadragon.py` with netZooPy 0.11.0 `dragon` | the script wrote the two files served (December 2026) |
| Small molecules: 173,013 samples | GEO GSE92742 and GSE70138, Level 4; two sample tables of 2020, in `drugs/lincs/` of the bucket | Python, `drugs/lincs/` (one step on a GPU) | every step but the GPU one: the expression table, the writer of the two targeting tables and the numbers of the site's tables identical (`infl` could not be checked). The networks: those of three samples, from both data sets, computed again in double precision by `drugs/reproduceDrugNetwork.ipynb`, give the served scores up to the rounding of single precision (correlation 0.999998) |
| CLUEreg, 19,812 compounds | GEO GSE92742, Level 3; priors, in the bucket | Python, `drugs/lincs/` (one step on a GPU) | every step but the GPU one: the six files of the database and the four null tables identical |

Where the tool is MATLAB, it was run in MATLAB R2024b (Update 10) on the published inputs, with
the netZooM release named in the table, and the result was compared with the served file. Nothing
was uploaded. The same functions had first been run in GNU Octave, as a diagnostic, with the same
outcome for the glioblastoma and OTTER networks. A file to be served is written with the tool of
its publication.

The cell line script run in MATLAB was the one written by hand in 2021, which
`cells/scripts/reproduceccleNetwork.m` of the bucket held until December 2026. Two things had to
be done by hand for it:

- Make the folder `data/` before the run. `panda_run` of netZooM 0.5.3 makes it only when
  `exist('data','dir')` is false, and in R2024b that test is true in any folder: MATLAB's own
  `toolbox/stats/pipeline/data` is on the path. Without the folder the run stops when it saves its
  first temporary file.
- The script had PANDA write `ccleAgg.mat` and LIONESS read `data/ccleAgg.mat`: the file had to be
  copied into `data/` between the two calls.

The script the bucket holds now (see "The scripts behind the Code buttons") makes the same two
calls with the same settings and needs neither: it names its folders by their full path, makes
them first, and has LIONESS read the file PANDA wrote.

## Which script writes which files

`Checked` says what was run in December 2026: the script as it is here, on the input named, with
the upload replaced by a comparison with the published object.

### tissues/ (GTEx)

| Files in `s3://granddb/` | Script | Input | Checked |
|---|---|---|---|
| `tissues/networks/<Tissue>.csv`, 38 PANDA networks; `tissues/expression/<Tissue>.csv` | `buildTissueDf.r`, first part | `tissues/networks/GTEx_PANDA_tissues.RData` (Zenodo 838734) | 38 of 38 networks and 38 of 38 expression files identical |
| `tissues/networks/puma/`, 76 PUMA networks; `tissues/expression/puma/`, 38 files; `tissues/motif/tissue_MiRanda_prior.txt`, `tissue_TargetScan_prior.txt` | `buildTissueDf.r`, PUMA part | `GTEx_PUMA_tissues.RData` (Zenodo 1313768; 10,183,081,531 bytes, md5 `30d57c46d247afee102dc2cb2d6a7b01`) | 76 of 76 networks, 38 of 38 expression files and both priors identical |
| `tissues/networks/lioness/<Tissue>_AllSamples.csv`, 29 tables | `convertLionessRdata.r`, first block | one `<tissue>.RData` per tissue (a table `net` of 19,476,492 edges by samples, full precision); lab storage, not public | Small intestine, terminal ileum (104 samples, 37.5 GB) and pancreas (193 samples, 69.0 GB): identical. The other 27 were not run |
| `tissues/networks/lioness/Artery_Aorta_AllSamples.csv` | `rebuildAortaTable.py`, checked by `validateAortaTable.py` | the 247 aorta sample files | the table was lost and was put together again from its sample files in 2026. Three samples: `generateSingleSample.py` gives the sample files back byte for byte (see "Number format" below) |
| `tissues/networks/lioness/singleSample/`, 8,279 sample networks | `generateSingleSample.py`; `regenSingleSamples.py` writes chosen samples only | the table of the tissue | Thyroid, six samples: see "Number format" below |
| the 193 `Pancreas_tissue_sample_*` files of that folder | `convertLionessRdata.r`, last block | `pancreas.RData` of the 4-decimal export of the 38 tissues (12,072,713,061 bytes); lab storage, in Glacier Deep Archive | 193 of 193 identical (28.4 GB), in R 4.4.2. `generateSingleSample.py` would write them from `Pancreas_AllSamples.csv`, another export, whose values differ |
| `tissues/networks/panda_bonobo/`, 653 thyroid networks | `convertBonoboThyroid.py` | `s3://jqlabusers/esaha/LIGER/BONOBO_2023/networks/BonoboPanda_GTEx_thyroid/single_panda/` (376 of the 653 are in deep archive) | one network: identical |
| `tissues/networks/lung_{gtex,lgrc}_panda_lioness*/`: 1,270 sample networks (`.h5`), 6 aggregate networks, the expression tables and, for LGRC, the two priors | `convertLungNetworks.py`, which uses `lionessMatrix.py` | what the runs of the authors wrote (netZooPy 0.9.10, text); lab storage, in Glacier Deep Archive | see "The lung networks of men and of women" below |

`buildTissueDf.r` (rest), `augmentgtexdf.py` and `addcleangtexname.py` build the tissue and sample
tables of the site.

### cancer/

| Files in `s3://granddb/cancer/` | Script | Input | Checked |
|---|---|---|---|
| `colon_cancer/networks/panda/Colon_cancer_{TCGA,GEO}.csv`; `colon_cancer/networks/lioness/Colon_cancer_sample_*.csv`, 445 and 1,193 | `ColontcgaGEOSamples.py` | `Colon_cancer_{TCGA,GEO}_AllSamples.txt`, tab separated; the bucket has them comma separated, `colon_cancer/networks/lioness/Colon_cancer_{TCGA,GEO}_AllSamples.csv` | both aggregates and three samples of each data set, from the columns of the published tables: identical, with the number reader of the time (see below) |
| `glioblastoma_cancer/networks/lioness/GSM*.csv`, 70, and `Gbm_cancer_GGN_AllSamples.txt` | `glioblastoma.r`, `dataset='v'` | `data/net_ggn.RData`; `sampleorder_fullnamesv.txt`, the column names of its table | 70 of 70 samples and the table identical |
| `glioblastoma_cancer/networks/lioness/TCGA-*.csv`, 522 and 431, and `Gbm_cancer_TCGA{1,2}_AllSamples.txt` | `glioblastoma.r`, `dataset='d1'`, `'d2'` | `data/net_tcga1.RData`, `data/net_tcga2.RData`; `sampleorder_fullnamesd1.txt`, `sampleorder_fullnamesd2.txt` | three samples of each, from the columns of the published table: identical. The two lists of names were lost; they are rebuilt here from the published files, each of which matches exactly one column of the two tables |
| `glioblastoma_cancer/networks/panda/gbm_cancer_{TCGA1,TCGA2,ggn}.csv`; the three expression files | `convertgbm.m` labels `AgNet`, the network netZooM 0.1 `panda_run` computes from `glioblastoma_cancer/cancer_glioblastoma_{d1,d2,v}_{motif,ppi,expression}.txt` | those nine files | run in MATLAB R2024b: netZooM 0.1 `panda_run` on those files, then `convertgbm.m`, gives the three published networks, rows and columns in the same order, largest difference 1.6e-11 over the 6,955,650 (TCGA1, TCGA2) and 6,785,350 (GGN) edges, and the three expression files byte for byte. `AgNet` itself is stored nowhere. (GNU Octave, same functions: largest difference 1.1e-13) |
| `pancreas_cancer/networks/lioness/`, 150 samples and `Pancreas_cancer_AllSamples.txt` | `pancreas_cancer.r` | `data/lioness_pdac.RData`; `static/data/pancreas_tcga.csv` of the site | 151 of 151 identical |
| `breast_cancer/bonobo/networks/`, miRNA networks | `bonobo/convert_bonobo.py`; `bonobo/rebuildBonoboMirna.py` for single samples | source matrices in `s3://jqlabusers/` | `rebuildBonoboMirna.py test` gives the published files byte for byte |
| `lung_cancer/lung_adenocarcinoma_{tcga,gse68465,gis031}_panda_lioness*/`: 2,155 sample networks (`.h5`), 10 aggregate networks, the expression tables and, for GSE68465 and GIS031, the priors | `convertLungNetworks.py`, which uses `lionessMatrix.py` | what the runs of the authors wrote (netZooPy 0.9.10, text); lab storage, in Glacier Deep Archive | see "The lung networks of men and of women" below |
| `{breast,cervix,liver}_cancer/cancer_<tissue>_otter_{network,motif,ppi}.csv`, `cancer_<tissue>_expression_tcga.csv` | the networks were computed by the authors of OTTER. `otter/annotateOTTERnetworks.m` (the breast network; motif, PPI and expression of the three) and `otter/annotateLiverNetwork.r` (the liver and cervix networks) put the names on their files, in January 2021. | the authors' files of the tumour samples (`otter<tissue>Tumor.csv`, `motif_prior_matrix_<tissue>Tumor_otter.txt`, `PPI_matrix_<tissue>Tumor_otter.txt`, `tcga_<tissue>Tumor_TPM_withHeader_otter.txt`, the two lists of names): lab storage, not public. For cervix the served network, motif, PPI and expression are those files value for value (compared in December 2026). The supplementary data of the publication (`s3://netzoo/supData/otter/`, public) are another version: for liver 27,081 genes and 424 samples, against 27,386 and 374 here, with the same PPI | the labelling scripts were not run (no input). The networks were computed again in MATLAB R2024b: `otter` of netZooM 0.5.2 with its default parameters, on the published motif (transposed to TFs by genes), the published PPI and `corrcoef` of the published expression, gives the served networks of liver and breast: the same 982 TFs without any edge, and every other value within 1e-6 of the served one (17,937,830 and 20,373,775 values; largest absolute difference 7e-18 and 1.4e-17). For cervix it gives the same 982 empty rows and, for half of the other values, the served value within 0.05 % (12,392,252 of 19,727,945 within 0.1 %; correlation 0.985 over all edges), but not the rows of the TFs that have no target in the prior and get their edges through the PPI (BBX, SOX30, ATOH8, TCFL5, CIC, NAIF1 and others): the served weights of those six are 14 to 62 times larger, and follow neither the rows of their PPI partners nor the expression (looked at in GNU Octave, whose cervix network is the MATLAB one to rounding, largest relative difference 6e-9; single precision gives the same). The same holds for the 384 genes that have no edge in the prior (and 3 that have 3, 15 and 22): their served values are 10 to 40 times larger than `otter` gives, and those of a gene are the larger the weaker the gene's co-expression with the other genes (looked at in Python). The other 29,732 genes come out as served: the served values are those of the 60th and last step of `otter` (median relative difference 2.6e-4). The authors' folders hold no script and no log of the run, so how the served cervix network was computed, beyond that, is not known. `otter` of release 0.5.1, which the site named until migration 0277, gives another network (tried on liver) |
| `<cancer>/lioness_tcga_<code>/`, the ten TCGA sets of 2024, and `aggnets/networks/panda_tcga_<code>.csv` | none here: built with [tcga-data-nf](https://github.com/QuackenbushLab/tcga-data-nf); `tcgadatanf/cleanfilenames.py` renamed the files and built the sample tables | | |
| `aggnets/networks/panda_<CODE>.csv`, 26 aggregate TCGA networks of April 2021, and `aggnets/expression/expression_tcga_<CODE>.txt` | none here: written by the run itself (netZooR 0.9 `panda`, `write.csv` of the network), see the notebook [tcga_networks](https://github.com/netZoo/netbooks/blob/main/netbooks/netZooR/tcga_networks.ipynb) | GDC counts of September 2018, normalized with qsmooth; `tissues/motif/tissues_motif.txt` and `tissues/ppi/tissues_ppi.txt` | files identical to those of the folder of the run (size and ETag, 26 and 26) |

`buildcancerpage.py`, `addPhenoVar.r`, `goenrichment.py` and `otter/otteracc.py` build tables of the
cancer pages (samples, clinical variables, enrichment, benchmark accuracy).

### cells/

Of the network files, only the DRAGON miRNA network is written by a script here (`generatemirnadragon.py`):

| Files in `s3://granddb/cells/networks/` | How they were made | Input |
|---|---|---|
| `ccle/ACH-*.csv`, 1,376 cell lines | netZooM `panda_run` and `lioness_run` in MATLAB, with the settings of `cells/scripts/reproduceccleNetwork.m` in the bucket. `lioness_run` names each file after its sample (`ascii_out = 2` writes `<cell line>.csv`). Run again in MATLAB R2024b with netZooM 0.5.3 for the first two cell lines (ACH-001113, ACH-001289): 1,132 TFs by 18,560 genes, names equal, largest difference 3.7e-10 | `cells/expression/CCLE_expression_withinSample.csv`, `cells/motif/regMatCont2ProcessedEdges.csv`, `optPANDA/ppi/ppi_complete.txt` |
| `LCL/`, `iPSC/`, `CM/`: 119 EGRET networks and one PANDA network each | netZooR EGRET, by the authors of the method | `cells/genotype/`, `cells/eqtl/`, `cells/qbic/`, `cells/motif/EGRET_motif_prior.txt`, `cells/ppi/EGRET_ppi.txt`, `cells/expression/` |
| `mirna/dragon_mirna_CCLE.csv` | `generatemirnadragon.py`, which also writes `cells/expression/merged_gene_mirna.csv` (the expression of the genes and miRNAs of the network, read by the network page) | `cells/expression/CCLE_miRNA_20181103.gct`, `cells/expression/CCLE_expression.csv`, DepMap's `sample_info.csv` |

The table of the CCLE map (`data/finalMatEdges.csv` on the server, read by `grandapp/cclemap.py`) is
not written by a script of this folder. It comes from the map's own repository
(`src/dragonNet/dragonNet.py` there, with netZooPy `dragon`), last run in December 2026 with
netZooPy 0.11.0.

The scripts build what the cell line pages show: `processCellinfo.py` and `processEgretInfo.py` the
cell line tables, `buildDiffReg.py` and `buildDiffRegEgret.py` the differential targeting plots,
`buildegret_gtex.py` the EGRET sample table.

### drugs/

`reproduceDrugNetwork.ipynb` computes the network of one drug sample from the motif, PPI and
expression files of its page. The Code button of the drug pages opens it.

`lincs/` holds the code that computed the drug files now served, cut down to the steps that write
files; "drugs/lincs/" below lists them in the order they run.

| Files | Script | Input | Checked |
|---|---|---|---|
| `s3://granddb/drugs/drugExpression/Drugs_Gene_Expression_AllSamples.csv`, 173,013 signatures | `lincs/level5.py`; joined by `lincs/build_lioness.py`; written by `lincs/finish_lioness.py csv` | Level 4 matrices of GEO GSE92742 and GSE70138; the two sample tables `*_inst_info*_DRH_aug.txt` | identical (25.7 GB): the 173,013 signatures value for value |
| `s3://granddb/drugs/drugNetwork/PANDA/Drugs_TF_Targeting_AllSamples.csv`, `Drugs_Gene_Targeting_AllSamples.csv` | `lincs/prep2020.py`, `lincs/build_lioness.py` (GPU), `lincs/finish_lioness.py assemble`, `csv` | the signatures; `optPANDA/motifs/Hugo_motifCellLine.txt`, `drugs/drugs_ppi.txt` of the bucket | the GPU step was not run again. `finish_lioness.py csv`, on the arrays read back from the two published tables, gives them byte for byte (1.3 and 24.6 GB) |
| `drugNetwork/PANDA/TFsig/TFtargeting_<sample>.csv`, `genesig/Genetargeting_<sample>.csv`, 173,013 each | `generateSingleSig.py` | the two targeting tables | all 173,013 TF files identical; gene files: 44 of 44 samples identical |
| per-sample and per-drug numbers of the site's drug tables (`grandapp/migrations/data/0265_*.csv.gz`) | `lincs/finish_lioness.py tables` | the targeting arrays and the signatures; the site's two drug tables | from the published targeting tables and the signatures: `cleannames`, `difftar`, `difftargenes`, `diffexp` and `diffexpgenes` identical for the 173,013 samples, the per-drug file byte for byte. `infl` not checked: the distance to the aggregate network it is ranked from is stored nowhere |
| CLUEreg's database, `src/cluereg/data/`: `sparse_cmapreg.npz`, `sparse_cmapregtf.npz`, `drugNames.csv`, `drugNamesAug.csv`, `geneNames.csv`, `tfNames.csv` | `lincs/stage1_prepare.py`, `lincs/build_cluereg.py` (GPU), `lincs/finish_cluereg.py` | Level 3 matrix, `inst_info` and `pert_info` of GEO GSE92742; `tissues/motif/tissues_motif.txt` of the bucket; `ppi2015_freeze.txt`; `geneIDS_Ensembl_bioDBnet.txt` | the GPU step was not run again. `stage1_prepare.py` gives the 19,812 compounds of the build, in its order, each with the same profiles; `finish_cluereg.py`, on the scores the build kept, gives the six files byte for byte |
| CLUEreg's null tables, `data/resDf{TF,Gene}{,Tau}.csv` on the server | `lincs/nulls.py`; `src/cluereg/lib/index_null_tables.py` indexes them | the database; `hgnc_complete_set.txt` | the four tables identical (SHA-256 of the files) |
| the 10,000 random queries of those tables, `src/cluereg/data/sparse_randomqueries.npz` (genes) and `sparse_randomqueriestf.npz` (TFs), which the site scores a visitor's own compound against | `lincs/nulls.py`, alone with `queries` as its last word | the names of the database; `hgnc_complete_set.txt` | the two files identical; the cosines of these queries with the compounds give `resDfTF.csv` and `resDfGene.csv` byte for byte |
| `static/molcluereg/`, structure pictures | `generateDrugStructureCluereg.py` | `drugNamesAug.csv` | not run |

`buildDrugDf.py` and `generateDrugStructure.py` build the drug tables and the structure pictures
of the drug pages. The sample names of the site (`cleannames`) are `drug_` followed by the
signature id with `-`, `.` and `:` replaced by `_`.

### Top level

- `fixNetworkLayout.py`, `fixGeneLabels.py`: the repairs of December 2026, each described at its
  top. The scripts above have the same corrections, and the checks above were made against the
  repaired files.
- `createReproScript.py` writes the "reproduce this network" scripts of `<class>/scripts/` from the site's tables and
  `reproduceGrandNetwork.m`, the body of every such script: see "The scripts behind the Code buttons".
- `convertLungNetworks.py`, `lionessMatrix.py`, `reproduceLungNetworks.py`, `lungSiteTables.py`,
  `lungTargetingTables.py`: the lung networks of men and of women, see below.
- `cleanGO.py`, `convertTissueExp.py`: the gene set tables of the enrichment tools and the tissue
  expression and targeting tables.
- `publicationChart.py` writes `static/js/publicationNetworks.csv`, the data of the chart on the help
  page: the networks of the site by publication, counted from the three landing tables of the site's
  database (an aggregate network once, sample-specific networks once per sample). Run it after
  networks are added, or with `--check` to see whether the chart still agrees with the database. An
  entry whose reference fits none of its publications stops it. On the database of December 2026:
  22,144 networks in 15 publications.
- `aggregateSizes.py` writes `grandapp/aggregatesizes.json`, the size of each aggregate network for the
  search page and `/api/v1/networks/`, asked from the bucket without a download. Run it when an
  aggregate network is added or replaced. A new table of samples with networks also needs a line in
  `SINGLE_SAMPLE` of `grandapp/networks.py`, which says how its networks were made; a test asks for it.

## The scripts behind the Code buttons

The Code button of an entry leads to what computes its network from the inputs the entry names.

| Entries | The Code button leads to |
|---|---|
| computed with netZooM: 143 tissue entries, 13 cancer entries, the 33 CCLE entries | a MATLAB script of the bucket, `<class>/scripts/reproduce*.m`, written by `createReproScript.py` |
| Thyroid BONOBO-PANDA (GTEx) | `tissues/reproduceBonoboThyroid.py` |
| Breast cancer BONOBO (GSE19783) | `cancer/bonobo/reproduceBonoboBreast.py` |
| Lung and Lung adenocarcinoma, networks of men and of women (24 entries) | `reproduceLungNetworks.py` |
| EGRET and PANDA of iPSC, iPSC-CM and LCL (six entries) | `cells/reproduceEgretBanovich.R` |
| EGRET of GM12878 and K562 (two entries) | `cells/reproduceEgretCellLines.R` |
| small molecules (all the drug pages) | `drugs/reproduceDrugNetwork.ipynb`, a notebook: the network of one drug sample from the motif, PPI and expression files of the page |
| TCGA 2024 (20 entries); the netZooR entries of TCGA and of pancreatic cancer; DRAGON | a workflow of [tcga-data-nf](https://github.com/QuackenbushLab/tcga-data-nf) or a notebook of [netbooks](https://github.com/netZoo/netbooks). Not checked here. |

The five scripts of this folder are linked by the address of a commit (migrations 0279, 0284 and 0285), so
that an address keeps the script as it was checked. Each downloads its inputs by plain https, computes the
network, and prints the largest difference with the served network. What was checked is at the top
of each.

### The MATLAB scripts

`createReproScript.py` writes them from the entries of the site's database: 143 for the tissues, 13
for the cancers, one for the 33 cell line entries, and `drugs/scripts/reproducedrug1Network.m`,
which the drug page pointed at until December 2026 and which now only says where the drug code is.
A script is one file: a function that names its entry (release, tool, addresses of the inputs and
of the served network), then `reproduceGrandNetwork.m`, the same in all. Run by its name in MATLAB,
it downloads the release of netZooM from GitHub and the inputs from the bucket (plain https: no AWS
account, no git), writes the inputs the way that release reads them, runs the tool, and prints the
largest difference with the served network. For an entry of sample networks it computes the
samples asked for (all by default: one PANDA run each) and compares each with its served file.
A script of GTEx sample networks also names the expression files of the 37 other tissues (see
"The GTEx sample networks" below).

    python3 src/builddbDf/createReproScript.py --out scripts      # write the 158 scripts
    python3 src/builddbDf/createReproScript.py --check scripts    # do they still agree with the database?

It stops on an entry whose script is in the bucket and whose release and tool it has no recipe for,
on one whose precision is not double,
on a sample that is served somewhere else than the script would look, on entries that share a
script without naming the same files, and on GTEx sample networks when the tissue page does not
name the 38 expression files of their run. The recipes, and whether each gives the served network:

| Entries | What the script runs | Does it give the served network? |
|---|---|---|
| GTEx PANDA, 38 tissues (netZooM 0.1) | `panda_run.m` | Kidney cortex, the script in MATLAB: yes, to the 5 digits the served file keeps (largest difference 0.0005) |
| GTEx PANDA-LIONESS, 29 tissues (0.1) | `panda_run.m` on the 9,435 samples of the 38 tissues together, then `lioness_run.m`: one PANDA run for each sample, on all the others | Terminal ileum, first sample, the script in MATLAB: yes (6.7e-10) |
| GTEx PUMA, 76 networks (0.3) | `RunPUMA.m` with the prior of the entry, every regulator of that prior given as a microRNA, no PPI | Kidney cortex, miRanda, the script in MATLAB: yes, to the 5 digits of the served file (0.0005). TargetScan: the same, in Python |
| Colon cancer PANDA, TCGA and GEO (0.1) | `panda_run.m`; for GEO on 2^x - 1 of the served expression (see "The colon cancer GEO expression" below) | GEO, the script in MATLAB: yes, to the 6 decimals of the served file (5e-07). TCGA: the same, in Python |
| Colon cancer PANDA-LIONESS, TCGA and GEO (0.1) | `panda_run.m` on the samples of the data set, then `lioness_run.m`: one PANDA run for each sample; for GEO on 2^x - 1 of the served expression | GEO, first sample, the script in MATLAB: yes, to the 5 digits of the served file (0.0005). TCGA, first sample: the same, in Python |
| Glioblastoma PANDA, 3 networks (0.1) | `panda_run.m` | yes, the three, in MATLAB (1.6e-11); GGN with the script itself |
| Glioblastoma PANDA-LIONESS, 3 data sets (0.1) | as for colon cancer | TCGA, first data set, first sample, in Python: yes, to the 5 digits of the served file (0.0005); the two others not checked |
| OTTER: breast, cervix, liver (0.5.2) | `otter.m` on the motif, the PPI and the correlation matrix of the expression | the three scripts in MATLAB: liver and breast yes, to rounding (1e-17); cervix for 29,732 of its 30,119 genes (said at the top of its script) |
| CCLE, 33 entries with one script (0.5.3) | `panda_run.m`, then `lioness_run.m` | the first cell line, the script in MATLAB: yes (3.6e-10) |

How to read the last column. "The script in MATLAB": in December 2026 the script was taken from the
bucket, as a visitor gets it, and run from end to end in MATLAB R2024b: download of the release and
of the inputs, the run, the comparison with the served network. Ten scripts were run that way, at
least one for each recipe. Only `lastSample` was changed, to 1, in the scripts of sample networks,
which would otherwise compute every sample. "In Python": computed at full size by code that follows
the functions of the release line by line; that is a diagnostic, and nothing it wrote is served.

The two steps no MATLAB run went through were tried in GNU Octave on inputs cut down to 2,000 genes:
a sample without a served network is reported and skipped, and a gene that had been given one value
is reported and left out.

Known gaps, which the scripts report when they meet them: 27 samples of the Lung expression table
and the cell line `ACH-001316` have no served network.

**The GTEx sample networks.** They were computed in one LIONESS run over all the GTEx samples, not
tissue by tissue. The publication says so (Lopes-Ramos et al. 2020, STAR Methods: one aggregate
network for the complete data set of 9,435 samples, then one PANDA network without each sample);
`panda_config.m` and `lioness_config.m` of netZooM 0.1 name one expression file; and the notebook
that then sorted the networks by tissue reads them as `lioness.1.mat` to `lioness.9435.mat` (lab
storage, not public). The tissue page serves that expression table cut by
tissue, as the expression files of its 38 PANDA entries: the 38 files hold the same 30,243 genes in
the same order and 9,435 samples in all. A script of sample networks therefore reads the 38 files,
puts the samples of its own tissue first, and has every PANDA run go over all the samples.
Computed within its tissue alone, the network of a sample is another one: for the first sample of
the terminal ileum, its correlation with the served network is 0.69; computed over all the samples,
it is the served network (6.7e-10).

In the served networks of female donors, the 56 genes of the Y chromosome hold one value for all
regulators: the smallest edge weight of a Y gene in the table of the tissue, written over these
36,064 edges after the run, as the publication describes. No run gives that value back, so the scripts
leave out of the comparison every gene that holds one value for all regulators in the served
network, and say how many. For a sample of a female donor (terminal ileum, GTEX-1122O-1326-SM-5H11F), the
56 genes are left out and the rest has a correlation of 0.999997 with the served network, in Python
and in single precision, as for a sample of a male donor computed that way.

**The colon cancer GEO expression.** The served table, `cancer_colon_expression_geo.txt`, is
log2(x + 1) of the table the GEO networks were computed from. Computed from the served table as it
is, the network of all samples has a correlation of 0.99996 with the served one (largest difference
0.56) and the network of the first sample 0.998 (largest difference 10); computed from 2^x - 1,
both come out to the rounding of the served files. The files of the study show the two tables (lab
storage, not public): its data object holds the microarray values after the correction of the
batches, which run from 1.3 to 15.6, and their log2(x + 1), which runs from 1.2 to 4.1; the
expression file of the folder of the LIONESS run, the one GRAND serves, is the second, and the
networks are those of the first. The two scripts of the GEO entries therefore take the log back
before the run (`expScale` of `reproduceGrandNetwork.m`), and say so at their top. The served
expression file was left as it is. The TCGA table needs no such step. In Octave, on the GEO files
cut down to 1,200 genes and 30 samples: 2e-13 for the network of all samples and 6e-13 for two
samples with the step, 0.11 without it.

### The BONOBO and EGRET scripts

| Script | How the networks were made | Checked against a served network |
|---|---|---|
| `cancer/bonobo/reproduceBonoboBreast.py` | netZooPy 0.10.0, `Bonobo.run_bonobo` with its defaults (single precision, delta estimated for each sample); the served file is the block of the 384 miRNAs by the 19,504 genes | sample GSM496794, computed on blocks of genes: 1e-16. Not run at full size (20 GB) |
| `tissues/reproduceBonoboThyroid.py` | the class `Ligress` of the branch that brought BONOBO to netZooPy (August 2023): BONOBO with delta estimated from the data, then PANDA on the BONOBO matrix with the prior of the donor's sex. Release 0.10.0 has the functions and not the class, so the script chains them | sample GTEX-111CU-0226-SM-5GZXC, same functions in single precision and blocks of rows: 2.6e-05 (the served network is in double precision). The script equals the class on a cut-down problem (1e-14). Not run at full size (64 GB) |
| `cells/reproduceEgretBanovich.R` | the R scripts of the EGRET authors (July 2020, pandaR 1.16.0), repeated step by step with the `panda` that netZooR loads | the script itself at full size: iPSC, the PANDA network 3.9e-13 and the EGRET network of NA19226 4.3e-13; LCL, the PANDA network 5.0e-13 and the EGRET network of NA18486 6.0e-13; iPSC-CM, the PANDA network 1.6e-12 and the EGRET network of NA18486 1.6e-12 |
| `cells/reproduceEgretCellLines.R` | the R scripts of the EGRET authors for the two cell lines (October 2020, pandaR 1.16.0): the same steps, with the count of alternate alleles read from the genotype file of the cell line (GM12878: the sum of the two alleles of the phased genotype; K562: a column of its own, up to 5) | GM12878, K562 and the PANDA network of the same expression (`data/PANDA_LCL_GTEx.csv`) at full size (687 TFs by 22,936 genes), the same steps in Python: 1.8e-12, 1.9e-12 and 1.3e-12. The script equals those steps on a cut-down problem (462 genes, the three networks it computes: 2e-14) and reads the two genotype files to the same counts at the 4,678 eQTL variants. The script itself not run at full size (about 50 GB) |

All four compute from the files GRAND serves; the EGRET scripts also need the table of gene names
of the EGRET authors, whose public copy is in the test data of netZooR.

Three things found while checking:

- `netZooR::runEgret` of release 1.8.1 and earlier computes another prior than the one of the EGRET
  networks GRAND serves and of the publication (netZooR pull request 447 corrects it). It names four
  of the five columns of the QBiC table, so `qbicEffect`, the 0/1 column, is not the one it uses: R's
  partial matching of `$qbicEffect` gives the effect size instead. On the toy data of the package the
  prior of an edge goes from 1 to 1.47 where the authors' scripts give 0.35. It also expects one
  phased genotype column.
- `cells/motif/EGRET_motif_prior.txt` lists most pairs that have a motif twice and 7,682 of the
  iPSC pairs three times; `panda` adds repeated rows up. The served networks are those of every
  pair counted once (with the rows added up, the largest difference is 1.6).
- The EGRET entry of LCL linked the QBiC table of GM12878 and K562. Its own table,
  `cells/qbic/qbic_banovich_LCL_allModels_smart1.txt`, is in the bucket since 2026-12-29, and the
  entry links it (migration 0280).

### Precision

The Precision column of the pages (`precision` of an entry, S or D) is the precision the tool was run
with, and the code behind the Code button computes in it:

| Entries | Precision | Set by |
|---|---|---|
| the MATLAB scripts (netZooM) | D | `reproduceGrandNetwork.m`; `createReproScript.py` stops on an entry that says S |
| EGRET and the PANDA networks beside it, the TCGA and pancreas networks of netZooR | D | R has no other |
| DRAGON (netZooPy) | D | numpy's default |
| BONOBO: thyroid, breast cancer (netZooPy 0.10.0) | S | its default, `precision='single'`. It is that of the expression table: what is computed from it is in double precision, and so are the numbers of the files |
| Lung networks of men and of women (netZooPy 0.9.10) | S | `precision`, single unless told otherwise (`--precision double`) |
| TCGA 2024 (netZooPy 0.9.13) | S | `--precision single` in the settings of tcga-data-nf |
| small molecules | S | `precision = 'float32'` in the first cell of the notebook |

## The lung networks of men and of women

Two publications computed the networks of men and those of women apart: Saha et al. 2024 (Biology of
Sex Differences) and Saha et al. 2025 (npj Aging). GRAND serves them in eight sets, three on the Lung
page and five on the Lung adenocarcinoma page: `python src/builddbDf/convertLungNetworks.py sets`
lists them. GTEx, TCGA and GSE68465 were run twice, and the month of the run is in the names of the
files; the first runs are those of the survival analysis of the second publication.

**The runs.** netZooPy 0.9.10, `Panda` with `modeProcess='intersection'` and alpha 0.1 on all the samples
of one sex, then `Lioness` for each of them, in single precision on a GPU. All were given GRAND's
`tissues/ppi/ppi_Gencode_p5.txt`. GTEx and TCGA were given GRAND's `tissues/motif/MotifPriorGencode_p5.txt`
(men) and `MotifPriorGencode_p5_female_PARonX.txt` (women, 0 for the genes and the regulators of the Y
chromosome): the prior written in their aggregate networks is that of these files, pair for pair. The
other sets name their genes by symbol and were given a version of these priors with symbols that was not
kept; the `_motif.tsv` files of the bucket were read back from their aggregate networks. The women of
GIS031 were run with the prior of the men.

**The conversion.** `convertLungNetworks.py` gives the bare matrix of a sample its names and writes it as
pandas' HDF5, in single precision, as it was computed: no number is changed. Before a file is written,
the targeting scores of the network (the sum of each gene's edges) must be those the publication's table
has for that sample. They are for all 3,425 (largest difference 0.005, in tables made from rounded
numbers; 5e-11 for the sets whose table was made from the full numbers), and each file was read back.

**Estimates of the first gene are not reliable.** In this mode netZooPy up to 0.9.10 writes what it was given for the
genes it leaves out (those missing from the prior or from the expression) over the first gene of the
network: TSPAN6 (ENSG00000000003) in GTEx and TCGA, A1BG-AS1 in LGRC, A1CF in GSE68465, A1BG in GIS031. It
has edges of nearly every regulator in its prior and is the most targeted gene of each of the 16
aggregate networks. Release 0.9.11 (November 2022) no longer does it but stops with an
error on such inputs; 0.9.15 (May 2023) is the first that runs. The networks are served as they were
published, and their pages say it, with a link to the
[note on this bug](https://netzoo.github.io/#changes-that-may-affect-results). The other
networks of GRAND computed with netZooPy are of later releases.

**Computed again from the public inputs.** `reproduceLungNetworks.py`, run from end to end in December
2026 with the release, in single precision, for the 16 aggregate networks and for one sample network of
each: the largest difference with the served network and the correlation. The edges of the aggregate
networks run from about -10 to 25, those of the sample networks from about -900 to 460.

| Set | Men: all samples | Men: one sample | Women: all samples | Women: one sample |
|---|---|---|---|---|
| `gtex_2023_08` | 0.0021 (r 1.0000000) | GTEX-1QP29-1226-SM-E6CQ1: 0.12 (r 0.9999980) | 0.0024 (r 1.0000000) | GTEX-POMQ-0526-SM-3GADD: 0.11 (r 0.9999996) |
| `gtex_2023_02` | 0.0022 (r 1.0000000) | GTEX-1QP2A-1226-SM-EVR3I: 0.11 (r 0.9999967) | 0.0024 (r 1.0000000) | GTEX-Q2AG-1026-SM-33HBW: 0.12 (r 0.9999951) |
| `lgrc` | 0.00042 (r 1.0000000) | GSM1150167: 0.015 (r 1.0000000) | 0.00075 (r 1.0000000) | GSM1150405: 0.0091 (r 0.9999999) |
| `tcga_2023_08` | 0.0019 (r 1.0000000) | ae918f29-8e24-4e88-94f7-805b781d507b: 0.15 (r 0.9999996) | 0.0021 (r 1.0000000) | bc2362c6-f123-49d9-a916-49ba7f37a06f: 0.24 (r 1.0000000) |
| `tcga_2023_02` | 0.0019 (r 1.0000000) | ae1a34a7-e41e-445e-9ca4-f03a52b3d042: 0.079 (r 0.9999994) | 0.0021 (r 1.0000000) | b6466d8a-6cd3-4c90-b1fc-72ebdd93ae47: 0.19 (r 0.9999993) |
| `gse68465_2023_08` | 0.00041 (r 1.0000000) | GSM1672609: 0.036 (r 0.9999997) | 0.00042 (r 1.0000000) | GSM1672534: 0.029 (r 0.9999997) |
| `gse68465_2023_01` | 0.0005 (r 1.0000000) | GSM1672609: 0.04 (r 0.9999997) | 0.00044 (r 1.0000000) | GSM1672534: 0.031 (r 0.9999997) |
| `gis031` | 0.56 (r 0.9999986) | A264: 42 (r 0.9961915) | 1.2 (r 0.9999979) | A282: 114 (r 0.9860302) |

In GIS031, 127 genes of the men and 151 of the women have one expression value in all the samples. Their
correlations are rounding noise, and so are part of their edges: they differ by up to 1.2,
or 114 in the network of one sample, where LIONESS multiplies them by the number of samples. The edges of
all the other genes agree to 0.0025, or 0.21. The pages of this set say to leave these genes out.

**The tables of the site.** `lungSiteTables.py` writes the two files migration 0284 loads: the samples,
with what their sources publish about them (GTEx's open table, recount3, GEO, cBioPortal; nothing of the
protected data of GTEx), and the 24 entries of the two pages.

**The targeting tables of the Downloads page.** `lungTargetingTables.py` writes eight of the files in
`data/` from the tables the authors made of their networks (lab storage): GTEx, TCGA and GSE68465 of
August 2023 and TCGA of February 2023, men and women. The scores are left as they are. The first gene is
left out, and 23 genes of GSE68465 (from C1QA to C1orf68, in the order of the networks) get their own
scores: in the table they had each other's names. Compared with the networks of the bucket, gene by gene:
5e-11, and 0.0005 for TCGA of February 2023, whose sums leave out the regulator ALX1. The four files of
GTEx and TCGA with `lioness_indegree` in their names were replaced on 31 December 2026; until then they
were those of an earlier run (598 samples of GTEx, the same 513 of TCGA). The tables of GSE47460, of GIS031
and of GSE68465 of January 2023 are the authors' files.

## drugs/lincs/

The drug files were first computed in MATLAB (2019 and 2020). These scripts follow that code step
by step: `panda2019.py` is a line-by-line port of the PANDA functions it used, `panda_fast.py`
the same computation with its passes fused for a GPU, `lioness2020.py` the per-sample run. Paths
are those of the machine they ran on: inputs in `/data/geo`, `/data/in`, `/data/in2020`,
intermediate files in `/data/work`, results in `/data/out`.

CLUEreg's compound database (GEO GSE92742, Level 3):

| Step | Reads | Writes |
|---|---|---|
| `stage1_prepare.py` | `geneIDS_Ensembl_bioDBnet.txt` (Entrez to Ensembl, 12,328 genes); `tissues_motif.txt`; `ppi2015_freeze.txt`; `GSE92742_Broad_LINCS_inst_info.txt` | 12,282 genes, 644 TFs, the two normalised priors, 19,812 compounds and the profiles of each |
| `build_cluereg.py --out /data/out/cluereg` (GPU; `--shard k --nshards n` to split) | `GSE92742_Broad_LINCS_Level3_INF_mlr12k_n1319138x12328.gctx` | per compound: PANDA on its own profiles, then the sum of each TF's and each gene's edges |
| `finish_cluereg.py <dir>` | the scores; `GSE92742_Broad_LINCS_pert_info.txt` | the six files of `src/cluereg/data/`, and the scores before the z-score |
| `nulls.py <dir> hgnc_complete_set.txt` | the six files | the four null tables (10,000 random queries with a fixed seed; each compound against all compounds) and the random queries themselves, `sparse_randomqueries.npz` and `sparse_randomqueriestf.npz`; with `queries` as a third word, only those two |

The 173,013 drug samples (GEO GSE92742 and GSE70138, Level 4):

| Step | Reads | Writes |
|---|---|---|
| `level5.py GSE92742`, `level5.py GSE70138` | the Level 4 matrix; `<inst_info>_DRH_aug.txt`, the profiles kept for the compounds of the Drug Repurposing Hub and the signature each belongs to | one signature per treatment: its replicates combined by a weighted Stouffer score |
| `prep2020.py` | `Hugo_motifCellLine.txt`, `drugs_ppi.txt`, `GSE92742_Broad_LINCS_gene_info.txt` | priors for 652 TFs and 12,328 genes |
| `build_lioness.py` (GPU; `--shard k --nshards n`) | the signatures and the priors | per sample: TF targeting, gene targeting, distance to the aggregate network |
| `finish_lioness.py assemble`, `tables`, `csv` | the parts; for `tables`, the site's two drug tables exported as CSV | the arrays; the numbers of the site's tables; the three tables of all samples |
| `../generateSingleSig.py` | the two targeting tables | the per-sample files |

Inputs that GEO does not have are in `s3://granddb/drugs/lincs/`: the two `_DRH_aug.txt` tables
(written in 2020 by the MATLAB code, from GEO's `sig_info` and `inst_info` and the lists of the
Drug Repurposing Hub), `geneIDS_Ensembl_bioDBnet.txt` and `ppi2015_freeze.txt` (1,521,132 bytes;
`drugs/drugs_ppi.txt`, the prior of the drug samples, is another file).

The two GPU steps use CuPy (`numpy==2.4.6`, `cupy-cuda12x==14.3.0`); the others run on any machine
with numpy, pandas, scipy and h5py. `level5.py` converts the ranks of the replicates to double
precision itself: SciPy 1.18 ranks single-precision input in single precision, which changes the
last digits of 44 % of the signature values; with double-precision ranks the published table
comes out byte for byte (tried with two sets of BLAS kernels).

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

`drugs/generateSingleSig.py` and `drugs/lincs/finish_lioness.py` write with a fixed format
(`%.9g`), so their files do not depend on the version of pandas.

## Scripts that do not run as they are

- `drugs/buildDrugDf.py`: builds links the site no longer has.
- `cells/processCellinfo.py`: uses functions of another repository.
- `cancer/glioblastoma.r`: its last block needs `clin`, a clinical table that is in none of its
  inputs; it is skipped when `clin` is not there.
- `cancer/otter/`: the three scripts read files under `~/Downloads/`; the files are in the lab
  storage, not public.
- `tissues/buildTissueDf.r`, `cancer/buildcancerpage.py`, `cancer/addPhenoVar.r` and others have
  absolute paths under `/Users/mab8354/granddb/` or `~/Downloads/`.

## Versions

A file in the bucket is never written over. A network, a motif prior or a PPI that is made again is a new file: it keeps
the name of the first one and goes into a folder named by the day it was made, and the first one stays where it is:

    cells/motif/regMatCont2ProcessedEdges.csv
    cells/motif/2027-01-15/regMatCont2ProcessedEdges.csv

The pages have one entry for each of them, with the last version. A click on the version opens its history, which says in
one line what changed with each version.

- A prior: add its record to `grandapp/priors.py`, with the next version and the name of the first file. The page of
  versions (`/priors/`), the pop-ups of the pages and the API (`ppiVersion`, `motifVersion`) read it there; a prior
  without a record says nothing.
- A network: a migration gives its entry the address of the new file, the motif and the PPI it was made from, the next
  `version`, its `versionDate` and its `versionChange`: what changed, and whether the motif and the PPI did ("Corrected 31 of
  the 10,701 gene names. Same motif and PPI."). The version before it becomes the first item of the `history` of the
  entry, with its `version`, its `date`, its `change` and the address of its file (`network`).
- A file of the Downloads page: change its address and its version in the table of the page, and add the month and what
  changed to the `{% history %}` of the cell, as for the files that have one.

`python manage.py check_versions` compares the records with the bucket: a prior by its ETag, an aggregate network by its
date. It only reads.

## Naming a new file

The files already in the bucket keep the names they have: the pages, the API, these scripts and
people's own downloads point at them. A file added from now on is named by this rule.

- Lower case, words joined by underscores, no abbreviation (`glioblastoma`, not `gbm`).
- Four parts, always in this order: what the file is about (the tissue, the cancer, the cell
  line), the source of the data, the tool, and what the file holds:
  `<subject>_<source>_<tool>_<content>`.
- The content is `network`, `motif`, `ppi` or `expression`. A file that belongs to no one tool,
  such as the expression of a data set, leaves the tool out.
- The ending says how the file is written: `.csv` for values separated by commas, `.tsv` for
  values separated by tabs (not `.txt`).
- When two files would get the same name, what tells them apart goes after the tool: the prior
  (`puma_targetscan`), the release (`panda_netzoopy_0_9_13`), the sample (written as its source
  writes it).

For example:

    glioblastoma_tcga_panda_network.csv
    glioblastoma_tcga_panda_motif.tsv
    glioblastoma_tcga_panda_ppi.tsv
    glioblastoma_tcga_expression.csv

The site says what a file is with a label of the same four parts in the same order, whatever the
file is named: "Glioblastoma cancer · TCGA · PANDA · network (CSV)". `grandapp/filelabels.py`
builds the labels from the entries of the database; they are the hover text of the download links
of the network pages and the `label` of the API. The descriptions of the Downloads page are
written by hand in the same order.
