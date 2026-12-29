#!/usr/bin/env Rscript
# GRAND database (https://grand.networkmedicine.org): EGRET and PANDA networks of the cell types of
# Banovich et al. (iPSC, iPSC-CM and LCL of 119 Yoruba individuals), netZooR.
# Computes one of these networks again from the inputs GRAND serves and compares the result with
# the network GRAND serves.
#
#     Rscript reproduceEgretBanovich.R <cell> <individual> [folder]
#
#     cell        iPSC, iPSC-CM or LCL
#     individual  0 for the PANDA network of the cell type;
#                 1 to 119 for the EGRET network of one individual: individual i is column i + 9 of
#                 the genotype table, and the header of that column is its name (1 is NA18486,
#                 84 is NA19226)
#     folder      where the inputs are downloaded to and the network is written (default: egret_files)
#
# Output  PANDA_<iPSC|CM|LCL>_Yoruba.csv or EGRET_<iPSC|CM|LCL>_NA<name>.csv, TFs in rows and genes
#         in columns, as served under https://granddb.s3.us-east-2.amazonaws.com/cells/networks/
#
# Needs   netZooR (it loads the panda of pandaR), data.table and dplyr; internet for the inputs
#         (the motif prior is 1.3 GB; an EGRET network also needs the genotype table, 3.9 GB).
#         On 2026-12-28 the QBiC table of LCL is not among the files GRAND serves, so the EGRET
#         networks of LCL cannot be computed from public files; its PANDA network can.
#         For iPSC (9,394 genes) R held 8 GB and a network took 13 minutes with a multithreaded
#         BLAS (Accelerate, OpenBLAS, MKL); with the BLAS R ships with it takes hours. Memory grows
#         with the square of the number of genes (LCL 10,198, iPSC-CM 18,855).
#
# Where the recipe comes from. The served networks were computed in July 2020 with pandaR 1.16.0
# on R 3.6.1, by the scripts of the EGRET authors that later became netZooR::runEgret. This file
# repeats those scripts step by step. It does not call netZooR::runEgret, for two reasons:
#   1. runEgret reads one phased genotype column ("0|1"); the genotype table of this study has one
#      column of alternate-allele counts per individual;
#   2. runEgret names four of the five columns of the QBiC table, so that the column "qbicEffect"
#      (0 or 1) is not the one it uses, and its prior differs from the one of these networks.
# One step is not in the authors' scripts: the motif prior GRAND serves lists most pairs that have a
# motif twice and a few three times, and panda adds repeated rows up. The served networks are those
# of a prior with every pair once, so repeated rows are dropped here.
#
# Checked December 2026 with R 4.4.2, netZooR 1.13.12 and pandaR 1.19.9: for iPSC this script gives
# the served PANDA network (largest difference 3.9e-13) and the served EGRET network of individual 84,
# NA19226 (4.3e-13). In that run the genotype table held only its rows at the eQTL positions, the
# only rows that are used. Not run: iPSC-CM and LCL, whose scripts by the authors differ from the
# one of iPSC only in the names of the files.

suppressPackageStartupMessages({
  library(netZooR)       # loads pandaR, whose panda is used below
  library(data.table)
  library(dplyr)
})
options(timeout = 24 * 3600)   # the default of 60 seconds is too short for the large inputs

args <- commandArgs(trailingOnly = TRUE)
usage <- "usage: Rscript reproduceEgretBanovich.R <iPSC|iPSC-CM|LCL> <0 for PANDA, 1 to 119 for EGRET> [folder]"
cells <- list("iPSC" = c("iPSC", "iPSC"), "iPSC-CM" = c("iPSCCM", "CM"), "LCL" = c("LCL", "LCL"))
if (length(args) < 2 || !(args[1] %in% names(cells)) || !(args[2] %in% as.character(0:119))) stop(usage)
cell <- args[1]
individual <- as.numeric(args[2])
folder <- if (length(args) > 2) args[3] else "egret_files"
eqtl_label <- cells[[cell]][1]   # as the eQTL tables are named
out_label <- cells[[cell]][2]    # as the served networks are named
dir.create(folder, showWarnings = FALSE, recursive = TRUE)

