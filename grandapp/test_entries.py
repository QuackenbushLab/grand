"""Tests of what the pages say of a network beside its file: its version, the versions of the priors, the precision, the pages of the
methods, the kind of network, the words for microRNAs; of the results that are kept; of the GWAS library; of the search
in the documentation of the API; and of the help on preparing a network.

They need neither the databases nor the data files.

    python manage.py test grandapp.test_entries
"""
import collections
import contextlib
import csv
import datetime
import html
import importlib
import io
import json
import os
import re
from unittest import mock

import pandas as pd
from django import template
from django.conf import settings
from django.core.management import CommandError, call_command
from django.template import loader
from django.test import SimpleTestCase

from . import filelabels, models, networks, priors, results, serializers, uploads, usage, views
from .management.commands import check_versions
from .templatetags import entries

BUCKET = 'https://granddb.s3.us-east-2.amazonaws.com/'


def read(*path):
    with open(os.path.join(settings.BASE_DIR, *path), encoding='utf-8') as handle:
        return handle.read()


class Priors(SimpleTestCase):
    """Which database a PPI or a motif was made from, and in which version."""

    def test_the_version_is_that_of_the_file(self):
        for file, name in (('tissues/ppi/tissues_ppi.txt', 'STRING version 10.0'), ('optPANDA/ppi/ppi_complete.txt', 'STRING version 11.0'),
                           ('cancer/ppi/ppi_Gencode_p5.txt', 'STRING version 11.5'), ('tissues/motif/tissues_motif.txt', 'CIS-BP, downloaded on July 7, 2015'),
                           ('cells/motif/regMatCont2ProcessedEdges.csv', 'CIS-BP build 1.94d'), ('tissues/motif/MotifPriorGencode_p5.txt', 'CIS-BP build 2.00'),
                           ('tissues/motif/tissue_TargetScan_prior.txt', 'TargetScan release 7.1')):
            # the bucket has two addresses, and both are in the entries
            for bucket in (BUCKET, 'https://granddb.s3.amazonaws.com/'):
                self.assertEqual(priors.name(bucket + file), name)

    def test_a_file_has_one_record(self):
        records = priors.MOTIFS + priors.TARGETS + priors.PPIS
        files = [file for record in records for file in record.files]
        self.assertEqual(len(files), len(set(files)))
        self.assertEqual(set(files), set(priors.PRIORS))
        self.assertTrue(all(record.source.address.startswith('https://') for record in records))
        self.assertEqual(len(records), len({priors.anchor(record) for record in records}))

    def test_the_versions_of_a_prior(self):
        """They are numbered from 1, each later than the one before, and only the last has no newer one."""
        for record in priors.PRIORS.values():
            versions = priors.versions(record)
            self.assertIn(record, versions)
            self.assertEqual([one.version for one in versions], list(range(1, len(versions) + 1)), record.files)
            self.assertEqual(sorted(versions, key=lambda one: one.added), versions, record.files)
            self.assertEqual({(one.source, one.weights, one.regulators, one.genes) for one in versions}, {(record.source, record.weights, record.regulators, record.genes)})
            self.assertEqual(priors.newer(record), None if record is versions[-1] else versions[-1])

    def test_the_link_of_a_prior(self):
        entry = models.Tissuelanding(ppi=BUCKET + 'tissues/ppi/tissues_ppi.txt', ppiLink='https://elsewhere.org/')
        link = entries.priorsource(entry, 'ppi')
        self.assertIn('href="https://version-10.string-db.org/"', link)
        # the pop-ups of a page are made for elements with these two (partials/footer.html)
        self.assertIn('data-bs-toggle="popover" data-bs-trigger="hover"', link)
        self.assertIn('aria-label="STRING version 10.0"', link)
        self.assertNotIn('elsewhere', link)

    def test_the_link_of_a_prior_that_is_not_known(self):
        entry = models.Tissuelanding(tissue='Lung', tool='PANDA', ppi=BUCKET + 'tissues/ppi/new.txt', ppiLink='https://elsewhere.org/')
        with mock.patch.object(filelabels, 'apart', return_value=''):
            link = entries.priorsource(entry, 'ppi')
        self.assertIn('href="https://elsewhere.org/"', link)
        self.assertNotIn('popover', link)
        self.assertEqual(entries.priorsource(models.Tissuelanding(ppi='-', ppiLink='-'), 'ppi'), '')

    def test_the_api_gives_the_versions_and_the_precision(self):
        for model, serializer in ((models.Tissuelanding, serializers.TissuelandingSerializer), (models.Cancerlanding, serializers.CancerlandingSerializer),
                                  (models.Druglanding, serializers.DruglandingSerializer)):
            entry = model(ppi=BUCKET + 'drugs/drugs_ppi.txt', motif=BUCKET + 'cells/motif/EGRET_motif_prior.txt', precision='S', versionDate=datetime.date(2026, 12, 19))
            with mock.patch.object(filelabels, 'apart', return_value=''):
                given = serializer(entry).data
            self.assertEqual((given['ppiVersion'], given['motifVersion'], given['precision']), ('STRING version 10.0', 'CIS-BP', 'S'))
            self.assertEqual((given['version'], given['versionDate']), (1, '2026-12-19'))

    def test_the_pages_ask_for_the_source_of_both_priors(self):
        for page in ('tissueslanding', 'cancerlanding', 'celllanding', 'drugslanding'):
            text = read('grandapp', 'templates', page + '.html')
            self.assertRegex(text, r"\{% load [^%]*\bentries\b", page)
            for prior in ('ppi', 'motif'):
                self.assertRegex(text, r"\{%% priorsource \w+ '%s' %%\}" % prior, page)
            self.assertNotRegex(text, r'\{\{\s*\w+\.(ppi|motif)Link\s*\}\}', page)


