"""{% load entries %}: the cells that the tables of networks have in common.

    {{ tissue.tool|methods }}         PANDA-LIONESS, where each name leads to the page of the method on the netZoo website
    {% filter methodsofrows %}        the same in the rows between it and {% endfilter %} that describe a file
    {% priorsource tissue 'ppi' %}    the link to the database a prior was made from; its pop-up says which version
    {% precision tissue %}            S or D, the precision the tool was run with
"""
import re

from django import template
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from grandapp import filelabels, priors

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
