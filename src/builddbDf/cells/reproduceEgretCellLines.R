#!/usr/bin/env Rscript
# GRAND database (https://grand.networkmedicine.org): EGRET networks of the cell lines GM12878 and
# K562, and the PANDA network of the same expression data (lymphoblastoid cell lines of GTEx), netZooR.
# Computes one of these networks again from the inputs GRAND serves and compares the result with
# the network GRAND serves.
#
#     Rscript reproduceEgretCellLines.R <network> [folder]
#
#     network     GM12878 or K562 for the EGRET network of that cell line;
#                 PANDA for the network without genotype
#     folder      where the inputs are downloaded to and the network is written (default: egret_files)
#
# Output  EGRET_GM12878.csv, EGRET_K562.csv or PANDA_LCL_GTEx.csv, TFs in rows and genes in columns,
#         as served under https://granddb.s3.us-east-2.amazonaws.com/data/
#
# Needs   netZooR (it loads the panda of pandaR), data.table and dplyr; internet for the inputs
#         (the motif prior is 1.3 GB, the genotype of GM12878 0.5 GB, that of K562 1 GB).
#         The network has 22,936 genes. Memory grows with the square of that number: the script
#         reproduceEgretBanovich.R, which runs the same steps, held 8 GB for 9,394 genes, so count
#         on about 50 GB here, and on a multithreaded BLAS (Accelerate, OpenBLAS, MKL).
#
# Where the recipe comes from. The served networks were computed in October 2020 with pandaR 1.16.0
# on R 3.6.1, by the scripts of the EGRET authors that later became netZooR::runEgret. This file
# repeats those scripts step by step. It does not call netZooR::runEgret, for two reasons:
#   1. runEgret reads one phased genotype column ("0|1"), which fits GM12878; the genotype file of
#      K562 has the count of alternate alleles in a column of its own (up to 5: the cell line is
#      not diploid);
#   2. runEgret names four of the five columns of the QBiC table, so that the column "qbicEffect"
#      (0 or 1) is not the one it uses, and its prior differs from the one of these networks.
# One step is not in the authors' scripts: the motif prior GRAND serves lists most pairs that have a
# motif twice and a few three times, and panda adds repeated rows up. The served networks are those
# of a prior with every pair once, so repeated rows are dropped here.
#
# Checked December 2026: see the README of src/builddbDf, "The BONOBO and EGRET scripts".

suppressPackageStartupMessages({
  library(netZooR)       # loads pandaR, whose panda is used below
  library(data.table)
  library(dplyr)
})
options(timeout = 24 * 3600)   # the default of 60 seconds is too short for the large inputs

args <- commandArgs(trailingOnly = TRUE)
usage <- "usage: Rscript reproduceEgretCellLines.R <GM12878|K562|PANDA> [folder]"
outputs <- c("GM12878" = "EGRET_GM12878.csv", "K562" = "EGRET_K562.csv", "PANDA" = "PANDA_LCL_GTEx.csv")
if (length(args) < 1 || !(args[1] %in% names(outputs))) stop(usage)
network <- args[1]
output <- outputs[[network]]
folder <- if (length(args) > 1) args[2] else "egret_files"
dir.create(folder, showWarnings = FALSE, recursive = TRUE)

grand <- "https://granddb.s3.us-east-2.amazonaws.com/"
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

# ---- inputs of the three networks
expr_df <- read.csv(input(paste0(grand, "cells/expression/LCL_expression.csv")), row.names = 1, check.names = FALSE)
ppi <- read.table(input(paste0(grand, "cells/ppi/EGRET_ppi.txt")), header = FALSE, sep = "\t")
nameGeneMap <- read.table(input(gene_names), header = FALSE)
panda_prior <- fread(input(paste0(grand, "cells/motif/EGRET_motif_prior.txt")), header = FALSE, col.names = c("tf", "gene", "edgeP"))
# Only the genes of the expression table enter the network (panda drops the others), so the rest of
# the prior is left out here to save memory; repeated rows are dropped (see the top of this file).
panda_prior <- as.data.frame(unique(panda_prior[gene %in% rownames(expr_df)]))

# ---- PPI: the interactions between TFs whose own gene is expressed
colnames(nameGeneMap) <- c("gene", "name")
expressedGeneNames <- nameGeneMap$name[which(nameGeneMap$gene %in% rownames(expr_df))]
ppiFiltered <- ppi[((ppi$V1 %in% expressedGeneNames) & (ppi$V2 %in% expressedGeneNames)), ]

if (network == "PANDA") {
  prior <- panda_prior
} else {
  # ---- inputs of the EGRET network of one cell line
  qtl <- read.table(input(paste0(grand, "cells/eqtl/eQTL_in_motif_promotor_adjacent_egene_finalEGRET_v1_06172020.txt")), header = FALSE)
  qbic <- read.table(input(paste0(grand, "cells/qbic/qbic_eQTLS_GM12878_K562_finalEGRET_v1_06302020_allModels_smart1.txt")), header = FALSE)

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

  # count of alternate alleles of the cell line at each variant; what is not a number counts as missing
  if (network == "GM12878") {
    # a VCF file: the lines of its header start with "#"; the tenth column is the phased genotype
    # ("0|1", "1|1", "1|2"), and the count is the sum of its two alleles
    genotype_file <- input(paste0(grand, "cells/genotype/NA12878.vcf"))
    header_lines <- sum(cumprod(startsWith(readLines(genotype_file, n = 10000), "#")))
    vcf <- as.data.frame(fread(genotype_file, header = FALSE, sep = "\t", skip = header_lines, select = c(1, 2, 10),
                               col.names = c("CHROM", "POS", "GENO"), colClasses = list(character = 10)))
    alleles <- tstrsplit(vcf$GENO, "|", fixed = TRUE)
    vcf$alt_allele_count <- if (length(alleles) < 2) NA_real_ else
      suppressWarnings(as.numeric(alleles[[1]]) + as.numeric(alleles[[2]]))
  } else {
    # the VCF file of K562 without its header, with an eleventh column: the count of alternate
    # alleles, taken from the INFO field ("1,2" where the variant has two alternate alleles)
    vcf <- as.data.frame(fread(input(paste0(grand, "cells/genotype/K562_formatted.vcf")), header = FALSE, sep = "\t",
                               select = c(1, 2, 11), col.names = c("CHROM", "POS", "GENO"), colClasses = list(character = 11)))
    vcf$alt_allele_count <- suppressWarnings(as.numeric(vcf$GENO))
  }
  vcf$snp_id <- paste0(vcf$CHROM, "_", vcf$POS)

  # count at each eQTL variant; a variant without genotype, or without a number, counts 0
  qtl$alt_allele_count <- vcf$alt_allele_count[match(qtl$snpID, vcf$snp_id)]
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
  cat(sum(modifier != 0), "edges of the prior are changed for", network, "\n")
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
address <- paste0(grand, "data/", output)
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
