"""Tests of the search among all networks: the page /search/ and /api/v1/networks/.

They need neither the databases nor the data files: a few samples and entries stand for the tables.

    python manage.py test grandapp.test_networks
"""
import csv
import datetime
import io
import json
import re
from unittest import mock

from django.http import QueryDict
from django.test import SimpleTestCase
from django.urls import resolve

from . import models, networks, phenotypes

BUCKET = phenotypes.BUCKET

# The rows of the tables: what differs from '-'
SAMPLES = {
    'gtex': [
        dict(sampleid='GTEX-AAA-1', subjectid='GTEX-AAA', grdid='Lung_tissue', gender='2', age='60-69', link=BUCKET + 'tissues/Lung_sample_GTEX-AAA-1.csv', size='369.0 MB'),
        dict(sampleid='GTEX-BBB-1', subjectid='GTEX-BBB', grdid='Lung_tissue', gender='1', age='50-59', link=BUCKET + 'tissues/Lung_sample_GTEX-BBB-1.csv', size='369.0 MB'),
        dict(sampleid='GTEX-AAA-2', subjectid='GTEX-AAA', grdid='Muscle_skeletal_tissue', gender='2', age='60-69', link=BUCKET + 'tissues/Skin_sample_GTEX-AAA-2.csv', size='369.0 MB'),
        dict(sampleid='GTEX-CCC-1', subjectid='GTEX-CCC', grdid='Ovary_tissue', gender='2', age='20-29')],
    'tcga': [
        dict(sample='TCGA-05-1', tumorID='LUAD', gender='FEMALE', race='white', ajcc='Stage IIB', age='69', vital_status='Dead',
             link=BUCKET + 'cancer/lioness-TCGA-05-1-01A-9.h5', size='85.5 MB'),
        dict(sample='TCGA-05-2', tumorID='LUAD', gender='MALE', race='[Not Available]', ajcc='i/ii nos', link=BUCKET + 'cancer/lioness-TCGA-05-2-01A-10.h5', size='85.5 MB')],
    'tcga-coad': [
        dict(sample='TCGA-AA-1', gender='male', age_at_initial_pathologic_diagnosis='71', uicc_stage='2', link=BUCKET + 'colon/Colon_cancer_sample_TCGA-AA-1.csv', size='120.0 MB',
             link2=BUCKET + 'colon/lioness-TCGA-AA-1-01A-438.h5', size2='85.5 MB')],
    'ccle': [
        dict(depmap='ACH-000019', stripcellname='MCF7', sex='Female', age='69', race='caucasian', disease='Breast Cancer', size='359.0 MB'),
        dict(depmap='ACH-000020', stripcellname='XYZ', sex='-', disease='Colon/Colorectal Cancer', size='359.0 MB')],
}
# Two persons of 1000 Genomes with an EGRET network each, which is that of a genotype
PERSONS = [dict(sample='NA18486', net='lcl', sex='male', reflink='EGRET_LCL_', size1='127 MB'),
           dict(sample='NA18502', net='lcl', sex='female', reflink='EGRET_LCL_', size1='127 MB')]


def entry(model, **values):
    """An entry of a landing page: the fields a test does not name hold what the table gives them, or a dash."""
    fields = {field.name: field.get_default() if field.has_default() else '-' for field in model._meta.fields if field.name != 'id'}
    return networks.Entry(model(**dict(fields, **dict({'samples': 3, 'versionDate': datetime.date(2024, 11, 29)}, **values))))


