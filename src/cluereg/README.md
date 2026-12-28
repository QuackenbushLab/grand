### Introduction
cluereg is a regulatory network version of the [clue.io](https://clue.io) database of drug-induced gene expression of over 20,000 small molecules.
While clue uses the gene expression to compute the connectivity between compounds, clureg infers the regulatory network for each drug using the PANDA algorithm [1] to compute the targeting score for each gene. clureg then computes a similarity metric between a user input and drug regulatory signatures.

### Usage
`python3 lib/enrichCmapReg.py data/sparse_cmapreg.npz data/geneNames.csv data/drugNames.csv data/sampleUp.csv data/sampleDown.csv`

+ sparse_cmapreg.npz: drug differential targeting database

+ geneNames.csv: gene names database

+ drugNames.csv: drug names database

+ sampleUp.csv: list of genes up-regulated, to be replaced with user input

+ sampleDown.csv: list of genes down-regulated, ot be replaced with user input

### Results
The script will output sorted drug results in `results.csv`

#### Scores
The overlap score [2] in `results.csv` is intersect(Input_Genes_Up,Drug_Genes_down) + intersect(Input_Genes_Down,Drug_Genes_Up) - intersect(Input_Genes_Up,Drugs_Genes_Up) - intersect(Input_Genes_Down,Drugs_Genes_Down)

The cosine similarity [3] compares the input vector to all the drugs. It is a signed measures that measures the direction of the vectors rather than their amplitude. In our case, we are interested in measuring the vectors of opposite directions, thus having negative cosine similarity.

### A compound of your own
CLUEreg can score a compound that its database does not hold: on the [web page](https://grand.networkmedicine.org/analysis/) under "Score a compound of your own", or through the [API](https://grand.networkmedicine.org/redoc/) with `own_up` and `own_down`. The compound is compared with the query as the compounds of the database are, and gets an overlap, a cosine, a p-value, a q-value, tau and its rank among them.

`lib/signature.py` makes the profile of a compound from PANDA networks of treated and of control samples:

`python3 lib/signature.py --treated treated_panda.txt --control control_panda.txt --out mycompound`

+ the networks are adjacency matrices (TFs in the rows, genes in the columns) or lists of edges (TF, gene, weight, or TF, gene, motif, weight); several can be given on each side, and their targeting is averaged

+ the targeting of each TF (the sum of the weights of its edges) and of each gene (the sum of the weights of the edges that reach it) is taken on each side, and the difference, treated minus control, is standardised across the TFs and across the genes

+ `mycompound_TF_up.txt`, `mycompound_TF_down.txt`, `mycompound_gene_up.txt`, `mycompound_gene_down.txt`: the names more than 2 standard deviations above the mean, and as far below it; `mycompound_TF_scores.csv` and `mycompound_gene_scores.csv` hold the numbers

The database draws the line at the same place for its own compounds, whose targeting it standardises across compounds. The profile of a disease, to query CLUEreg with, is made the same way from the networks of the disease and of its control.

`data/sparse_randomqueries.npz` and `data/sparse_randomqueriestf.npz` hold the 10,000 random lists behind the p-values (genes and TFs): a compound of your own is tested with the same lists as the compounds of the database. `src/builddbDf/drugs/lincs/nulls.py` writes them.

### Dependencies
Requires scipy, numpy, sklearn, and pandas.

### References
[1] Glass, Kimberly, et al. "Passing messages between biological networks to refine predicted interactions." PloS one 8.5 (2013): e64832.

[2] Zhong, Yifei, et al. "Renoprotective effect of combined inhibition of angiotensin-converting enzyme and histone deacetylase." Journal of the American Society of Nephrology 24.5 (2013): 801-811.

[3] Duan, Qiaonan, et al. "L1000CDS 2: LINCS L1000 characteristic direction signatures search engine." NPJ systems biology and applications 2 (2016): 16015.