grand <- "https://granddb.s3.us-east-2.amazonaws.com/cells/"
# the table "gene id, gene name" of the EGRET authors; the public copy is in the test data of netZooR
gene_names <- "https://netzoo.s3.us-east-2.amazonaws.com/netZooR/unittest_datasets/EGRET/toy_map.txt"

# A file of the folder; downloaded first when it is not there yet.
input <- function(address, name = basename(address)) {
  path <- file.path(folder, name)
  if (!file.exists(path)) {
    cat("Downloading", address, "\n")
    part <- paste0(path, ".part")
    status <- tryCatch(download.file(address, part, mode = "wb", quiet = TRUE), error = function(e) 1, warning = function(w) 1)
    if (status != 0) stop("could not download ", address, call. = FALSE)
    file.rename(part, path)
  }
  path
}

# ---- inputs of every network of the cell type
expr_df <- read.csv(input(paste0(grand, "expression/banovich_", cell, "_expression.csv")), row.names = 1, check.names = FALSE)
ppi <- read.table(input(paste0(grand, "ppi/EGRET_ppi.txt")), header = FALSE, sep = "\t")
nameGeneMap <- read.table(input(gene_names), header = FALSE)
panda_prior <- fread(input(paste0(grand, "motif/EGRET_motif_prior.txt")), header = FALSE, col.names = c("tf", "gene", "edgeP"))
# Only the genes of the expression table enter the network (panda drops the others), so the rest of
# the prior is left out here to save memory; repeated rows are dropped (see the top of this file).
panda_prior <- as.data.frame(unique(panda_prior[gene %in% rownames(expr_df)]))

# ---- PPI: the interactions between TFs whose own gene is expressed
colnames(nameGeneMap) <- c("gene", "name")
expressedGeneNames <- nameGeneMap$name[which(nameGeneMap$gene %in% rownames(expr_df))]
ppiFiltered <- ppi[((ppi$V1 %in% expressedGeneNames) & (ppi$V2 %in% expressedGeneNames)), ]