def entries():
    tissue, cancer, cell = models.Tissuelanding, models.Cancerlanding, models.Celllanding
    lioness = dict(tool='PANDA-LIONESS', netzoo='netZooPy', netzooRel='0.9.13', dataset='TCGA', network='#cardtissuetcga',
                   motif=BUCKET + 'tissues/motif/MotifPriorGencode_p5.txt', motif2=BUCKET + 'tissues/motif/MotifPriorGencode_p5_female_PARonX.txt',
                   ppi=BUCKET + 'tissues/ppi/ppi_Gencode_p5.txt')
    return ([entry(tissue, tissue=name, tool=tool, awsname=name.replace(' ', '_'), netzoo='netZooM', netzooRel='0.1', reg='TF', refs='https://doi.org/1',
                   refs3='A et al.', network=BUCKET + 'tissues/%s%s.csv' % (name, end))
             for name in ('Lung', 'Skeletal muscle', 'Ovary') for tool, end in (('PANDA', ''), ('PANDA-LIONESS', '_AllSamples'))]
            + [entry(cancer, cancer='Lung adenocarcinoma', tcgacode='LUAD', regulator='TF', **lioness),
               entry(cancer, cancer='Colon cancer', tcgacode='COAD', regulator='TF', **dict(lioness, netzoo='netZooM', netzooRel='0.1')),
               entry(cancer, cancer='Colon cancer', tcgacode='COAD', regulator='TF', **lioness),
               entry(cell, cancer='Breast Cancer', cancerref='Breast_Cancer', tool='LIONESS', dataset='CCLE', reg='TF', network='#cardtissue'),
               entry(cell, cancer='Colon/Colorectal Cancer', cancerref='Colon_Colorectal_Cancer', tool='LIONESS', dataset='CCLE', reg='TF', network='#cardtissue')])


