"""{% load filelabels %}: the labels of grandapp/filelabels.py, for the links of the landing pages.

    <a href="{{ tissue.network }}" title="{% filelabel tissue 'network' %}">
    <a href="{{ sample.link }}" title="{% samplelabel sample.sample sample.link %}">

A link that holds only an icon takes its name from its title, for a pointer and for a screen reader.
"""
from django import template

from grandapp import filelabels

register = template.Library()


@register.simple_tag
def filelabel(entry, link, address=None):
    return filelabels.fileLabel(entry, link, address, filelabels.apart(entry))


@register.simple_tag
def entrylabel(entry):
    return filelabels.entryLabel(entry, filelabels.apart(entry))


@register.simple_tag
def samplelabel(sample, address, holds='network'):
    return filelabels.sampleLabel(sample, address, holds)
