"""Compares the versions of the site with the files of the bucket: a file that was written over has to become a new version
(src/builddbDf/README.md, Versions).  It only reads.

    python manage.py check_versions

A prior is compared by its ETag, an aggregate network by its date, which cannot be later than the date of its version.
"""
import concurrent.futures
import email.utils

import requests
from django.core.management.base import BaseCommand, CommandError

from grandapp import networks, priors


def said(session, address):
    """The ETag and the day of a file, or the error."""
    answer = session.head(address, timeout=30)
    answer.raise_for_status()
    return answer.headers['ETag'].strip('"'), email.utils.parsedate_to_datetime(answer.headers['Last-Modified']).date().isoformat()


class Command(BaseCommand):
    help = 'Compare the versions of the priors and of the aggregate networks with the files of the bucket.'

    def handle(self, *args, **options):
        checks = [(priors.address(file), record.etag, None) for file, record in priors.PRIORS.items()]
        checks += [(network.network, None, network.version_date) for network in networks.everything() if network.kind == 'aggregate']

        def compare(check):
            address, etag, day = check
            try:
                now, changed = said(session, address)
            except requests.RequestException as error:
                return '%s: %s' % (address, error)
            if etag and now != etag:
                return '%s: another file than the one of the record (ETag %s, not %s)' % (address, now, etag)
            if day and changed > day:
                return '%s: changed on %s, after its version of %s' % (address, changed, day)

        with requests.Session() as session, concurrent.futures.ThreadPoolExecutor(8) as pool:
            wrong = [line for line in pool.map(compare, checks) if line]
        if wrong:
            raise CommandError('\n'.join(['%d of %d files differ from their versions' % (len(wrong), len(checks))] + wrong))
        self.stdout.write('%d files are the versions the site gives' % len(checks))