class FewNetworks(SimpleTestCase):
    """The search with the networks of SAMPLES and three aggregate networks."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        def rows(table, wanted=()):
            return [dict(dict.fromkeys(table.fields, '-'), **values) for values in SAMPLES.get(table.name, ())]

        sizes = {'tissues/%s.csv' % name: 166.0 for name in ('Lung', 'Skeletal muscle', 'Ovary')}
        for patch in (mock.patch.object(phenotypes.Table, 'rows', rows), mock.patch.object(networks, 'entries', entries),
                      mock.patch.object(networks, 'aggregateSizes', lambda: sizes)):
            patch.start()
            cls.addClassCleanup(patch.stop)
        for kept in (networks.everything, networks.types):
            kept.cache_clear()
            cls.addClassCleanup(kept.cache_clear)

    def found(self, query):
        return sorted(network.sample or network.type for network in networks.Search(QueryDict(query)).networks)


class TheList(FewNetworks):
    def test_all_networks_are_there_once(self):
        every = networks.everything()
        self.assertEqual(len(every), 12)                # 3 aggregate networks, and those of 8 samples, one of which has two
        self.assertEqual(len({network.network for network in every}), 12)
        self.assertEqual([network.group for network in every], sorted((network.group for network in every), key=networks.GROUPS.index))

    def test_what_is_known_of_a_network(self):
        luad = next(network for network in networks.everything() if network.sample == 'TCGA-05-1')
        self.assertEqual((luad.group, luad.type, luad.code, luad.kind, luad.sex, luad.age, luad.race, luad.stage, luad.vital_status),
                         ('cancers', 'Lung adenocarcinoma', 'LUAD', 'single-sample', 'female', 69, 'white', 'II', 'dead'))
        self.assertEqual((luad.tool, luad.software, luad.data, luad.size_mb, luad.landing_page), ('PANDA-LIONESS', 'netZooPy 0.9.13', 'TCGA', 85.5, '/cancers/LUAD_cancer/'))
        self.assertEqual(luad.page, '/networks/aggregate/LUAD_lioness_TCGA_05_1_01A_9/')
        self.assertIs(networks.ofPage('LUAD_lioness_TCGA_05_1_01A_9'), luad)
        self.assertIsNone(networks.ofPage('nothing'))

    def test_the_version_of_a_network_and_what_it_was_built_from(self):
        """The network of a woman has the motif of women; a network without a motif or a PPI says neither."""
        of = {network.sample: network for network in networks.everything()}
        for sample, motif in (('TCGA-05-1', 'MotifPriorGencode_p5_female_PARonX.txt'), ('TCGA-05-2', 'MotifPriorGencode_p5.txt')):
            self.assertEqual((of[sample].version, of[sample].version_date, of[sample].motif, of[sample].motif_file, of[sample].ppi),
                             (1, '2024-11-29', 'CIS-BP build 2.00, discrete', BUCKET + 'tissues/motif/' + motif, 'STRING version 11.5'))
        self.assertEqual((of['ACH-000019'].motif, of['ACH-000019'].motif_file, of['ACH-000019'].ppi, of['ACH-000019'].ppi_file), (None,) * 4)

    def test_the_history_of_a_network(self):
        """All its versions, the last one first, where there are several: an earlier one had the same priors unless the entry says otherwise."""
        self.assertEqual({tuple(network.history) for network in networks.everything()}, {()})
        motifs = [BUCKET + 'tissues/motif/MotifPriorGencode_p5%s.txt' % of for of in ('', '_female_PARonX')]
        lung = entry(models.Cancerlanding, version=3, motif=motifs[0], motif2=motifs[1], ppi=BUCKET + 'tissues/ppi/ppi_Gencode_p5.txt',
                     history=[{'version': 2, 'date': '2024-11'}, {'version': 1, 'date': '2021-01-26', 'ppi': BUCKET + 'tissues/ppi/tissues_ppi.txt'}])
        for sex, motif in (('male', motifs[0]), ('female', motifs[1])):
            self.assertEqual([tuple(one.values()) for one in networks.built(lung, sex)['history']],
                             [(3, datetime.date(2024, 11, 29), motif, BUCKET + 'tissues/ppi/ppi_Gencode_p5.txt'),
                              (2, '2024-11', motif, BUCKET + 'tissues/ppi/ppi_Gencode_p5.txt'),
                              (1, '2021-01-26', motif, BUCKET + 'tissues/ppi/tissues_ppi.txt')])

    def test_the_two_networks_of_a_sample_have_their_own_method_and_page(self):
        first, second = sorted((network for network in networks.everything() if network.sample == 'TCGA-AA-1'), key=lambda network: network.software)
        self.assertEqual((first.software, first.page), ('netZooM 0.1', '/networks/aggregate/COAD_1_TCGA_AA_1/'))
        self.assertEqual((second.software, second.page), ('netZooPy 0.9.13', '/networks/aggregate/COAD_lioness_TCGA_AA_1_01A_438/'))

    def test_an_aggregate_network_has_the_sex_of_its_samples(self):
        self.assertEqual({network.type: network.sex for network in networks.everything() if network.kind == 'aggregate'},
                         {'Lung': 'both', 'Skeletal muscle': 'female', 'Ovary': 'female'})

    def test_a_sample_of_normal_tissue_is_marked(self):
        breast = entry(models.Cancerlanding, tcgacode='BRCA')
        self.assertEqual([networks.note(breast, {'sample': name}) for name in ('TCGA-A7-A0DB-11A', 'TCGA-A7-A0DB-01A', 'GSM110001')],
                         ['normal tissue next to the tumor', None, None])
        self.assertIsNone(networks.note(breast))

    def test_the_file_of_all_samples_is_not_a_network(self):
        self.assertFalse([network for network in networks.everything() if 'AllSamples' in network.network])

    def test_the_pages_exist(self):
        for network in networks.everything():
            self.assertEqual(resolve(network.page).url_name, 'networksagg')
            self.assertIn(resolve(network.landing_page).url_name, ('tissuelanding', 'cancerlanding', 'celllanding'))

    def test_samples_that_no_entry_describes_are_an_error(self):
        networks.everything.cache_clear()
        with mock.patch.object(networks, 'entries', lambda: [one for one in entries() if one.code != 'LUAD']), self.assertRaisesMessage(LookupError, 'tcga'):
            networks.everything()


class Genotypes(FewNetworks):
    """The networks of EGRET: one for each person, or the one of a cell line, which has no table of samples."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        lines = [entry(models.Celllanding, cancer='LCL', cancerref='lcl', tool='EGRET', dataset='Banovich et al.', reg='TF', network='#cardtissueegret'),
                 entry(models.Celllanding, cancer='K562', cancerref='k562', tool='EGRET', dataset='GTEx', reg='TF', network=BUCKET + 'data/EGRET_K562.csv')]
        for patch in (mock.patch.dict(SAMPLES, {'1000genomes': PERSONS}), mock.patch.object(networks, 'entries', lambda: entries() + lines)):
            patch.start()
            cls.addClassCleanup(patch.stop)
        networks.everything.cache_clear()
        networks.types.cache_clear()

    def test_they_are_a_kind_of_their_own(self):
        self.assertEqual(self.found('kind=genotype-specific'), ['K562', 'NA18486', 'NA18502'])
        self.assertEqual(self.found('kind=genotype-specific&sex=female&type=LCL'.replace('LCL', networks.CELLS['lcl'].replace(' ', '+'))), ['NA18502'])
        self.assertFalse(set(self.found('kind=single-sample') + self.found('kind=aggregate')) & {'K562', 'NA18486', 'NA18502'})

    def test_the_network_of_a_cell_line_is_not_said_to_be_of_many_samples(self):
        line = next(network for network in networks.everything() if network.sample == 'K562')
        self.assertEqual((line.kind, line.samples, line.network), ('genotype-specific', None, BUCKET + 'data/EGRET_K562.csv'))

    def test_the_numbers_beside_the_filter(self):
        search = networks.Search(QueryDict(''))
        self.assertEqual(search.counts('kind'), {'single-sample': 9, 'genotype-specific': 3, 'aggregate': 3})


