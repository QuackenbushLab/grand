"""Tests of the lung networks built separately for men and for women (lungsets.py) that need neither
the databases nor the networks: the names of their files, their sample and aggregate pages, their
sections of the Lung tissue page and of the Lung adenocarcinoma page, and what the database says of them.

    python manage.py test grandapp
"""
import contextlib
import csv
import gzip
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
from html.parser import HTMLParser
from unittest import mock

import numpy as np
import pandas as pd
from django.conf import settings
from django.template import Context, Template
from django.template.loader import render_to_string
from django.test import SimpleTestCase

from . import lungsets, models, netcache, networks, phenotypes, views

BUG_NOTE = 'https://netzoo.github.io/#changes-that-may-affect-results'


class Samples:
    """The table of the samples of the lung networks, as much of it as the pages ask."""
    def __init__(self, samples):
        self.samples = list(samples)

    def filter(self, **asked):
        asked.pop('expcol__gte', None)
        return Samples(sample for sample in self.samples if all(getattr(sample, field) == value for field, value in asked.items()))

    def order_by(self, *fields):
        return Samples(sorted(self.samples, key=lambda sample: tuple(getattr(sample, field) for field in fields)))

    def values_list(self, field, flat=True):
        return [getattr(sample, field) for sample in self.samples]

    def count(self):
        return len(self.samples)

    def get(self, **asked):
        found = self.filter(**asked).samples
        if len(found) != 1:
            raise models.Lungsample.DoesNotExist()
        return found[0]

    def __iter__(self):
        return iter(self.samples)