class Versions(SimpleTestCase):
    """The version of the networks and what they were built from: in the tables, on the page of a network and on the page of the priors."""
    day = datetime.date(2026, 12, 18)

    def said(self, model=models.Tissuelanding, **fields):
        """What the pop-up of an entry says, line by line, and the cell."""
        tag = template.Template('{% load entries %}{% version entry %}').render(template.Context({'entry': model(versionDate=self.day, **fields)})).strip()
        self.assertIn('data-bs-toggle="popover" data-bs-trigger="hover"', tag)
        return html.unescape(re.search(r'data-bs-content="([^"]*)"', tag)[1]).split('<br>'), tag

    def test_the_version_in_the_table(self):
        lines, tag = self.said(tool='PANDA', reg='TF', version=2, motif=BUCKET + 'tissues/motif/tissues_motif.txt', ppi=BUCKET + 'tissues/ppi/tissues_ppi.txt')
        self.assertEqual(lines, ['Motif: CIS-BP, downloaded on July 7, 2015, discrete', 'PPI: STRING version 10.0'])
        self.assertIn('title="Version 2 · December 2026"', tag)
        self.assertRegex(tag, r'^<td data-order="2" data-search="2 Dec 2026"><a href="/priors/"[^>]*>2</a><br><small [^>]*>Dec 2026</small></td>$')
        self.assertNotIn('<template>', tag)

    def rows(self, text):
        """The rows of the history in a text: the words of their cells."""
        return [[' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', cell)).split()) for cell in re.findall(r'<t[hd][ >].*?</t[hd]>', row, re.S)]
                for row in re.findall(r'<tr>.*?</tr>', re.search(r'<div class="history">(.*?)</div>', text, re.S)[1], re.S)]

    def test_the_history_in_the_table(self):
        """One entry for a network: its version is a button, and the versions it opens wait in the cell."""
        _, tag = self.said(tool='PUMA', reg='miRNA', version=2, versionChange='Corrected the genes. Same miRNA targets.', motif=BUCKET + 'tissues/motif/tissue_TargetScan_prior.txt', ppi='-',
                           history=[{'version': 1, 'date': '2021-01-26'}])
        self.assertRegex(tag, r'^<td [^>]*><button type="button" class="versions" aria-expanded="false"[^>]*>2</button><br><small [^>]*>Dec 2026</small>\s*<template>')
        self.assertEqual(self.rows(tag), [['Version', 'What changed'], ['2 · December 2026', 'Corrected the genes. Same miRNA targets.'], ['1 · January 2021', 'First version']])

    def test_an_earlier_version_with_its_own_file(self):
        _, tag = self.said(models.Celllanding, tool='LIONESS', version=3, versionChange='Motif changed to version 2. Same PPI.', motif='', ppi='',
                           history=[{'version': 2, 'date': '2026-11', 'change': 'Gene symbols updated.', 'network': BUCKET + 'cells/2026-11-02/network.csv'}, {'version': 1, 'date': '2021-03-25'}])
        self.assertEqual(self.rows(tag)[1:], [['3 · December 2026', 'Motif changed to version 2. Same PPI.'], ['2 · November 2026', 'Gene symbols updated.'], ['1 · March 2021', 'First version']])
        self.assertEqual(re.findall(r'<a href="([^"]*network.csv)"', tag), [BUCKET + 'cells/2026-11-02/network.csv'])

    def test_a_motif_with_a_newer_version(self):
        lines, _ = self.said(models.Celllanding, tool='LIONESS', reg='TF', motif=BUCKET + 'cells/motif/regMatCont2ProcessedEdges.csv', ppi=BUCKET + 'optPANDA/ppi/ppi_complete.txt')
        self.assertEqual(lines, ['Motif: CIS-BP build 1.94d, continuous, version 1 (version 2 is available)', 'PPI: STRING version 11.0'])

    def test_networks_of_mirnas_of_both_sexes_and_without_priors(self):
        lines, _ = self.said(tool='PUMA', reg='miRNA', motif=BUCKET + 'tissues/motif/tissue_TargetScan_prior.txt', ppi='-')
        self.assertEqual(lines, ['miRNA targets: TargetScan release 7.1, discrete', 'PPI: none'])
        lines, _ = self.said(tool='PANDA', reg='TF', motif=BUCKET + 'tissues/motif/MotifPriorGencode_p5.txt', motif2=BUCKET + 'tissues/motif/MotifPriorGencode_p5_female_PARonX.txt', ppi='-')
        self.assertEqual(lines[0], 'Motif: CIS-BP build 2.00, discrete, one for men and one for women')
        lines, _ = self.said(models.Celllanding, tool='DRAGON', reg='miRNA', motif='', ppi=BUCKET + 'cells/expression/CCLE_miRNA_20181103.gct')
        self.assertEqual(lines, ['Motif: none', 'PPI: none'])

    def test_every_table_has_the_column(self):
        for page, tables in (('tissueslanding', 1), ('cancerlanding', 1), ('celllanding', 2), ('drugslanding', 1)):
            text = read('grandapp', 'templates', page + '.html')
            self.assertEqual((len(re.findall(r'<th scope="col">Version<br>', text)), len(re.findall(r'(?m)^ *\{% version \w+ %\}$', text))), (tables, tables), page)

    def test_the_page_of_a_network(self):
        network = mock.Mock(targets=False, version=1, version_date='2021-03-25', history=[], motif_file=BUCKET + 'cells/motif/regMatCont2ProcessedEdges.csv', ppi_file=None)
        with mock.patch.object(networks, 'ofPage', return_value=network):
            page = loader.render_to_string('networksagg.html', views._networkPage('ACC', views.mapObjectkey('ACC')))
            network.version, network.version_date = 2, '2027-01-15'
            network.history = networks.versions(models.Celllanding(version=2, versionDate=datetime.date(2027, 1, 15), versionChange='Gene names corrected.', history=[{'version': 1, 'date': '2021-03-25'}]))
            later = loader.render_to_string('networksagg.html', views._networkPage('ACC', views.mapObjectkey('ACC')))
        lines = ['Version: 1 · March 2021', '<a href="/priors/#regMatCont2ProcessedEdges" class="text-decoration-none">CIS-BP build 1.94d, continuous, version 1</a> (version 2 is available)', 'PPI: none']
        for line in lines:                          # in both tabs
            self.assertEqual(page.count(line), 2, line)
        self.assertNotIn('class="versions"', page)
        self.assertEqual(later.count('<summary>Version: <span class="versions">2 · January 2027</span></summary>'), 2)
        self.assertEqual(self.rows(later), [['Version', 'What changed'], ['2 · January 2027', 'Gene names corrected.'], ['1 · March 2021', 'First version']])

    def test_the_page_of_the_priors(self):
        use = collections.defaultdict(collections.Counter, {priors.PRIORS['cells/motif/regMatCont2ProcessedEdges.csv']: collections.Counter(CCLE=1375)})
        with mock.patch.object(views, '_priorUse', return_value=use):
            page = self.client.get('/priors/').content.decode()
        found = re.findall(r'<tr id="([^"]+)"([^>]*)>(.*?)</tr>', page, re.S)
        rows = {anchor: ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', row.replace('<wbr>', ''))).split()) for anchor, _, row in found}
        every = priors.MOTIFS + priors.TARGETS + priors.PPIS
        self.assertEqual(sorted(rows), sorted(priors.anchor(record) for record in every))
        self.assertEqual(rows['regMatCont2ProcessedEdges'], 'regMatCont2ProcessedEdges.csv Scaled from 0 to 1 1 · March 2021 CIS-BP build 1.94d Continuous 1,149 38,723 symbols CCLE (1,375)')
        self.assertRegex(rows['regMatCont2-v2'], r'2 · December 2026 .* CCLE \(1,375 with version 1\)$')
        self.assertRegex(rows['regMatPval1e3-v2'], '2 · December 2026 .* None$')
        # One row for each prior; its earlier versions are hidden in the rows below it, and its version is the button that opens them.
        self.assertEqual([anchor for anchor, hidden, _ in found if not hidden], [priors.anchor(priors.versions(record)[-1]) for record in every if record.version == 1])
        self.assertEqual({anchor: found[place - 1][0] for place, (anchor, hidden, _) in enumerate(found) if hidden == ' class="earlier" hidden'},
                         {priors.anchor(record): priors.anchor(priors.newer(record)) for record in every if priors.newer(record)})
        self.assertEqual([anchor for anchor, _, row in found if 'class="versions"' in row], [priors.anchor(record) for record in every if record.version > 1])
        for file in priors.PRIORS:
            self.assertIn(file.rsplit('/', 1)[1], page.replace('<wbr>', ''))

    def test_every_prior_that_a_page_links_is_in_the_list(self):
        """The page says that it has all of them."""
        links = re.findall(r'href="(https://[^"]*/(?:[^"/]*ppi[^"/]*|regMat[^"/]*|[^"/]*motif[^"/]*))"',
                           read('grandapp', 'templates', 'downloads.html') + read('grandapp', 'templates', 'download.html'))
        self.assertGreater(len(links), 10)
        self.assertEqual([address for address in links if not priors.prior(address)], [])

    def test_the_downloads_page_has_the_version_of_each_file(self):
        text = read('grandapp', 'templates', 'downloads.html')
        rows = [row for row in re.findall(r'<tr>.*?</tr>', text, re.S) if '<th' not in row]
        for row in rows:
            version, month, year, _, told = re.search(r'<td class="text-nowrap">(?:<button type="button" class="versions" aria-expanded="false">)?(\d) · ([A-Z][a-z]{2}) (20\d\d)(</button><template>\{% history (.*?) %\}</template>)?</td>\s*<td><a href=', row).groups()
            months = re.findall(r"'(20\d\d-\d\d)'", told or '')
            # Its history starts with the month of the cell, has one for each version and says what changed with each but the first.
            self.assertEqual(len(months), int(version) if int(version) > 1 else 0, row)
            self.assertEqual(months[:1], [datetime.datetime.strptime(month + year, '%b%Y').strftime('%Y-%m')] if months else [], row)
            self.assertEqual(len(re.findall("'[A-Z][^']*[.]'", told or '')), max(len(months) - 1, 0), row)
        tag = template.Template("{% load entries %}{% history '2027-03' 'Gene symbols.' '2026-12' 'Computed again.' '2021-01' %}").render(template.Context())
        self.assertEqual(self.rows(tag)[1:], [['3 · March 2027', 'Gene symbols.'], ['2 · December 2026', 'Computed again.'], ['1 · January 2021', 'First version']])

    def test_the_check_of_the_files(self):
        """It is satisfied with the files of the records, and names one that was written over."""
        record, day = priors.MOTIFS[0], datetime.date(2021, 5, 3).isoformat()
        network = mock.Mock(network=BUCKET + 'panda_ACC.csv', kind='aggregate', version_date=day)
        files = dict({priors.address(file): (one.etag, day) for file, one in priors.PRIORS.items()}, **{network.network: ('x', day)})
        with mock.patch.object(networks, 'everything', return_value=[network]), mock.patch.object(check_versions, 'said', lambda session, address: files[address]):
            out = io.StringIO()
            call_command('check_versions', stdout=out)
            self.assertEqual(out.getvalue().split()[0], str(len(priors.PRIORS) + 1))
            files[network.network], files[priors.address(record.files[0])] = ('x', '2026-12-31'), ('other', day)
            with self.assertRaises(CommandError) as raised:
                call_command('check_versions')
        self.assertIn('2 of %d files' % (len(priors.PRIORS) + 1), str(raised.exception))
        self.assertIn('panda_ACC.csv: changed on 2026-12-31, after its version of 2021-05-03', str(raised.exception))


class Precision(SimpleTestCase):
    def test_the_badge(self):
        self.assertIn('bg-success">S<', entries.precision(models.Tissuelanding(precision='S')))
        self.assertIn('bg-primary">D<', entries.precision(models.Celllanding()))
        self.assertIn('bg-success">S<', entries.precision(models.Druglanding()))

    def test_the_pages_take_it_from_the_entry(self):
        for page, tables in (('tissueslanding', 1), ('cancerlanding', 1), ('celllanding', 2), ('drugslanding', 1)):
            text = read('grandapp', 'templates', page + '.html')
            self.assertEqual(len(re.findall(r'\{% precision \w+ %\}', text)), tables, page)
            self.assertNotRegex(text, r'badge rounded-pill bg-\w+">\s*[SD]\s*<', page)

    def test_the_code_computes_in_the_precision_of_the_entries(self):
        """What migration 0285 calls single is single in the scripts behind the Code buttons, and the others are not."""
        folder = ('src', 'builddbDf')
        for script in (('cancer', 'bonobo', 'reproduceBonoboBreast.py'), ('tissues', 'reproduceBonoboThyroid.py')):
            self.assertIn("precision='single'", read(*folder, *script))
        self.assertRegex(read(*folder, 'reproduceLungNetworks.py'), r"'--precision', choices=\['double', 'single'\], default='single'")
        matlab = read(*folder, 'reproduceGrandNetwork.m')
        self.assertEqual(matlab.count("'cpu', 'double', 0)") + matlab.count("1, 'double', 1, 1)"), 2)
        self.assertNotRegex(matlab, r"'single'|\bsingle\(")
        cells = json.loads(read(*folder, 'drugs', 'reproduceDrugNetwork.ipynb'))['cells']
        code = '\n'.join(''.join(cell['source']) for cell in cells if cell['cell_type'] == 'code')
        self.assertRegex(code, r"(?m)^precision = 'float32'")

    def test_the_links_of_the_lung_entries_name_the_script_that_computes_in_single_precision(self):
        migration = importlib.import_module('grandapp.migrations.0285_precision')
        self.assertEqual({len(re.search(r'/blob/([0-9a-f]+)/', address).group(1)) for address in (migration.BEFORE, migration.AFTER)}, {40})
        self.assertNotEqual(migration.BEFORE, migration.AFTER)


class Methods(SimpleTestCase):
    def test_each_method_of_a_name_leads_to_its_page(self):
        link = entries.methods('PANDA-LIONESS')
        self.assertEqual(re.findall(r'href="([^"]+)"[^>]*>(\w+)</a>', link),
                         [('https://netzoo.github.io/zooanimals/panda/panda/', 'PANDA'), ('https://netzoo.github.io/zooanimals/ss/lioness/', 'LIONESS')])
        self.assertIn('</a>-<a ', link)

    def test_other_names_stay_text_and_are_escaped(self):
        self.assertEqual(entries.methods('Pearson'), 'Pearson')
        self.assertEqual(entries.methods('<b>'), '&lt;b&gt;')

    def test_the_rows_of_the_downloads_page(self):
        self.assertEqual(re.sub(r'<a [^>]*>(\w+)</a>', r'[\1]', entries.methodsofrows(
            '<td>Lung · GTEx · PANDA-LIONESS · networks</td><td>Lung_PANDA.csv</td><td>Colon cancer · TCGA · PANDA (netZooM 0.1) · network</td><td>LCL · GTEx · Pearson · network matched to EGRET</td>')),
            '<td>Lung · GTEx · [PANDA]-[LIONESS] · networks</td><td>Lung_PANDA.csv</td><td>Colon cancer · TCGA · [PANDA] (netZooM 0.1) · network</td><td>LCL · GTEx · Pearson · network matched to [EGRET]</td>')
        page = self.client.get('/downloads/').content.decode()
        rows = re.findall(r'<td>([^<·]*? · .*?)</td>', page)
        self.assertGreaterEqual(len(rows), 80)                          # in the two tables
        for row in rows:
            self.assertNotRegex(re.sub(r'<a .*?</a>', '', row), r'\b(%s)\b' % '|'.join(entries.PAGES), row)

    def test_no_page_leads_to_an_address_of_the_website_that_forwards(self):
        known = {entries.NETZOO + page for page in entries.PAGES.values()}
        folder = os.path.join(settings.BASE_DIR, 'grandapp', 'templates')
        for root, _, files in os.walk(folder):
            for name in files:
                if name.endswith('.html'):
                    path = os.path.relpath(os.path.join(root, name), folder)
                    text = read('grandapp', 'templates', path)
                    self.assertLessEqual(set(re.findall(re.escape(entries.NETZOO) + r'[\w/]*', text)), known, path)
                    if re.search(r"\|\s*methods\b|\{% (?:priorsource|precision|filter methodsofrows) ", text):
                        self.assertRegex(text, r'\{% load [^%]*\bentries\b', path)


class MicroRNAs(SimpleTestCase):
    """The targeting page of a network whose regulators are microRNAs calls them so."""

    def setUp(self):
        self.enterContext(mock.patch.object(networks, 'ofPage', return_value=None))     # the version of the network, from the database

    def page(self, slug):
        return loader.render_to_string('networksagg.html', views._networkPage(slug, views.mapObjectkey(slug)))

    def words(self, page):
        shown = re.sub(r'<script\b.*?</script>|<!--.*?-->', ' ', page, flags=re.S)
        return ' '.join(re.sub(r'<[^<>]*>', ' ', shown).split()), shown

    def test_the_network_of_mirnas(self):
        words, page = self.words(self.page('mirnadragon'))
        self.assertIn('miRNA Targeting score', words)
        self.assertNotIn('TF Targeting score', words)
        # the enrichment tool knows TFs only
        self.assertRegex(page, r'<button[^>]*\bid="btnenrich"[^>]*\bdisabled\b')

    def test_the_charts_and_the_guided_tour(self):
        """Their words come from the scripts, which read `regulator`: it has to be there before them."""
        self.assertTrue(views._mirna('Lung_miRanda_PUMA'))
        for slug, regulator in (('mirnadragon', 'miRNA'), ('ACC', 'TF')):
            page = self.page(slug)
            where = page.index("var regulator = '%s';" % regulator)
            for script in ('tourenrich', 'bartar'):
                self.assertLess(where, page.index('js/%s.js' % script), slug)
                self.assertIn('window.regulator', read('static', 'js', script + '.js'))
            self.assertEqual(json.loads(views._networkPage(slug, views.mapObjectkey(slug))['tftarscore']), [{'TF': regulator, 'tar': 1}])

    def test_a_network_of_tfs(self):
        words, page = self.words(self.page('ACC'))
        self.assertIn('TF Targeting score', words)
        self.assertNotIn('miRNA Targeting score', words)
        self.assertRegex(page, r'<button[^>]*\bid="btnenrich"')
        self.assertNotRegex(page, r'<button[^>]*\bid="btnenrich"[^>]*\bdisabled\b')


class KeptResults(SimpleTestCase):
    """The results of the two analysis tools: a new one takes the place of the oldest."""

    def keep(self, place, others=(), drawn=(), tables=None, **summary):
        written = {}

        def table(model):
            rows = mock.Mock(name=model.__name__)
            rows.filter.return_value.delete.side_effect = lambda: written.setdefault(model, ['emptied'])
            rows.bulk_create.side_effect = lambda made: written.setdefault(model, []).extend(made)
            return mock.patch.object(model, 'objects', rows)

        with contextlib.ExitStack() as stack:
            objects = {model: stack.enter_context(table(model)) for model in results.TABLES}
            params = stack.enter_context(mock.patch.object(models.Params, 'objects'))
            params.exclude.return_value.values_list.return_value = list(others)
            stack.enter_context(mock.patch.object(results.transaction, 'atomic', contextlib.nullcontext))
            stack.enter_context(mock.patch.object(usage, 'next_result_slot', return_value=place))
            stack.enter_context(mock.patch.object(results.random, 'randint', side_effect=drawn))
            query = results.keep(tables or {}, **summary)
        for rows in objects.values():
            rows.filter.assert_called_once_with(nuser=place)
        return query, written, params

    def test_the_rows_of_a_result_take_the_place_of_the_oldest(self):
        rows = [{'disease': 'Asthma', 'count': 3, 'intersect': 1, 'pval': .1, 'qval': .2, 'logpval': 1.}, {'disease': 'Gout', 'count': 4, 'intersect': 0, 'pval': 1., 'qval': 1., 'logpval': 0.}]
        query, written, params = self.keep(7, drawn=[411], tables={models.Gwas: rows}, genesup='2')
        self.assertEqual(query, 411)
        self.assertEqual([(row.idd, row.nuser, row.query, row.disease) for row in written[models.Gwas][1:]], [(1, 7, 411, 'Asthma'), (2, 7, 411, 'Gout')])
        # what the result has nothing for is emptied: the pages of a number never show the rows of an older result
        self.assertTrue(all(written[model] == ['emptied'] for model in results.TABLES if model is not models.Gwas))
        (_, asked) = params.update_or_create.call_args
        self.assertEqual((asked['id'], asked['defaults']['query'], asked['defaults']['genesup'], asked['defaults']['own']), (7, 411, '2', ''))

    def test_the_number_of_a_result_is_that_of_no_other(self):
        self.assertEqual(self.keep(0, others=[5, 6], drawn=[5, 6, 5, 8])[0], 8)

    def test_a_hundred_places_are_used_in_turn(self):
        self.assertEqual(usage.N_RESULT_SLOTS, 100)
        with mock.patch.object(usage, 'increment', side_effect=[99, 100, 101]):
            self.assertEqual([usage.next_result_slot() for _ in range(3)], [99, 0, 1])


class GwasLibrary(SimpleTestCase):
    def test_a_trait_has_one_set_for_each_ancestry(self):
        with open(os.path.join(settings.BASE_DIR, views.GWAS_LIBRARY), newline='') as handle:
            sets = list(csv.DictReader(handle))
        self.assertEqual(len(sets), 170)
        self.assertEqual(len({(row['Trait'], row['Ancestry']) for row in sets}), 170)
        self.assertEqual({row['Ancestry'] for row in sets}, set(views.GWAS_ANCESTRIES))
        for row in sets:
            tfs = row['TFs'].split(',')
            self.assertEqual((len(tfs), len(set(tfs))), (int(row['Count']),) * 2, row['Trait'])

    def test_the_result_page_names_the_ancestry(self):
        self.assertEqual(views.gwasName({'disease': 'C-reactive protein', 'ancestry': 'European'}), 'C-reactive protein (European)')

    def test_the_documentation_of_the_api_has_it(self):
        from . import api_views
        self.assertEqual(api_views._TFENRICHMENT_EXAMPLE['gwas'][0]['ancestry'], 'European')
        self.assertIn('ancestry', json.dumps(api_views._TFENRICHMENT_ANSWER, default=dict))


class CellBubbles(SimpleTestCase):
    """The bubbles of the cell lines page."""

    def test_every_bubble_searches_the_table_for_a_word_of_its_own(self):
        rows = list(csv.DictReader(io.StringIO(read('static', 'js', 'cellbubbles.csv'))))
        self.assertEqual([row['cancer'] for row in rows], ['Cancer cells', 'Normal cells', 'Genotype-specific', 'Cancer miRNA'])
        self.assertTrue(all(row['search'] for row in rows))
        self.assertTrue(all(float(row[number]) > 0 for row in rows for number in ('samples', 'genes', 'tfs')))
        script, page = read('static', 'js', 'bubbleChartcells.js'), read('grandapp', 'templates', 'cell.html')
        self.assertIn('.search', script)
        self.assertIn('js/cellbubbles.csv', page + script)

    def test_the_genotype_specific_networks_of_the_list_are_those_the_bubble_searches_for(self):
        migration = importlib.import_module('grandapp.migrations.0287_genotype_specific')
        self.assertEqual(sorted(migration.BOTH + migration.ONLY), ['GM12878', 'IPSC', 'IPSC-Cardiomyocyte', 'K562', 'LCL'])
        self.assertTrue(networks.genotypeSpecific(models.Celllanding(tool='EGRET')))
        self.assertFalse(networks.genotypeSpecific(models.Celllanding(tool='LIONESS')))


class PancreasSizes(SimpleTestCase):
    def test_the_file_of_the_migration(self):
        with open(importlib.import_module('grandapp.migrations.0288_pancreas_sizes').SIZES, newline='') as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len({row['sample'] for row in rows}), 193)
        self.assertEqual({row['MB'] for row in rows}, {'146', '147', '148'})