class TheTables(SimpleTestCase):
    """What a new table of samples needs to be found by the search."""

    def test_every_table_with_networks_is_in_the_search(self):
        for table in phenotypes.TABLES.values():
            addresses = [variable.name for variable in table.variables if isinstance(variable, phenotypes.Address) and variable.name.startswith('network')]
            self.assertEqual([variable for variable, _, _ in networks.SINGLE_SAMPLE.get(table.name, ())], addresses,
                             'networks.SINGLE_SAMPLE has to say how the networks of the table %s were made' % table.name)
        self.assertLessEqual(set(networks.SINGLE_SAMPLE) | set(networks.LANDING_PAGES), set(phenotypes.TABLES))

    def test_the_sizes_are_those_of_files_of_the_bucket(self):
        sizes = networks.aggregateSizes()
        self.assertTrue(sizes)
        self.assertTrue(all(size > 1 and re.fullmatch(r'(tissues|cancer|cells|data)/[\w/.-]+\.csv', name) for name, size in sizes.items()))


class OneWord(SimpleTestCase):
    """The words of the sources under one word."""

    def test_stage(self):
        for words, stage in ((('Stage IIA', '2', 'ii'), 'II'), (('Stage IV', 'IVB', '4'), 'IV'), (('Stage 0', '0'), '0'), (('Stage X', 'I/II NOS', 'pN0pT1', '', None), None)):
            for word in words:
                self.assertEqual(networks.stage(word), stage, word)

    def test_race_and_vital_status(self):
        self.assertEqual([networks.race(word) for word in ('White', 'caucasian', 'african_american', 'turkish', None)],
                         ['white', 'white', 'black or african american', 'other', None])
        self.assertEqual([networks.vital_status(word) for word in ('Alive', 'Dead of BC', 'dead', '', None)], ['alive', 'dead', 'dead', None, None])

    def test_years(self):
        self.assertEqual([networks.years(age) for age in (63, 0.5, '60-69')], [(63, 63), (0.5, 0.5), (60, 69)])

    def test_size(self):
        self.assertEqual([networks.said(size) for size in (0, 85.5, 1234, 301400, 1737200)], ['0 MB', '86 MB', '1.2 GB', '301 GB', '1.7 TB'])


