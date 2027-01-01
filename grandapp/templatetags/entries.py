"""{% load entries %}: the cells that the tables of networks have in common.

    {{ tissue.tool|methods }}         PANDA-LIONESS, where each name leads to the page of the method on the netZoo website
    {% filter methodsofrows %}        the same in the rows between it and {% endfilter %} that describe a file
    {% priorsource tissue 'ppi' %}    the link to the database a prior was made from; its pop-up says which version
    {% precision tissue %}            S or D, the precision the tool was run with
    {% version tissue %}              the cell of the version of the networks; its pop-up says which motif and PPI they were
                                      built from, and a click on it opens the version history
    {% history '2027-03' 'Same as version 2, with gene symbols.' '2026-12' 'Computed again.' '2021-01' %}
                                      the version history of a file
"""
import datetime
import itertools
import re

from django import template
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from grandapp import filelabels, networks, priors

register = template.Library()

# The page of each method on the netZoo website.
NETZOO = 'https://netzoo.github.io/zooanimals/'
PAGES = {'PANDA': 'panda/panda/', 'PUMA': 'panda/puma/', 'OTTER': 'panda/otter/', 'EGRET': 'panda/egret/',
         'LIONESS': 'ss/lioness/', 'BONOBO': 'ss/bonobo/', 'DRAGON': 'dragon/'}


def linked(method):
    if method not in PAGES:
        return method
    return format_html('<a href="{}{}" class="text-decoration-none" target="_blank">{}</a>', NETZOO, PAGES[method], method)


@register.filter
def methods(tool):
    return format_html_join('-', '{}', ((linked(method),) for method in tool.split('-')))


@register.filter
def methodsofrows(rows):
    """The rows of the Downloads page: their first cell is "Lung · GTEx · PANDA-LIONESS · single-sample networks"."""
    name = re.compile(r'\b(?:%s)\b' % '|'.join(PAGES))
    return mark_safe(re.sub(r'<td>[^<>]* · [^<>]*', lambda cell: name.sub(lambda method: linked(method[0]), cell[0]), rows))


@register.simple_tag
def priorsource(entry, link):
    """`link` is the field with the address of the prior: 'ppi' or 'motif'.  A file that priors.py does not know has the
    link of its entry, if there is one, and no pop-up."""
    address = getattr(entry, link)
    source, name = priors.source(address), priors.name(address)
    if source:
        return format_html(
            '<a href="{}" target="_blank" aria-label="{}" data-bs-toggle="popover" data-bs-trigger="hover" data-bs-placement="top"'
            ' data-bs-animation="false" title="{}" data-bs-content="{}"><i class="fas fa-link"></i></a>',
            source.address, name, name, priors.about(address))
    source = getattr(entry, link + 'Link', '')
    if source in filelabels.NOTHING:
        return ''
    return format_html('<a href="{}" target="_blank" title="{}"><i class="fas fa-link"></i></a>',
                       source, filelabels.fileLabel(entry, link + 'Link', apart=filelabels.apart(entry)))


@register.simple_tag
def precision(entry):
    return format_html('<span class="badge rounded-pill bg-{}">{}</span>', 'success' if entry.precision == 'S' else 'primary', entry.precision)


def month(day, form='%B %Y'):
    """'December 2026' for a date, or for the text of a day or of a month: '2026-12-18', '2026-12'."""
    return datetime.date.fromisoformat(str(day)[:7] + '-01').strftime(form)


@register.simple_tag
def dated(version, day):
    """'2 · December 2026'."""
    return ' · '.join([str(version)] + ([month(day)] if day else []))


def ofTargets(entry):
    """Whether the regulation prior of an entry is one of miRNA targets."""
    return filelabels.regulator(entry) == 'miRNA' and priors.motif(entry) is not None


def built(entry):
    """What an entry was built from, in two lines: 'Motif: CIS-BP build 2.00, discrete' and 'PPI: STRING version 11.5'."""
    motif = priors.motif(entry)
    said = priors.words(motif)
    if priors.prior(getattr(entry, 'motif2', '')):
        said += ', one for men and one for women'
    if motif and priors.newer(motif):
        said += ' (version %d is available)' % priors.newer(motif).version
    return ['%s: %s' % ('miRNA targets' if ofTargets(entry) else 'Motif', said),
            'PPI: %s' % priors.words(priors.prior(entry.ppi))]


@register.filter
def underscores(name):
    """The name of a file that a narrow column may break after its underscores."""
    return format_html_join(mark_safe('_<wbr>'), '{}', ((part,) for part in name.split('_')))


@register.inclusion_tag('partials/versioncell.html')
def version(entry):
    return {'entry': entry, 'added': month(entry.versionDate, '%b %Y') if entry.versionDate else '', 'built': '<br>'.join(built(entry)),
            'versions': networks.versions(entry)}


@register.inclusion_tag('partials/history.html')
def history(*told):
    """The versions of a file of the Downloads page, the last one first: the month of each and what changed with it, and the month
    of the first."""
    versions = list(itertools.zip_longest(told[::2], told[1::2]))
    return {'versions': [{'version': len(versions) - place, 'date': month, 'change': change} for place, (month, change) in enumerate(versions)]}


@register.simple_tag
def networkprior(address):
    """The prior at an address, as a link to its row in the page of priors."""
    record = priors.prior(address)
    if not record:
        return priors.words(None)
    newer = priors.newer(record)
    return format_html('<a href="{}#{}" class="text-decoration-none">{}</a>{}', reverse('priors'), priors.anchor(record), priors.words(record),
                       ' (version %d is available)' % newer.version if newer else '')
