"""Writes grandapp/aggregatesizes.json: the size in MB of each aggregate network of the site.

The search page and /api/v1/networks/ say how large the files of a search are.  The tables of the samples hold the size
of every single-sample network; the landing tables hold none for the aggregate networks, so it is asked from the
bucket, without a download.  Run it from the folder of manage.py, with the Python of the site, when an aggregate network
is added or replaced:

    python src/builddbDf/aggregateSizes.py
"""
import concurrent.futures
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT  = os.path.join(ROOT, 'grandapp', 'aggregatesizes.json')


def megabytes(address):
    with urllib.request.urlopen(urllib.request.Request(address, method='HEAD'), timeout=60) as answer:
        return round(int(answer.headers['Content-Length']) / 1e6, 1)


def main():
    sys.path.insert(0, ROOT)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'granddb.settings')
    import django
    django.setup()
    from grandapp import networks
    addresses = sorted({entry.network for entry in networks.aggregates()})
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        sizes = {networks.path(address): size for address, size in zip(addresses, pool.map(megabytes, addresses))}
    with open(OUT, 'w', encoding='utf-8') as out:
        json.dump(sizes, out, indent=0, sort_keys=True)
        out.write('\n')
    print('%d networks, %.0f GB' % (len(sizes), sum(sizes.values()) / 1000))


if __name__ == '__main__':
    main()