class TheSearch(FewNetworks):
    def test_by_sex_across_tissues_and_cancers(self):
        self.assertEqual(self.found('sex=female&kind=single-sample'), ['ACH-000019', 'GTEX-AAA-1', 'GTEX-AAA-2', 'TCGA-05-1'])
        self.assertEqual(self.found('sex=MALE&group=cancers'), ['TCGA-05-2', 'TCGA-AA-1', 'TCGA-AA-1'])
        self.assertEqual(self.found('sex=unknown'), ['ACH-000020'])

    def test_either_of_two_values_of_a_filter_and_all_filters(self):
        self.assertEqual(self.found('type=LUAD&type=lung&sex=female'), ['GTEX-AAA-1', 'TCGA-05-1'])

    def test_ten_years_have_to_be_within_the_range(self):
        self.assertEqual(self.found('age_from=60&age_to=69'), ['ACH-000019', 'GTEX-AAA-1', 'GTEX-AAA-2', 'TCGA-05-1'])
        self.assertEqual(self.found('age_from=65&age_to=69'), ['ACH-000019', 'TCGA-05-1'])
        self.assertEqual(self.found('age_from=70'), ['TCGA-AA-1', 'TCGA-AA-1'])

    def test_a_sample_a_donor_or_a_cell_line(self):
        self.assertEqual(self.found('sample=gtex-aaa'), ['GTEX-AAA-1', 'GTEX-AAA-2'])
        self.assertEqual(self.found('sample=MCF-7'), ['ACH-000019'])

    def test_empty_fields_of_the_form_are_no_filters(self):
        self.assertEqual(len(self.found('sex=&type=&age_from=&sample=+')), 12)

    def test_the_numbers_beside_a_filter_leave_that_filter_out(self):
        search = networks.Search(QueryDict('sex=female&group=cancers'))
        self.assertEqual(search.counts('sex'), {'female': 1, 'male': 3})
        self.assertEqual(search.counts('group'), {'tissues': 4, 'cancers': 1, 'cells': 1})
        for name in ('sex', 'group'):
            for value, count in search.counts(name).items():
                other = 'group=cancers' if name == 'sex' else 'sex=female'
                self.assertEqual(len(self.found('%s&%s=%s' % (other, name, value))), count)

    def test_what_a_filter_cannot_be(self):
        for query, said in (('sex=purple', 'female, male, both, unknown'), ('age_from=old', "'age_from' is a number"), ('type=Nose', 'Lung adenocarcinoma')):
            with self.assertRaisesMessage(networks.NoSuchValue, said):
                networks.Search(QueryDict(query))

    def test_the_address_of_a_search(self):
        query = networks.query(networks.Search(QueryDict('age_from=60&type=luad&sex=Female&utm_source=mail')).wanted)
        self.assertEqual(query, 'sex=female&type=Lung+adenocarcinoma&age_from=60')

    def test_the_charts(self):
        search = networks.Search(QueryDict('sex=female&sex=male&sex=both'))
        lung = next(bar for bar in networks.typeBars(search) if bar['value'] == 'Lung')
        self.assertEqual((lung['total'], lung['female'], lung['male'], lung['other'], lung['width']), (3, 1, 1, 1, 100))
        self.assertEqual({bar['value']: bar['total'] for bar in networks.ageBars(search)}, {'50\u201359': 1, '60\u201369': 4, '70\u201379': 2})
        sixties = next(bar for bar in networks.ageBars(search) if bar['value'].startswith('60'))
        self.assertEqual(len(self.found(sixties['query'])), sixties['total'])