class Sections(HTMLParser):
    """Where each section of a landing page sits: the id of the element that holds it."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.open, self.holders = [], []

    def handle_starttag(self, tag, attrs):
        if tag == 'div':
            given = dict(attrs)
            if 'accordion-item' in (given.get('class') or '').split():
                self.holders.append(self.open[-1] if self.open else None)
            self.open.append(given.get('id') or '')

    def handle_endtag(self, tag):
        if tag == 'div' and self.open:
            self.open.pop()


class LungSets(SimpleTestCase):
    """The lung networks built separately for men and for women: their files, their pages and what
    the database says of them."""
    data = os.path.join(os.path.dirname(__file__), 'migrations', 'data')

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.scripts = {}
        for name in ('convertLungNetworks', 'lungSiteTables', 'lungTargetingTables', 'reproduceLungNetworks'):
            spec = importlib.util.spec_from_file_location(name, os.path.join(settings.BASE_DIR, 'src', 'builddbDf', name + '.py'))
            cls.scripts[name] = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.scripts[name])

    def sample(self, setname, sample, sex, expcol, **more):
        entry = lungsets.BY_KEY[setname]
        fields = dict(setname=setname, sample=sample, subject='TCGA-05-4244-01A-01R-1107-07', sex=sex, age='70', sampletype=entry['type'],
                      smoking='-', stage='Stage IV', expcol=expcol, link=lungsets.BUCKET + lungsets.sampleKey(entry, sample), size='104.5 MB',
                      cleanname=lungsets.cleanName(entry, sample))
        fields.update(more)
        return models.Lungsample(**fields)

    def table(self):
        samples = [self.sample('tcga_2023_02', '0037c575-d78c', 'MALE', 0), self.sample('tcga_2023_02', '01d60c62-854d', 'MALE', 1),
                   self.sample('tcga_2023_02', '008159f2-5247', 'FEMALE', 2, sampletype='Normal tissue next to the tumor'),
                   self.sample('gtex_2023_02', 'GTEX-V1D1-0826-SM-3P5ZA.2', 'FEMALE', 0, subject='GTEX-V1D1', age='50-59', stage='-')]
        return mock.patch.object(models.Lungsample, 'objects', Samples(samples))

    def test_the_site_looks_for_the_files_under_the_names_the_conversion_gives_them(self):
        script, again = self.scripts['convertLungNetworks'], self.scripts['reproduceLungNetworks']
        self.assertEqual(sorted(script.SETS), sorted(lungsets.BY_KEY))
        self.assertEqual((sorted(again.SETS), again.GRAND), (sorted(lungsets.BY_KEY), lungsets.BUCKET))
        for entry in lungsets.SETS:
            key, made = entry['key'], script.SETS[entry['key']]
            self.assertEqual(made['folder'], entry['folder'])
            self.assertEqual(made['page'], lungsets.BACK[entry['page']])
            for sex in lungsets.SEXES:
                self.assertEqual(lungsets.aggregateKey(entry, sex), made['folder'] + script.aggregateFile(key, sex, 'network', 'csv'))
                self.assertEqual(lungsets.motifKey(entry, sex), made['prior'][sex] if made['prior'] else made['folder'] + script.aggregateFile(key, sex, 'motif', 'tsv'))
                self.assertEqual(lungsets.aggregateKey(entry, sex), again.key_of(key, 'panda', sex, 'network.csv'))
                self.assertEqual(lungsets.motifKey(entry, sex), again.prior_of(key, sex))
            self.assertEqual(lungsets.expressionKey(entry), made['folder'] + script.expressionFile(key))
            self.assertEqual(lungsets.sampleKey(entry, 'GSM1672281'), made['folder'] + script.sampleFile(key, 'GSM1672281'))
            self.assertEqual((lungsets.expressionKey(entry), lungsets.sampleKey(entry, 'GSM1672281')),
                             (again.key_of(key, '', 'expression.csv'), again.key_of(key, 'panda_lioness', 'GSM1672281_network.h5')))
        self.assertEqual((lungsets.PRIOR, lungsets.PPI), (script.PRIOR, script.PPI))
        self.assertEqual((lungsets.PRIOR, lungsets.PPI), (again.PRIOR, again.PPI))
        self.assertEqual(lungsets.sampleKey(lungsets.BY_KEY['gtex_2023_08'], 'GTEX-111CU-0326-SM-5GZXO'),
                         'tissues/networks/lung_gtex_panda_lioness_2023_08/lung_gtex_panda_lioness_2023_08_GTEX-111CU-0326-SM-5GZXO_network.h5')
        self.assertEqual(lungsets.aggregateKey(lungsets.BY_KEY['gis031'], 'female'),
                         'cancer/lung_cancer/lung_adenocarcinoma_gis031_panda_lioness/lung_adenocarcinoma_gis031_panda_female_network.csv')
        self.assertEqual(lungsets.expressionKey(lungsets.BY_KEY['lgrc']), 'tissues/networks/lung_lgrc_panda_lioness/lung_lgrc_expression.csv')
        # the runs by Ensembl id were given prior files GRAND already served, one for each sex; the others have their own
        self.assertEqual([lungsets.motifKey(lungsets.BY_KEY[key], sex) for key, sex in (('gtex_2023_02', 'male'), ('tcga_2023_08', 'female'), ('gse68465_2023_01', 'female'))],
                         ['tissues/motif/MotifPriorGencode_p5.txt', 'tissues/motif/MotifPriorGencode_p5_female_PARonX.txt',
                          'cancer/lung_cancer/lung_adenocarcinoma_gse68465_panda_lioness_2023_01/lung_adenocarcinoma_gse68465_panda_2023_01_female_motif.tsv'])

    def test_a_sample_is_served_without_the_number_of_its_sequencing_run_unless_it_has_several(self):
        names = self.scripts['convertLungNetworks'].sampleNames
        self.assertEqual(names(['GTEX-111CU-0326-SM-5GZXO.1', 'GTEX-V1D1-0826-SM-3P5ZA.1', 'GTEX-V1D1-0826-SM-3P5ZA.2', 'GSM1672281']),
                         {'GTEX-111CU-0326-SM-5GZXO.1': 'GTEX-111CU-0326-SM-5GZXO', 'GTEX-V1D1-0826-SM-3P5ZA.1': 'GTEX-V1D1-0826-SM-3P5ZA.1',
                          'GTEX-V1D1-0826-SM-3P5ZA.2': 'GTEX-V1D1-0826-SM-3P5ZA.2', 'GSM1672281': 'GSM1672281'})
        self.assertEqual(lungsets.cleanName(lungsets.BY_KEY['gtex_2023_02'], 'GTEX-V1D1-0826-SM-3P5ZA.2'), 'lungnet_gtex_2023_02_GTEX_V1D1_0826_SM_3P5ZA_2')

    def test_the_page_of_a_sample_draws_from_the_files_of_its_set_and_of_its_sex(self):
        folder = 'cancer/lung_cancer/lung_adenocarcinoma_tcga_panda_lioness_2023_02/'
        with self.table():
            slug = 'lungnet_tcga_2023_02_008159f2_5247'
            where = views.mapObjectkey(slug)
            self.assertEqual(where[:5], (folder + 'lung_adenocarcinoma_tcga_panda_lioness_2023_02_008159f2-5247_network.h5', 'Single sample', 'Cancer',
                                         'Transcription factor', 'cancers/LUAD_cancer'))
            self.assertEqual(where[5:13], ('Normal tissue next to the tumor', 'FEMALE', '70', 'TCGA-05-4244-01A-01R-1107-07',
                                           'Tissue', 'Donor sex', 'Donor age', 'TCGA barcode'))
            self.assertEqual(views.motifKey(slug, where), 'tissues/motif/MotifPriorGencode_p5_female_PARonX.txt')
            self.assertEqual(views.motifKey('lungnet_tcga_2023_02_0037c575_d78c', views.mapObjectkey('lungnet_tcga_2023_02_0037c575_d78c')),
                             'tissues/motif/MotifPriorGencode_p5.txt')
            # the expression table of the set, and in it the columns of the men and those of the women
            table = views.mapObjectkey(slug, modality='expression')
            self.assertEqual(table[0], folder + 'lung_adenocarcinoma_tcga_2023_02_expression.csv')
            self.assertEqual((list(table[13]), list(table[14])), ([0, 1], [2]))
            with mock.patch.object(views, 'expressionMeans', return_value='means') as means:
                self.assertEqual(views.pageExpression(slug), 'means')
            self.assertEqual((means.call_args[0][0], list(means.call_args[0][1])), (table[0], [2]))
            page = views._networkPage(slug, where)
            self.assertNotIn('disabled', page['netform'].fields['edgetargeting'].widget.attrs)
            self.assertEqual((page['ssagg'], page['backpage'], page['attr14'], page['attr4']),
                             ('Single sample', 'cancers/LUAD_cancer', 'TCGA barcode', 'TCGA-05-4244-01A-01R-1107-07'))
            self.assertEqual(page['firstgene'], 'TSPAN6 (ENSG00000000003)')
            # a sample sequenced several times has the page of each of its networks
            again = views.mapObjectkey('lungnet_gtex_2023_02_GTEX_V1D1_0826_SM_3P5ZA_2')
            self.assertEqual(again[0], 'tissues/networks/lung_gtex_panda_lioness_2023_02/lung_gtex_panda_lioness_2023_02_GTEX-V1D1-0826-SM-3P5ZA.2_network.h5')
            self.assertEqual((again[2], again[4], again[7], again[12]), ('Tissues', 'tissues/Lung_tissue', '50-59', 'Donor'))

    def test_the_page_of_an_aggregate_network_of_one_sex(self):
        folder = 'cancer/lung_cancer/lung_adenocarcinoma_tcga_panda_lioness_2023_02/'
        with self.table():
            where = views.mapObjectkey('lungnet_tcga_2023_02_male')
            self.assertEqual(where[:5], (folder + 'lung_adenocarcinoma_tcga_panda_2023_02_male_network.csv', 'Aggregate', 'Cancer',
                                         'Transcription factor', 'cancers/LUAD_cancer'))
            self.assertEqual(where[5:9], ('Lung adenocarcinoma', 'MALE', 'TCGA', 2))
            self.assertEqual(views.motifKey('lungnet_tcga_2023_02_male', where), 'tissues/motif/MotifPriorGencode_p5.txt')
            women = views.mapObjectkey('lungnet_lgrc_female')
            self.assertEqual(views.motifKey('lungnet_lgrc_female', women), 'tissues/networks/lung_lgrc_panda_lioness/lung_lgrc_panda_female_motif.tsv')
            with mock.patch.object(views, 'expressionMeans', return_value='means') as means:
                views.pageExpression('lungnet_tcga_2023_02_male')
            self.assertEqual((means.call_args[0][0], list(means.call_args[0][1])), (folder + 'lung_adenocarcinoma_tcga_2023_02_expression.csv', [0, 1]))

    def test_a_network_page_says_which_gene_is_not_reliable(self):
        with self.table():
            for slug, gene in (('lungnet_tcga_2023_02_male', 'TSPAN6 (ENSG00000000003)'), ('lungnet_lgrc_female', 'A1BG-AS1'),
                               ('lungnet_gse68465_2023_08_male', 'A1CF'), ('lungnet_gis031_female', 'A1BG')):
                page = render_to_string('networksagg.html', views._networkPage(slug, views.mapObjectkey(slug)))
                self.assertIn('Estimates of %s in this network are not reliable: see the <a href="%s"' % (gene, BUG_NOTE), page)
                self.assertEqual('the genes whose expression is the same in all samples' in page, 'gis031' in slug)
        # the page of any other network says nothing of the kind
        self.assertIsNone(lungsets.ofPage('Liver_tissue'))
        self.assertNotIn('not reliable', render_to_string('networksagg.html', dict(slug='Liver_tissue', firstgene='')))
        self.assertTrue(all(entry['firstgene'] and entry['priors'] for entry in lungsets.SETS))

    def test_an_address_of_no_network_is_a_missing_page(self):
        with self.table():
            for slug in ('lungnet_', 'lungnet_tcga', 'lungnet_tcga_2023_02_', 'lungnet_tcga_2023_02_ffffffff', 'lungnet_tcga_2023_08_0037c575_d78c',
                         'lungnet_gis031_both'):
                with self.assertRaises(views.Http404, msg=slug):
                    views.mapObjectkey(slug)

    def test_the_mean_expression_of_a_table_that_leaves_values_out(self):
        table = pd.DataFrame({'W1': [1.0, np.nan, 3.0], 'W2': [3.0, np.nan, 5.0]}, index=['ENSG1', 'ENSGY', 'ENSG3'])
        kept = {}
        with mock.patch.object(views, 'bucketOf', return_value=(mock.Mock(), 'granddb')), mock.patch.object(netcache, 'version', return_value='v1'), \
             mock.patch.object(netcache, 'readMeans', return_value=None), mock.patch.object(views, 'fetchNetwork', return_value=table), \
             mock.patch.object(netcache, 'writeMeans', side_effect=lambda key, part, version, rows, mean: kept.update(rows=rows, mean=mean)):
            rows, mean = views.expressionMeans('tissues/networks/lung_lgrc_panda_lioness/lung_lgrc_expression.csv', [0, 1])
        self.assertEqual(rows.to_dict(), {'ENSG1': 2.0, 'ENSGY': 0.0, 'ENSG3': 4.0})
        self.assertEqual(mean, 3.0)
        self.assertEqual((kept['rows'].to_dict(), kept['mean']), (rows.to_dict(), 3.0))

    def test_a_page_lists_its_sets_and_a_column_only_where_a_set_has_something_in_it(self):
        with self.table():
            shown = lungsets.shown('LUAD_cancer')
            self.assertEqual([entry['key'] for entry in shown], ['tcga_2023_08', 'tcga_2023_02', 'gse68465_2023_08', 'gse68465_2023_01', 'gis031'])
            first = shown[1]
            self.assertEqual((first['count'], first['subjects'], first['types'], first['smoking'], first['stage']), (3, True, True, False, True))
            self.assertEqual([sample.sample for sample in first['samples']], ['008159f2-5247', '0037c575-d78c', '01d60c62-854d'])
            self.assertEqual([entry['key'] for entry in lungsets.shown('Lung_tissue')], ['gtex_2023_08', 'gtex_2023_02', 'lgrc'])
            self.assertEqual(lungsets.shown('Liver_tissue'), [])
            with open(os.path.join(os.path.dirname(__file__), 'templates', 'lungsets.html')) as handle:
                page = Template(handle.read()).render(Context({'lungsets': shown}))
        self.assertIn('id="cardtcga_2023_02"', page)
        self.assertIn('<a href="https://doi.org/10.1038/s41514-025-00247-8"', page)
        self.assertIn('It is the one run with the normal tissue next to the tumors.', page)
        self.assertEqual([page.count('Estimates of %s in these networks are not reliable: see the <a href="%s"' % (gene, BUG_NOTE)) for gene in ('TSPAN6 (ENSG00000000003)', 'A1CF', 'A1BG')], [2, 2, 1])
        self.assertEqual(page.count('the genes whose expression is the same in all samples (127 in the men, 151 in the women)'), 1)
        self.assertEqual((page.count('each with the regulation prior of their sex'), page.count('both with the regulation prior of the men')), (4, 1))
        link = lungsets.BUCKET + 'cancer/lung_cancer/lung_adenocarcinoma_tcga_panda_lioness_2023_02/lung_adenocarcinoma_tcga_panda_lioness_2023_02_008159f2-5247_network.h5'
        self.assertIn('<a href="%s" title="008159f2-5247 · network (HDF5)"' % link, page)
        self.assertIn('<a href="/networks/aggregate/lungnet_tcga_2023_02_008159f2_5247/"', page)
        self.assertIn('<td>Normal tissue next to the tumor</td>', page)
        self.assertNotIn('Smoking', page)
        self.assertEqual(page.count('<table id="lungtable_'), 5)
        self.assertEqual(Template('{% include "lungsets.html" %}').render(Context({'lungsets': []})).strip(), '')

    def test_the_sets_are_sections_of_their_own_on_every_kind_of_page(self):
        # a section left open by the one before it would be shown only inside that one
        shown = [dict(lungsets.BY_KEY['tcga_2023_08'], count=0, samples=[])]
        pages = [('cancerlanding.html', dict(tool=tool, slug=slug, geo=geo)) for tool, slug, geo in (
                     ('lioness', 'COAD', 'yes'), ('lioness', 'GBM', 'yes'), ('lioness', 'PAAD', 'no'), ('otter', 'LIHC', 'no'),
                     ('otter', 'BRCA', 'yes'), ('panda', 'ACC', 'no'), ('lionessh5', 'LUAD', 'no'))]
        pages += [('tissueslanding.html', dict(slug=slug, name=name)) for slug, name in (('Lung_tissue', 'yes'), ('Thyroid_tissue', 'yes'), ('Liver_tissue', 'no'))]
        for template, context in pages:
            holders = []
            for sets in ([], shown):
                sections = Sections()
                sections.feed(render_to_string(template, dict(context, lungsets=sets)))
                holders.append(sections.holders)
            without, including = holders
            self.assertEqual(including.count('accordionExample'), without.count('accordionExample') + 1, (template, context))
            self.assertEqual(len(including), len(without) + 1, (template, context))
            self.assertNotIn(None, including)
            self.assertGreaterEqual(without.count('accordionExample'), 2, (template, context))

    def test_the_entries_of_a_set_as_the_script_of_the_site_tables_writes_them(self):
        script = self.scripts['lungSiteTables']
        self.assertEqual(script.megabytes(109246546), '104.2 MB')
        self.assertEqual([script.said(value) for value in ('', '--', 'Unknown', 'NA', None, 'Stage IA', ' 61 ')], ['-'] * 5 + ['Stage IA', '61'])
        found = {entry['key']: [dict(set=entry['key'], sex=sex, sample='S%d' % number, regulators='997', genes='27189')
                                for number, sex in enumerate(['male', 'male', 'female'])] for entry in lungsets.SETS}
        pages = script.entries(found, '0123456789' * 4)
        with self.assertRaisesRegex(ValueError, 'full name'):
            script.entries(found, '0123456')
        self.assertEqual((len(pages['tissues']), len(pages['cancers'])), (9, 15))
        for table, rows in (('Tissuelanding', pages['tissues']), ('Cancerlanding', pages['cancers'])):
            fields = {field.name for field in getattr(models, table)._meta.get_fields()}
            for row in rows:
                self.assertLessEqual(set(row), fields)
                self.assertTrue(all(len(str(value)) <= 200 for value in row.values()), row)
        both, men, women = pages['tissues'][:3]
        self.assertEqual((both['tool'], both['subset'], both['run'], both['samples'], both['network'], both['cardtissue'], both['awsname']),
                         ('PANDA-LIONESS', 'by sex', 'August 2023', 3, '#cardgtex_2023_08', '#cardgtex_2023_08', 'lungnet_gtex_2023_08'))
        self.assertEqual((both['motifDesc'], both['motifDesc2'], both['refs'], both['refs2'], both['refs3']),
                         ('Motif male', 'Motif female', 'https://doi.org/10.1186/s13293-024-00634-y', 'https://doi.org/10.1038/s41514-025-00247-8', 'Saha et al. (2024)'))
        self.assertEqual((men['tool'], men['subset'], men['samples'], men['awsname'], men['motif2'], women['samples']),
                         ('PANDA', 'male', 2, 'lungnet_gtex_2023_08_male', '-', 1))
        self.assertEqual(men['network'], lungsets.BUCKET + 'tissues/networks/lung_gtex_panda_lioness_2023_08/lung_gtex_panda_2023_08_male_network.csv')
        for row in (both, men, women):
            self.assertEqual(row['ppi'], lungsets.BUCKET + 'tissues/ppi/ppi_Gencode_p5.txt')
            self.assertEqual(row['script'], 'https://github.com/QuackenbushLab/grand/blob/' + '0123456789' * 4 + '/src/builddbDf/reproduceLungNetworks.py')
        first = pages['cancers'][3]              # the first run of TCGA: the publication of the second study alone
        self.assertEqual((first['cancer'], first['tcgacode'], first['dataset'], first['run'], first['refs'], first['refs2'], first['refs3'], first['cancerLink']),
                         ('Lung adenocarcinoma', 'LUAD', 'TCGA', 'February 2023', 'https://doi.org/10.1038/s41514-025-00247-8', 'Saha et al. (2025)', '#', '#cardtcga_2023_02'))
        self.assertEqual(pages['cancers'][4]['cancerLink'], '/networks/aggregate/lungnet_tcga_2023_02_male/')
        # the chart of the help page gives the entries of each run to its publication
        chart = importlib.util.spec_from_file_location('publicationChart', os.path.join(settings.BASE_DIR, 'src', 'builddbDf', 'publicationChart.py'))
        counted = importlib.util.module_from_spec(chart)
        chart.loader.exec_module(counted)
        labels = [counted.PUBLICATIONS[index][1] for row in (both, men) for index in counted.owners('tissue', row)]
        self.assertEqual(labels, ['Saha et al (Lung)', 'Saha et al (Lung)'])
        self.assertEqual([counted.PUBLICATIONS[index][1] for index in counted.owners('cancer', first)], ['Saha et al (Lung, aging)'])
        self.assertEqual((counted.networks_of(both), counted.networks_of(men)), (3, 1))

    def test_gtex_gives_the_age_of_a_donor_as_a_bracket_and_says_nothing_of_smoking(self):
        script = self.scripts['lungSiteTables']
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, 'GTEx_Analysis_v8_Annotations_SubjectPhenotypesDS.txt'), 'w') as handle:
                handle.write('SUBJID\tSEX\tAGE\tDTHHRDY\nGTEX-1117F\t2\t60-69\t4\nGTEX-111CU\t1\t50-59\t0\n')
            of = script.gtex(folder)
            self.assertEqual(of('GTEX-111CU-0326-SM-5GZXO.1'), ('GTEX-111CU', 'MALE', '50-59', 'Healthy lung', '-', '-'))
            self.assertEqual(of('GTEX-1117F-0426-SM-5EGHI.1')[:3], ('GTEX-1117F', 'FEMALE', '60-69'))

    def test_a_network_is_known_by_its_scores_in_the_table_of_its_publication(self):
        script = self.scripts['convertLungNetworks']
        matrix = script.lionessMatrix
        tfs, genes = ['ALX1', 'AR', 'TP53'], ['A1BG', 'C1QA', 'C1orf105', 'None']
        values = np.array([[9.0, 1.0, 2.0, 3.0], [0.5, 0.25, -1.0, 4.0], [1.0, 2.0, 3.0, 0.5]])
        whole, rest = values.sum(axis=0), values[1:, 1:].sum(axis=0)
        with tempfile.TemporaryDirectory() as folder:
            def table(samples, rows):
                path = os.path.join(folder, 'table.txt')
                with open(path, 'w') as handle:
                    handle.write(' '.join('"%s"' % sample for sample in samples) + '\n')
                    handle.writelines('"%s" %s\n' % (gene, ' '.join('NA' if number is None else repr(float(number)) for number in numbers)) for gene, numbers in rows)
                return matrix.read_table(path)
            def written(sample):
                path = os.path.join(folder, 'lioness.%s.txt' % sample)
                np.savetxt(path, values, fmt='%.18e')
                return path
            out = os.path.join(folder, 'made.h5')
            # the sum over every regulator; a GTEx sample is named without the number of its sequencing run
            full = table(['GTEX-1122O-0126-SM-5GICA', 'GTEX-OTHER'], [(gene, (whole[i], whole[i] + 1)) for i, gene in enumerate(genes)][::-1])
            self.assertEqual((full[1], full[2].shape), (genes[::-1], (4, 2)))          # a gene called None keeps its name
            scores, left_out = script.expected('gtex_2023_08', full, 'GTEX-1122O-0126-SM-5GICA.1', genes)
            self.assertEqual(([list(one) for one in scores], left_out), ([list(whole)], 0))
            report = matrix.convert(written('GTEX-1122O-0126-SM-5GICA.1'), tfs, genes, out, expected=scores, left_out=left_out)
            self.assertEqual((report['checked'], report['worst'], report['column']), (4, 0.0, 0))
            back = pd.read_hdf(out)
            self.assertEqual((list(back.index), list(back.columns), back.to_numpy().tolist()), (tfs, genes, values.tolist()))
            os.remove(out)
            # a table without the first regulator and the first gene
            part = table(['GSM1', 'GSM2'], [(gene, (rest[i] + 1, rest[i])) for i, gene in enumerate(genes[1:])])
            scores, left_out = script.expected('lgrc', part, 'GSM2', genes)
            self.assertEqual(([list(one) for one in scores], left_out), ([list(rest)], 1))
            self.assertEqual(matrix.convert(written('GSM2'), tfs, genes, out, expected=scores, left_out=left_out)['checked'], 3)
            os.remove(out)
            # the table whose names are in another order than its scores
            places = table(['GSM3'], [(gene, (whole[i],)) for i, gene in enumerate(['A1BG', 'C1orf105', 'C1QA', 'None'])])
            scores, left_out = script.expected('gse68465_2023_08', places, 'GSM3', genes)
            self.assertEqual(([list(one) for one in scores], left_out), ([list(whole)], 0))
            # the network of another sample, a sample without a column, and a table of other genes: nothing is written
            scores, left_out = script.expected('lgrc', part, 'GSM1', genes)
            with self.assertRaisesRegex(ValueError, 'targeting scores differ from the table by up to 1'):
                matrix.convert(written('GSM1'), tfs, genes, out, expected=scores, left_out=left_out)
            with self.assertRaisesRegex(ValueError, 'no column for this sample'):
                matrix.convert(written('GSM9'), tfs, genes, out, expected=script.expected('lgrc', part, 'GSM9', genes)[0], left_out=1)
            with self.assertRaisesRegex(ValueError, 'the table of gtex_2023_08 has 3 genes'):
                script.expected('gtex_2023_08', part, 'GSM1', genes)
            self.assertFalse(os.path.exists(out))
            # a value the run was not given is no number
            self.assertTrue(np.isnan(table(['W1'], [('RPS4Y1', (None,))])[2]).all())

    def test_the_prior_a_run_made_of_a_file_of_grand(self):
        script = self.scripts['convertLungNetworks']
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'prior.txt')
            with open(path, 'w') as handle:
                handle.write('ALX1\tA1BG\t0\nALX1\tC1QA\t1\nAR\tC1QA\t0\nAR\tOUT1\t1\nTP53\tNone\t1\nTP53\tOUT2\t0\n')
            used = script.priorUsed(path, ['ALX1', 'AR', 'TP53'], ['A1BG', 'C1QA', 'None'])
        # what the file says of a gene that is not in the network (OUT1) is on the first gene
        self.assertEqual(used.tolist(), [[0, 1, 0], [1, 0, 0], [0, 0, 1]])

    def test_the_prior_file_of_the_women_names_the_genes_and_the_regulators_of_the_y_chromosome(self):
        script = self.scripts['convertLungNetworks']
        tfs, genes = ['AR', 'SRY', 'TP53'], ['A2M', 'RPS4Y1', 'ZYX']
        prior = {'male': np.array([[1, 1, 0], [1, 0, 1], [0, 0, 1]]), 'female': np.array([[1, 0, 0], [0, 0, 0], [0, 0, 1]])}
        with tempfile.TemporaryDirectory() as folder:
            def run(sex):
                path = os.path.join(folder, 'panda_%s.txt' % sex)
                with open(path, 'w') as handle:
                    handle.writelines('%s %s %.1f %r\n' % (tf, gene, prior[sex][i, j], i + j / 8) for j, gene in enumerate(genes) for i, tf in enumerate(tfs))
                return script.aggregate('lgrc', sex, path, folder)
            with self.assertRaises(FileNotFoundError):                                # the men's file comes first
                run('female')
            men, women = run('male'), run('female')
            with open(women['motif']) as handle:
                listed = handle.read().splitlines()
            network = pd.read_csv(women['network'], index_col=0)
            with self.assertRaisesRegex(ValueError, 'needs the prior file of GRAND, tissues/motif/MotifPriorGencode_p5.txt'):
                script.aggregate('gtex_2023_08', 'male', os.path.join(folder, 'panda_male.txt'), folder)
        self.assertEqual(listed, ['AR\tA2M\t1.0', 'AR\tRPS4Y1\t0.0', 'SRY\tA2M\t0.0', 'SRY\tZYX\t0.0', 'TP53\tZYX\t1.0'])
        self.assertEqual([(made['prior_edges'], made['prior_pairs'], made['first_gene'], made['first_gene_prior_edges']) for made in (men, women)], [(5, 5, 'A2M', 2), (2, 5, 'A2M', 1)])
        self.assertEqual((list(network.index), list(network.columns), network.loc['TP53', 'ZYX']), (tfs, genes, 2.25))

    def test_the_expression_table_keeps_what_the_run_was_given(self):
        script = self.scripts['convertLungNetworks']
        with tempfile.TemporaryDirectory() as folder:
            paths = [os.path.join(folder, sex) for sex in script.SEXES]
            for path, samples, rows in zip(paths, (['M1'], ['W1', 'W2']), ((['None', '1.5'], ['RPS4Y1', '7'], ['ZYX', '0.1']), (['None', '2', '3'], ['RPS4Y1', 'NA', 'NA'], ['ZYX', '4', '5.25']))):
                with open(path, 'w') as handle:
                    handle.write(' '.join('"%s"' % sample for sample in samples) + '\n' + ''.join('"%s" %s\n' % (row[0], ' '.join(row[1:])) for row in rows))
            made = script.expression('lgrc', paths[0], paths[1], folder)
            with open(made['expression']) as handle:
                self.assertEqual(handle.read(), 'gene,M1,W1,W2\nNone,1.5,2.0,3.0\nRPS4Y1,7.0,,\nZYX,0.1,4.0,5.25\n')
        self.assertEqual((made['genes'], made['men'], made['women'], made['empty'], made['named_twice']), (3, 1, 2, 2, 0))

    def test_the_script_of_the_code_buttons_gives_the_release_what_grand_serves(self):
        script = self.scripts['reproduceLungNetworks']
        given = {}

        class Panda:
            def __init__(self, expression, prior, ppi, **asked):
                given.update(asked, expression=expression, prior=prior, ppi=ppi)
                self.panda_network = pd.DataFrame([[1.0, 2.0], [3.0, 4.0]], index=['AR', 'TP53'], columns=['G1', 'GY'])

        def Lioness(panda, start, end, save_dir, **asked):
            given.update(start=start, end=end, lioness=asked)
            np.save(os.path.join(save_dir, 'lioness.npy'), np.zeros(1))
            for sample in given['expression'].columns[start - 1:end]:
                np.save(os.path.join(save_dir, 'lioness.%s.npy' % sample), np.full((2, 2), float(sample[1:])))

        release = {'netZooPy': mock.Mock(), 'netZooPy.panda': mock.Mock(), 'netZooPy.lioness': mock.Mock(),
                   'netZooPy.panda.panda': mock.Mock(Panda=Panda), 'netZooPy.lioness.lioness': mock.Mock(Lioness=Lioness)}
        served = ['lung_lgrc_expression.csv', 'lung_lgrc_panda_female_motif.tsv', 'ppi_Gencode_p5.txt']
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(script.SETS, {'lgrc': script.SETS['lgrc'][:3] + (2, None)}), \
             mock.patch.object(script.urllib.request, 'urlretrieve', side_effect=AssertionError('nothing is downloaded twice')):
            for file, text in zip(served, ('gene,M1,M2,W3,W4,W5\nG1,1,2,3,4,5\nGY,6,7,,,\nNone,1,1,1,1,1\n,2,2,2,2,2\n', 'AR\tG1\t1.0\n', 'AR\tTP53\t0.5\n')):
                with open(os.path.join(folder, file), 'w') as handle:
                    handle.write(text)
            expression, prior, ppi = script.inputs('lgrc', 'female', folder)
            self.assertEqual((list(expression.columns), prior.values.tolist(), ppi.values.tolist()), (['W3', 'W4', 'W5'], [['AR', 'G1', 1.0]], [['AR', 'TP53', 0.5]]))
            self.assertTrue(expression.loc['GY'].isna().all())
            self.assertEqual((list(expression.index), expression.loc['None'].tolist()), (['G1', 'GY', 'None', ''], [1.0, 1.0, 1.0]))
            with mock.patch.dict(sys.modules, release):
                everyone, single = script.networks(expression, prior, ppi, ['W5', 'W4'], folder)
            self.assertEqual(sorted(os.listdir(folder)), served)
        # the samples asked for go first, since the class computes a range of samples; each network keeps its own name
        self.assertEqual((list(given['expression'].columns), given['start'], given['end']), (['W5', 'W4', 'W3'], 1, 2))
        self.assertEqual({sample: network.loc['AR', 'G1'] for sample, network in single.items()}, {'W5': 5.0, 'W4': 4.0})
        self.assertEqual((given['modeProcess'], given['keep_expression_matrix'], given['alpha'], given['lioness']['alpha']), ('intersection', True, 0.1, 0.1))
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(script.compare('W5', everyone, everyone + 0.25), 0.25)
            self.assertEqual(script.compare('W5', everyone, everyone[['GY']]), 0.0)
        self.assertIn('W5: largest difference with the served network 0.25', said.getvalue())
        self.assertIn('W5: 2 TFs and 2 genes, 2 and 1 in the served network', said.getvalue())

    def test_the_api_has_the_samples_as_the_pages_show_them(self):
        """One table of /api/v1/phenotypes/ for each set, with the columns its page has."""
        with gzip.open(os.path.join(self.data, '0284_lung_samples.csv.gz'), 'rt', newline='') as handle:
            samples = list(csv.DictReader(handle))
        with mock.patch.object(models.Lungsample, 'objects', Samples(models.Lungsample(**sample) for sample in samples)):
            shown = {entry['key']: entry for page in lungsets.BACK for entry in lungsets.shown(page)}
        tables = {table.only['setname']: table for table in phenotypes.TABLES.values() if table.model is models.Lungsample}
        self.assertEqual(sorted(tables), sorted(shown))
        for key, table in tables.items():
            names = [variable.name for variable in table.variables]
            self.assertEqual(table.page, '/%s/' % lungsets.BACK[shown[key]['page']])
            self.assertEqual(('run of ' + shown[key]['run']) in table.about, shown[key]['run'] != '')
            for column, name in (('subjects', 'subject'), ('types', 'sample_type'), ('smoking', 'smoking'), ('stage', 'stage')):
                self.assertEqual(name in names, shown[key][column], (key, name))
            for row in (sample for sample in samples if sample['setname'] == key):
                given = table.sample(row)
                self.assertEqual((given['sample'], given['sex'], given['network'], given['network_size']),
                                 (row['sample'], row['sex'].lower(), row['link'], row['size']))
                self.assertEqual(str(given['age']), 'None' if row['age'] == '-' else row['age'])
                self.assertEqual(isinstance(given['age'], str), shown[key]['dataset'] == 'GTEx')
                for name, column in (('subject', 'subject'), ('sample_type', 'sampletype'), ('smoking', 'smoking'), ('stage', 'stage')):
                    if name in names:
                        self.assertEqual((given[name] or '-').lower(), row[column].lower())

    def test_the_search_has_the_networks(self):
        """/search/ and /api/v1/networks/ (networks.py): every network once, under the page that draws it, with what tells it
        from the other networks of the same samples and the gene not to use."""
        with gzip.open(os.path.join(self.data, '0284_lung_samples.csv.gz'), 'rt', newline='') as handle:
            samples = {sample['link']: sample for sample in csv.DictReader(handle)}
        with open(os.path.join(self.data, '0284_lung_entries.json')) as handle:
            pages = json.load(handle)
        entries = [networks.Entry(getattr(models, table)(**row)) for table, rows in (('Tissuelanding', pages['tissues']), ('Cancerlanding', pages['cancers']))
                   for row in rows]
        ofTable = lambda table, wanted=(): [sample for sample in samples.values() if table.only and sample['setname'] == table.only.get('setname')]
        networks.everything.cache_clear()
        self.addCleanup(networks.everything.cache_clear)
        with mock.patch.object(networks, 'entries', lambda: entries), mock.patch.object(phenotypes.Table, 'rows', ofTable):
            every = networks.everything()
        single = {network.network: network for network in every if network.kind == 'single-sample'}
        self.assertEqual((set(single), len(every)), (set(samples), len(samples) + 16))
        for address, network in single.items():
            row, entry = samples[address], lungsets.BY_KEY[samples[address]['setname']]
            self.assertEqual((network.page, network.sex, network.landing_page),
                             ('/networks/aggregate/%s/' % row['cleanname'], row['sex'].lower(), '/%s/' % lungsets.BACK[entry['page']]))
            self.assertEqual(network.note.startswith('normal tissue'), row['sampletype'].startswith('Normal'))
            for said in ('computed for men and women apart', 'estimates of %s are not reliable' % entry['firstgene']) + (('run of ' + entry['run'],) if entry['run'] else ()):
                self.assertIn(said, network.note)
        for entry in lungsets.SETS:
            for sex in lungsets.SEXES:
                network, = [network for network in every if network.page == '/networks/aggregate/%s/' % lungsets.aggregateName(entry, sex)]
                self.assertEqual((network.network, network.sex, network.kind), (lungsets.BUCKET + lungsets.aggregateKey(entry, sex), sex, 'aggregate'))
                self.assertGreater(network.size_mb, 200)
                self.assertIn('estimates of %s are not reliable' % entry['firstgene'], network.note)
        # the data under one name for the samples and for the aggregate networks
        self.assertEqual({network.data for network in every}, {'GTEx', 'TCGA', 'GEO', 'East Asian cohort'})
        self.assertEqual({network.data for network in every if network.kind == 'aggregate'}, {network.data for network in single.values()})

    def test_a_targeting_table_leaves_the_first_gene_out_and_has_the_names_of_the_networks(self):
        table = self.scripts['lungTargetingTables'].table
        with tempfile.TemporaryDirectory() as folder:
            names, scores = os.path.join(folder, 'names.json'), os.path.join(folder, 'scores.txt')
            with open(names, 'w') as handle:
                json.dump({'genes': ['A1CF', 'A2M', 'C1QA', 'C1orf1']}, handle)
            with open(scores, 'w') as handle:
                handle.write('"GSM1" "GSM2"\n"A1CF" 9 9\n"A2M" 1.25 -2\n"C1orf1" 3 4\n"C1QA" 5 6e-05\n')
            # by place where the names are in another order than the scores, by name elsewhere
            path, genes, samples, renamed = table('gse68465_2023_08', 'male', names, scores, folder)
            with open(path) as handle:
                self.assertEqual(handle.read(), 'gene,GSM1,GSM2\nA2M,1.25,-2\nC1QA,3,4\nC1orf1,5,6e-05\n')
            self.assertEqual((genes, samples, renamed), (3, 2, [('C1orf1', 'C1QA'), ('C1QA', 'C1orf1')]))
            path, genes, samples, renamed = table('tcga_2023_08', 'male', names, scores, folder)
            with open(path) as handle:
                self.assertEqual(handle.read(), '"GSM1" "GSM2"\n"A2M" 1.25 -2\n"C1orf1" 3 4\n"C1QA" 5 6e-05\n')
            self.assertEqual((genes, samples, renamed), (3, 2, []))
            with open(names, 'w') as handle:
                json.dump({'genes': ['A1CF', 'A2M', 'C1QA']}, handle)
            with self.assertRaises(ValueError):
                table('tcga_2023_08', 'male', names, scores, folder)

    def test_the_targeting_tables_of_the_downloads_page(self):
        """Each says its run, and has all genes of the networks but the first, and the samples of its set."""
        tables = {'GSE47460_inDegree.txt': ('lgrc', 'by sex'), 'GIS031_inDegree.txt': ('gis031', 'by sex')}
        for sex in ('male', 'female'):
            tables['indegree_GSE68465_%s.txt' % sex] = ('gse68465_2023_01', sex)
            for key, name in self.scripts['lungTargetingTables'].FILES.items():
                tables[name % sex] = (key, sex)
        with open(os.path.join(os.path.dirname(__file__), 'templates', 'downloads.html')) as handle:
            rows = re.findall(r'<td>([^<]*gene indegrees[^<]*)</td>\s*<td>([^<]*)</td>\s*<td>([^<]*)</td>\s*<td>(\d+)\*(\d+)</td>\s*<td>\d+ MB</td>\s*<td><a href="([^"]*)"',
                              handle.read())
        self.assertEqual(sorted(row[1] for row in rows), sorted(tables))
        with open(os.path.join(self.data, '0284_lung_entries.json')) as handle:
            pages = json.load(handle)
        known = {(row.get('cardtissue') or row.get('cardref'), row['subset']): row for row in pages['tissues'] + pages['cancers']}
        for described, name, kind, genes, samples, link in rows:
            key, sex = tables[name]
            row, run = known['#card' + key, sex], lungsets.BY_KEY[key]['run']
            self.assertEqual((int(genes), int(samples)), (row['genes'] - 1, row['samples']), name)
            self.assertEqual((kind, link), (name.rsplit('.', 1)[1].upper(), lungsets.BUCKET + 'data/' + name))
            self.assertEqual(', run of %s (' % run in described, bool(run), described)
            self.assertEqual(', %s · ' % sex in described, sex != 'by sex', described)

    def test_the_tables_the_migration_loads(self):
        with gzip.open(os.path.join(self.data, '0284_lung_samples.csv.gz'), 'rt', newline='') as handle:
            samples = list(csv.DictReader(handle))
        with open(os.path.join(self.data, '0284_lung_entries.json')) as handle:
            pages = json.load(handle)
        fields = {field.name for field in models.Lungsample._meta.get_fields()} - {'id'}
        self.assertEqual(set(samples[0]), fields)
        self.assertEqual(len({sample['cleanname'] for sample in samples}), len(samples))
        by_set = {}
        for sample in samples:
            entry = lungsets.BY_KEY[sample['setname']]
            by_set.setdefault(entry['key'], []).append(sample)
            self.assertEqual(sample['link'], lungsets.BUCKET + lungsets.sampleKey(entry, sample['sample']))
            self.assertEqual(sample['cleanname'], lungsets.cleanName(entry, sample['sample']))
            self.assertRegex(sample['cleanname'], r'^\w+$')
            self.assertIn(sample['sex'], ('MALE', 'FEMALE'))
            self.assertRegex(sample['size'], r'^\d+\.\d MB$')
            if entry['dataset'] == 'GTEx':
                # what GTEx publishes openly: the bracket of the age, nothing on smoking
                self.assertRegex(sample['age'], r'^\d0-\d9$')
                self.assertEqual((sample['smoking'], sample['subject']), ('-', '-'.join(sample['sample'].split('-')[:2])))
        self.assertEqual(sorted(by_set), sorted(lungsets.BY_KEY))
        for key, rows in by_set.items():
            # each sample has its own column of the expression table of its set, the men first
            self.assertEqual(sorted(int(row['expcol']) for row in rows), list(range(len(rows))), key)
            men = [int(row['expcol']) for row in rows if row['sex'] == 'MALE']
            self.assertEqual(sorted(men), list(range(len(men))), key)
            self.assertEqual(self.scripts['reproduceLungNetworks'].SETS[key][3], len(men), key)
        for table, rows, card, about in (('Tissuelanding', pages['tissues'], 'cardtissue', 'tissue'), ('Cancerlanding', pages['cancers'], 'cardref', 'cancer')):
            known = {field.name for field in getattr(models, table)._meta.get_fields()}
            for row in rows:
                self.assertLessEqual(set(row), known)
                key = row[card][len('#card'):]
                counted = len(by_set[key]) if row['subset'] == 'by sex' else sum(1 for sample in by_set[key] if sample['sex'] == row['subset'].upper())
                self.assertEqual(row['samples'], counted, row)
                self.assertEqual(row[about], 'Lung' if table == 'Tissuelanding' else 'Lung adenocarcinoma')
                self.assertEqual((row['netzoo'], row['netzooRel'], row['dataset']), ('netZooPy', '0.9.10', lungsets.BY_KEY[key]['dataset']))
                self.assertEqual(row['ppi'], lungsets.BUCKET + lungsets.PPI)
                self.assertRegex(row['script'], r'^https://github\.com/QuackenbushLab/grand/blob/[0-9a-f]{40}/src/builddbDf/reproduceLungNetworks\.py$')
        self.assertEqual((len(pages['tissues']), len(pages['cancers'])), (9, 15))
