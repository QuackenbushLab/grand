#!/usr/bin/env python3
"""Write GWAS_traits.csv, the GWAS library of the TF enrichment tool: 170 sets of transcription factors (TFs).

    python3 -I src/diseaseEnr/gwasAncestry.py LIBRARY TABLE_S3 TABLE_S4 [--positions FILE]

LIBRARY   TF-disease-data_Fig4_GWAS.csv, the data of Fig. 4C of Lambert et al., Cell, 2018: the traits and, for
          each, the TFs that are the gene nearest to one of its variants.
TABLE_S3  the variants, and TABLE_S4 the traits, of the same publication, as CSV from
          https://humantfs.ccbr.utoronto.ca/download.php

A set of Table S4 is a trait in people of one ancestry (EU, AS, AA; one set, of lupus, holds all of them).
LIBRARY has a row for each set, but the name of the trait alone: 28 of its 136 traits that have TFs came two or
three times, each time with other TFs. This gives every row its ancestry back:

- a trait that has one row has one set;
- the rows of a trait that has several go to the sets whose variants lie next to their TFs: of all the ways
  to share the sets out, the one with the smallest sum of log10(1 + distance) from each TF to the nearest variant;
- two rows with the same TFs cannot be told apart that way, nor in the library. The smaller P-value goes to
  the set with fewer variants.

The 43 sets without a TF are left out: no list of TFs can be enriched in them.

The positions of the TFs (hg19, as in Table S3) come from mygene.info, which is sent the names of the genes;
--positions keeps them in a file, or reads them from it.
"""
import argparse
import bisect
import collections
import csv
import itertools
import json
import math
import os
import sys
import urllib.parse
import urllib.request

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'GWAS_traits.csv')
FAR = 5e7    # the distance of a TF from the variants of a set that has none on its chromosome


def rows(path):
    with open(path, encoding='utf-8-sig', newline='') as handle:
        return list(csv.reader(handle))


def key(trait):
    return trait.replace('_', ' ').strip().lower()


def positions(names, kept):
    """{TF: [(chromosome, start, end), ...]} in hg19."""
    if kept and os.path.exists(kept):
        with open(kept) as handle:
            return json.load(handle)
    form = urllib.parse.urlencode({'q': ','.join(names), 'scopes': 'symbol,alias', 'species': 'human', 'size': 10,
                                   'fields': 'symbol,genomic_pos_hg19'}).encode()
    found = {}
    with urllib.request.urlopen('https://mygene.info/v3/query', data=form, timeout=100) as answer:
        for hit in json.load(answer):
            places = hit.get('genomic_pos_hg19')
            # A gene that has the name itself comes before one that has it as an alias.
            if places and (hit['query'] not in found or hit.get('symbol') == hit['query']):
                places = places if isinstance(places, list) else [places]
                found[hit['query']] = [(str(p['chr']), p['start'], p['end']) for p in places]
    if kept:
        with open(kept, 'w') as handle:
            json.dump(found, handle)
    return found


def distance(places, variants):
    """From a gene to the nearest variant of a set, {chromosome: sorted positions}; 0 when one is inside it."""
    best = FAR
    for chromosome, start, end in places:
        there = variants.get(chromosome, [])
        at = bisect.bisect_left(there, start)
        for position in there[max(at - 1, 0):at + 1]:
            best = min(best, 0 if start <= position <= end else min(abs(position - start), abs(position - end)))
    return best


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('library')
    parser.add_argument('table_s3')
    parser.add_argument('table_s4')
    parser.add_argument('--positions', help='file that keeps the positions of the TFs')
    parser.add_argument('--out', default=OUT)
    args = parser.parse_args()

    library = [(row[0].strip(), float(row[1]), sorted({tf.strip() for tf in row[4].split(',') if tf.strip()}), int(row[3]))
               for row in rows(args.library)[1:]]
    if any(len(tfs) != count for _, _, tfs, count in library):
        sys.exit('The number of TFs of a row is not the one it states.')
    sets, sizes = collections.defaultdict(list), {}
    for trait, ancestry, _, _, variants, _ in rows(args.table_s4)[1:]:
        sets[key(trait)].append(ancestry)
        sizes[key(trait), ancestry] = int(variants)
    of_trait = collections.defaultdict(list)
    for i, row in enumerate(library):
        of_trait[key(row[0])].append(i)
    if {trait: len(them) for trait, them in of_trait.items()} != {trait: len(them) for trait, them in sets.items()}:
        sys.exit('The rows of the library are not the sets of Table S4.')

    repeated = [trait for trait, them in of_trait.items() if len(them) > 1]
    places = positions(sorted({tf for trait in repeated for i in of_trait[trait] for tf in library[i][2]}), args.positions)
    variants = collections.defaultdict(lambda: collections.defaultdict(list))
    table = rows(args.table_s3)
    column = {name: i for i, name in enumerate(table[0])}
    for row in table[1:]:
        chromosome, position = row[column['Pos']].split(':')
        variants[key(row[column['Phenotype']]), row[column['Ancestry']]][chromosome.replace('chr', '')].append(int(position.split('-')[0]))
    for chromosomes in variants.values():
        for there in chromosomes.values():
            there.sort()

    ancestry = {them[0]: sets[trait][0] for trait, them in of_trait.items() if len(them) == 1}
    for trait in repeated:
        them = of_trait[trait]
        # The rows by P-value and the sets by size, the smallest first: what decides between equal sums.
        them = sorted(them, key=lambda i: -library[i][1])
        order = sorted(sets[trait], key=lambda name: sizes[trait, name])
        def far(shared):
            return sum(math.log10(1 + distance(places.get(tf, []), variants[trait, name]))
                       for i, name in zip(them, shared) for tf in library[i][2])
        ancestry.update(zip(them, min(itertools.permutations(order), key=lambda shared: round(far(shared), 6))))

    with open(args.out, 'w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle, lineterminator='\n')
        writer.writerow(('Trait', 'Ancestry', 'Count', 'TFs'))
        kept = [(trait, ancestry[i], count, ','.join(tfs)) for i, (trait, _, tfs, count) in enumerate(library) if count]
        writer.writerows(kept)
    print('%d sets with TFs, of %d traits; %d traits have more than one' % (
        len(kept), len({trait for trait, _, _, _ in kept}), sum(n > 1 for n in collections.Counter(r[0] for r in kept).values())))


if __name__ == '__main__':
    main()