class TheEndpoint(FewNetworks):
    def get(self, **params):
        return self.client.get('/api/v1/networks/', params)

    def test_a_page_of_networks(self):
        answer = self.get(sex='female', type='LUAD').json()
        self.assertEqual((answer['count'], answer['size_gb'], answer['next']), (1, 0.1, None))
        network = answer['results'][0]
        self.assertEqual((network['sample'], network['sex'], network['age'], network['network']), ('TCGA-05-1', 'female', 69, BUCKET + 'cancer/lioness-TCGA-05-1-01A-9.h5'))
        self.assertEqual(network['landing_page'], 'http://testserver/cancers/LUAD_cancer/')
        self.assertEqual((network['version'], network['version_date'], network['ppi']), (1, '2024-11-29', 'STRING version 11.5'))
        answer = self.get(page_size=5, page=3).json()
        self.assertEqual((answer['count'], len(answer['results']), answer['next']), (12, 2, None))

    def test_a_table_has_all_networks(self):
        answer = self.get(group='cancers', format='csv', page_size=1)
        self.assertEqual(answer['Content-Type'].split(';')[0], 'text/csv')
        self.assertIn('grand_networks.csv', answer['Content-Disposition'])
        rows = list(csv.DictReader(io.StringIO(answer.content.decode())))
        self.assertEqual([row['sample'] for row in rows], ['TCGA-AA-1', 'TCGA-AA-1', 'TCGA-05-1', 'TCGA-05-2'])
        self.assertTrue(answer.content.startswith(b'network,'))
        self.assertEqual((rows[3]['race'], rows[3]['age']), ('', ''))

    def test_what_cannot_be_answered(self):
        for params, status, said in (({'sex': 'x'}, 400, "'sex' is one of"), ({'colour': 'red'}, 400, "There is no filter 'colour'"), ({'page': 9}, 404, 'Invalid page'),
                                     ({'sex': 'x', 'format': 'csv'}, 400, "'sex' is one of")):
            answer = self.get(**params)
            self.assertEqual(answer.status_code, status)
            self.assertIn(said, answer.content.decode())

    def test_it_is_described(self):
        spec = json.loads(self.client.get('/swagger/', {'format': 'openapi'}).content)
        described = spec['paths']['/networks/']['get']
        self.assertEqual([one['name'] for one in described['parameters']], list(networks.FILTERS) + ['page', 'page_size', 'format'])
        self.assertTrue(all(one['description'] for one in described['parameters']))
        self.assertEqual(sorted(described['responses']), ['200', '400', '404'])


class ThePage(FewNetworks):
    def page(self, query=''):
        answer = self.client.get('/search/' + query)
        self.assertEqual(answer.status_code, 200)
        return answer.content.decode()

    def test_the_menu_leads_to_it(self):
        self.assertRegex(self.page(), r'<a class="nav-link active" aria-current="page" href="/search/">Search</a>')
        self.assertRegex(self.client.get('/about/').content.decode(), r'<a class="nav-link" href="/search/">Search</a>')

    def test_the_filters_asked_for_are_ticked(self):
        page = self.page('?sex=female&type=LUAD&age_from=60&stage=II')
        ticked = re.findall(r'<input type="checkbox"[^>]*value="([^"]*)"[^>]* checked>', page)
        self.assertEqual(ticked, ['female', 'Lung adenocarcinoma', 'II'])
        self.assertIn('name="age_from" id="age_from" value="60"', page)
        self.assertIn('id="morefilters" open', page)

    def test_the_results(self):
        page = self.page('?sex=female&type=LUAD')
        self.assertRegex(page, r'role="status">1 network<span class="text-muted">, 86 MB</span>')
        self.assertIn('href="http://testserver/api/v1/networks/?sex=female&amp;type=Lung+adenocarcinoma&amp;format=csv"', page)
        for part in ('TCGA-05-1</a>', '/networks/aggregate/LUAD_lioness_TCGA_05_1_01A_9/', BUCKET + 'cancer/lioness-TCGA-05-1-01A-9.h5'):
            self.assertIn(part, page)
        self.assertNotIn('By tissue, cancer or cells</h3>', page)       # a chart of one bar says nothing

    def test_the_part_that_changes_is_the_same_as_in_the_page(self):
        part = self.page('?sex=male&part=results')
        self.assertNotIn('<html', part)
        self.assertIn(part.strip(), self.page('?sex=male'))

    def test_no_network_and_no_such_value(self):
        self.assertIn('No network has all of these attributes', self.page('?sex=male&type=Ovary'))
        page = self.page('?sex=purple')
        self.assertIn('role="alert">&#x27;sex&#x27; is one of: female, male, both, unknown.', page)
        self.assertIn('12 networks', page)

    def test_search_engines_keep_the_page_and_not_every_combination_of_filters(self):
        self.assertNotIn('name="robots"', self.page())
        self.assertIn('<meta name="robots" content="noindex, nofollow">', self.page('?sex=male'))

    def test_an_address_with_the_mark_of_a_mailing_works(self):
        self.assertIn('12 networks', self.page('?utm_source=mail&page=99'))