class Documentation(SimpleTestCase):
    """/redoc/: every endpoint says what it does, and the field at the top of the page searches them."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.spec = json.loads(cls.client_class().get('/redoc/', {'format': 'openapi'}).content)

    def test_every_endpoint_has_a_title_and_words(self):
        operations = {(path, method): operation for path, methods in self.spec['paths'].items() for method, operation in methods.items() if method in ('get', 'post')}
        self.assertGreaterEqual(len(operations), 13)
        for path, operation in operations.items():
            self.assertTrue(operation.get('summary', '').strip(), path)
            self.assertTrue(operation.get('description', '').strip(), path)
            self.assertTrue(operation['operationId'] and operation['tags'], path)        # the address of its part of the page

    def test_the_page_has_the_field_and_its_script(self):
        page = self.client.get('/redoc/', HTTP_ACCEPT='text/html').content.decode()
        self.assertIn('id="apisearch"', page)
        self.assertRegex(page, r'<script[^>]*src="[^"]*js/apisearch\.js\?v=\d+"')
        script = read('static', 'js', 'apisearch.js')
        self.assertIn('format=openapi', script)
        self.assertIn('/operation/', script)


class PreparingANetwork(SimpleTestCase):
    """The help on the files of a new network: its table is one GRAND reads."""

    def test_the_table_and_the_code_of_the_page(self):
        page = read('grandapp', 'templates', 'help.html')
        self.assertEqual(page.count('id="prepare"'), 1)
        section = page[page.index('id="prepare"'):page.index('id="navigation"', page.index('id="prepare"'))]
        table, code = (html.unescape(block) for block in re.findall(r'<pre><code>\n(.*?)</code></pre>', section, re.S))
        table = '\n'.join(line.strip() for line in table.strip().splitlines())
        network = pd.read_csv(io.StringIO(table), index_col=0)
        self.assertEqual((list(network.index), list(network.columns)), (['AHR', 'AIRE'], ['A1BG', 'A1CF', 'A2M']))
        # "Upload your network" takes it, which is how the page says to check a file
        uploaded = uploads.parse(io.BytesIO(table.encode()), len(table))
        self.assertEqual((list(uploaded.index), list(uploaded.columns)), (list(network.index), list(network.columns)))
        compile('\n'.join(line[4:] for line in code.splitlines()), 'help.html', 'exec')
        self.assertIn("key='lioness'", code)              # the key of the files the site serves
        self.assertIn("astype('float32')", code)
