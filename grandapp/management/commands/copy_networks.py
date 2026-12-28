"""Copy the networks of "Network comparison" to the server ahead of the first visitor.

    python manage.py copy_networks

The page keeps a copy of each aggregate network the first time it is asked for (grandapp/netcache.py),
which makes that first comparison wait for the download: 10 seconds or so per network.  This command
asks for each of the 64 networks of the comparison lists, and for the edges the motif supports, so
that every comparison is quick from the start.  A network whose copy is up to date is only checked,
so the command can be run again at any time, after a release or after files changed in the bucket.
About 10 GB and 10 minutes the first time."""
import time

from django.core.management.base import BaseCommand

from grandapp import views
from grandapp.forms import CompForm


class Command(BaseCommand):
    help = 'Copy the networks of "Network comparison" to the server (grandapp/netcache.py).'

    def handle(self, *args, **options):
        names, failed = [name for name, shown in CompForm.CHOICES4], 0
        for number, name in enumerate(names, 1):
            start = time.time()
            try:
                shape = '%d regulators by %d genes' % views.comparedNetwork(name).shape
            except Exception as problem:
                failed, shape = failed + 1, 'NOT READ: %s' % str(problem)[:150]
            self.stdout.write('%2d/%d  %-36s %s  (%.1f s)' % (number, len(names), name, shape, time.time() - start))
            self.stdout.flush()          # one line per network as it goes, also when the output is a file
        start = time.time()
        self.stdout.write('motif  %-36s %d edges  (%.1f s)'
                          % (views.COMPARISON_MOTIF, len(views.motifEdges(views.COMPARISON_MOTIF)), time.time() - start))
        if failed:
            self.stderr.write('%d of %d networks could not be read.' % (failed, len(names)))