if (individual == 0) {
  prior <- panda_prior
  output <- paste0("PANDA_", out_label, "_Yoruba.csv")
} else {
  # ---- inputs of the EGRET network of one individual
  qtl <- read.table(input(paste0(grand, "eqtl/", eqtl_label, "_eQTL_in_motif_promotor_adjacent_egene_banovich_finalEGRET_v1_06172020.txt")), header = FALSE)
  qbic <- read.table(input(paste0(grand, "qbic/qbic_banovich_", cell, "_allModels_smart1.txt")), header = FALSE)
  vcf <- as.data.frame(fread(input(paste0(grand, "genotype/genotypesYRI.gen.txt")), select = c(1:9, individual + 9)))
  name <- paste0("NA", colnames(vcf)[10])
  output <- paste0("EGRET_", out_label, "_", name, ".csv")

  # eQTLs: TF of the motif the variant is in, gene, position, chromosome, beta
  colnames(qtl) <- c("tf", "gene", "snpPos", "chr", "effect")
  qtl$snpID <- paste0(qtl$chr, "_", qtl$snpPos)

  # QBiC predictions for the eQTL variants: five columns, the last is 1 where the variant changes the binding
  colnames(qbic) <- c("snpID", "tf", "gene", "qbicEffectSize", "qbicEffect")
  maxabs <- function(x) {
    location <- which(abs(x) == max(abs(x)))
    return(x[location])
  }
  qbic_uniq <- distinct(qbic)
  qbic_uniq$catid <- paste0(qbic_uniq$snpID, qbic_uniq$tf, qbic_uniq$gene, qbic_uniq$qbicEffectSize)
  qbic_ag <- aggregate(qbic_uniq$qbicEffectSize, by = list(qbic_uniq$snpID, qbic_uniq$tf, qbic_uniq$gene), FUN = maxabs)
  colnames(qbic_ag) <- c("snpID", "tf", "gene", "qbicEffectSize")
  qbic_ag$catid <- paste0(qbic_ag$snpID, qbic_ag$tf, qbic_ag$gene, qbic_ag$qbicEffectSize)
  qbic_ag$qbicEffect <- qbic_uniq$qbicEffect[match(qbic_ag$catid, qbic_uniq$catid)]

  # alternate-allele count of this individual at each eQTL variant; a variant without genotype counts 0
  colnames(vcf) <- c("CHROM", "POS", "ID", "REF", "ALT", "QUAL", "FILTER", "INFO", "FORMAT", "GENO")
  vcf$snp_id <- paste0(vcf$CHROM, "_", vcf$POS)
  qtl$alt_allele_count <- vcf$GENO[match(qtl$snpID, vcf$snp_id)]
  QTL_tf_gene_pairs <- distinct(qtl[, c(1:7)])
  QTL_tf_gene_pairs$alt_allele_count[is.na(QTL_tf_gene_pairs$alt_allele_count)] <- 0
  QTL_tf_gene_pairs$qtlTF <- paste0(QTL_tf_gene_pairs$tf, QTL_tf_gene_pairs$snpID)

  # modifier of each TF-gene edge: sum over its variants of |eQTL beta| x allele count x QBiC effect (0 or 1)
  qbic_ag$snpTF <- paste0(qbic_ag$tf, qbic_ag$snpID)
  QTL_tf_gene_pairs$qbicEffect <- qbic_ag$qbicEffect[match(QTL_tf_gene_pairs$qtlTF, qbic_ag$snpTF)]
  QTL_tf_gene_pairs$qbicEffect[is.na(QTL_tf_gene_pairs$qbicEffect)] <- 0
  QTL_tf_gene_pairs$modifier <- abs(QTL_tf_gene_pairs$effect) * QTL_tf_gene_pairs$alt_allele_count * QTL_tf_gene_pairs$qbicEffect
  QTL_tf_gene_pairs$edgeID <- paste0(QTL_tf_gene_pairs$tf, QTL_tf_gene_pairs$gene)
  mods <- aggregate(modifier ~ edgeID, data = QTL_tf_gene_pairs, FUN = sum)

  # EGRET prior: the motif prior minus the modifier
  prior <- panda_prior
  modifier <- mods$modifier[match(paste0(prior$tf, prior$gene), mods$edgeID)]
  modifier[is.na(modifier)] <- 0
  prior$edgeP <- prior$edgeP - modifier
  cat(sum(modifier != 0), "edges of the prior are changed for", name, "\n")
}

# ---- PANDA
panda_args <- list(prior, expr = expr_df, ppi = ppiFiltered, progress = TRUE,
                   remove.missing.ppi = TRUE, remove.missing.motif = TRUE, remove.missing.genes = TRUE)
# pandaR 1.19 and later: "legacy" is how pandaR 1.16.0 handles the data; 1.16.0 has no such argument
if ("mode" %in% names(formals(panda))) panda_args$mode <- "legacy"
regnet <- do.call(panda, panda_args)@regNet
write.table(data.frame("ID" = rownames(regnet), regnet, check.names = FALSE), file.path(folder, output),
            row.names = FALSE, sep = ",", quote = FALSE)
cat("Written:", file.path(folder, output), "-", nrow(regnet), "TFs,", ncol(regnet), "genes\n")

# ---- comparison with the network GRAND serves
address <- paste0(grand, "networks/", out_label, "/", output)
served_file <- tryCatch(input(address, paste0("served_", output)), error = function(e) NULL)
if (is.null(served_file)) {
  cat("No served network could be downloaded from", address, "\n")
} else {
  served <- as.data.frame(fread(served_file))
  rownames(served) <- served[[1]]
  served <- as.matrix(served[, -1])
  if (!setequal(rownames(served), rownames(regnet)) || !setequal(colnames(served), colnames(regnet))) {
    cat("The served network has other TFs or genes:", nrow(served), "TFs,", ncol(served), "genes\n")
  } else {
    difference <- abs(served[rownames(regnet), colnames(regnet)] - regnet)
    cat(sprintf("Largest difference with the served network: %.3g (median %.3g); %s\n",
                max(difference), median(difference), address))
  }
}
