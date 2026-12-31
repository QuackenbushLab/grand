"""Template context shared by every page (release info, site notice, active menu)."""
from django.conf import settings

GITHUB_URL = 'https://github.com/QuackenbushLab/grand'

# First URL segment -> navigation bar section to highlight.
_NAV_SECTIONS = {
    '': 'home',
    'drugs': 'networks', 'cancers': 'networks', 'tissues': 'networks',
    'cell': 'networks', 'networks': 'networks', 'gene': 'networks', 'tf': 'networks',
    'search': 'search',
    'cluereg': 'analysis', 'disease': 'analysis', 'drugresult': 'analysis',
    'diseaseresult': 'analysis', 'ownnet': 'analysis', 'ownnetar': 'analysis',
    'upload': 'analysis', 'netcomp': 'analysis', 'cclemap': 'analysis',
    'downloads': 'downloads', 'download': 'downloads',
    'help': 'help',
    'about': 'about',
}


def site(request):
    first_segment = request.path.strip('/').split('/', 1)[0]
    version = settings.GRAND_VERSION
    return {
        'GRAND_VERSION': version,
        'GRAND_LAST_UPDATE': settings.GRAND_LAST_UPDATE,
        'GRAND_RELEASE_URL': '{}/releases/tag/{}'.format(GITHUB_URL, version),
        'GRAND_GITHUB_URL': GITHUB_URL,
        'SITE_NOTICE': getattr(settings, 'SITE_NOTICE', None),
        'nav_section': _NAV_SECTIONS.get(first_segment, ''),
    }
