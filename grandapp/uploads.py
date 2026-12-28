"""The networks visitors upload on the "Upload your network" page.

A file is read once, when it arrives.  It has to be a table of numbers with the regulators in the
rows and the genes in the columns; anything else is turned down with a sentence that says what was
found in it.  What the server keeps is the table in NumPy's format (tables.py), in a folder of its
own and under a name it chose: the requests that follow read it in a fraction of a second, and
nothing lands on the disk under a name, or with a content, that a visitor picked.

An upload is reached through a number that cannot be guessed.  It is deleted
settings.GRAND_UPLOAD_DAYS days after it arrived, and sooner, oldest first, when the uploads
together take more than settings.GRAND_UPLOAD_MAX_GB."""
import datetime
import os
import secrets
import time

import numpy as np
import pandas as pd
from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.utils import timezone

from . import tables
from .models import Document

FOLDER       = 'networks'    # inside MEDIA_ROOT
LARGEST      = 500 * 2 ** 20 # bytes in a file: the 500 megabytes the page announces
LONGEST_NAME = 200           # characters in the name of a regulator or of a gene
SEPARATORS   = (',', '\t', ';')
EXPECTED     = ('GRAND reads a table with one regulator per row and one gene per column: regulator '
                'names in the first column, gene names in the first row and numbers everywhere '
                'else, separated by commas.')


class BadNetwork(Exception):
    """The file holds no network; the message is written for the visitor."""


def parse(handle, size):
    """The network in a file opened for reading bytes.  Raises BadNetwork when there is none."""
    if not size:
        raise BadNetwork('The file is empty.')
    if size > LARGEST:
        raise BadNetwork('The file is larger than %d megabytes.' % (LARGEST // 2 ** 20))
    handle.seek(0)
    start = handle.read(65536)
    handle.seek(0)
    if start[:4] == b'PK\x03\x04' or start[:8] == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':
        raise BadNetwork('This is an Excel workbook or a zip archive, which GRAND does not read. '
                         'Save the table as CSV and upload that file.')
    if start[:2] == b'\x1f\x8b':
        raise BadNetwork('This file is compressed. Upload the table itself, as CSV.')
    if start[:2] in (b'\xff\xfe', b'\xfe\xff'):
        raise BadNetwork('This file is saved as UTF-16 ("Unicode text"). Save the table as CSV (UTF-8) and upload that file.')
    if b'\x00' in start:
        raise BadNetwork('This is not a text file. ' + EXPECTED)
    lines     = start.decode('utf-8-sig', 'replace').lstrip('\r\n').splitlines() or ['']
    separator = max(SEPARATORS, key=lines[0].count)     # commas, when the counts are equal
    if lines[0].count(separator) == 0:
        raise BadNetwork('The first line of the file holds a single name, so there are no columns. '
                         + EXPECTED)
    table = _read(handle, separator, '.')
    if table.shape[0] == 0 or table.shape[1] == 0:
        raise BadNetwork('The file holds no numbers. ' + EXPECTED)
    numeric = [pd.api.types.is_numeric_dtype(kind) for kind in table.dtypes]
    if not all(numeric) and separator != ',':
        # A spreadsheet set to a language that writes 0,5 for a half separates with semicolons.
        commas = _read(handle, separator, ',')
        if all(pd.api.types.is_numeric_dtype(kind) for kind in commas.dtypes):
            table, numeric = commas, [True] * commas.shape[1]
    if not all(numeric):
        if table.shape[1] <= 3 and _names(table.iloc[:, 0]):    # source, target, and a weight or a kind of edge
            raise BadNetwork('This looks like a list of edges, with one edge per line. ' + EXPECTED)
        column  = table.iloc[:, numeric.index(False)]
        text    = column[pd.to_numeric(column, errors='coerce').isna() & column.notna()]
        example = ': "%s" in row "%s"' % (str(text.iloc[0])[:60], str(text.index[0])[:60]) if len(text) else ''
        raise BadNetwork('Column "%s" holds text where GRAND expects a number%s. '
                         % (str(column.name)[:60], example) + EXPECTED)
    if not table.notna().any().any():
        raise BadNetwork('The file holds no numbers. ' + EXPECTED)
    if np.isinf(table.to_numpy(dtype='float64')).any():
        raise BadNetwork('The table holds infinite values, which GRAND can neither draw nor sum.')
    rows, columns = [str(name) for name in table.index], [str(name) for name in table.columns]
    if max(len(name) for name in rows + columns) > LONGEST_NAME:
        raise BadNetwork('A name in the file is more than %d characters long. ' % LONGEST_NAME + EXPECTED)
    corner        = table.index.name
    table         = table.astype('float64')
    table.index   = pd.Index(rows, name=corner)
    table.columns = pd.Index(columns)
    return table


def _names(column):
    """Whether a column holds names: text of which nothing reads as a number, written with a point
    or with a comma."""
    text = column.dropna().astype(str)
    return len(text) > 0 and bool(pd.to_numeric(text.str.replace(',', '.', regex=False), errors='coerce').isna().all())


def _read(handle, separator, decimal):
    handle.seek(0)
    try:
        return pd.read_csv(handle, index_col=0, sep=separator, decimal=decimal, encoding='utf-8-sig')
    except UnicodeDecodeError:
        raise BadNetwork('The file is not plain text in UTF-8. ' + EXPECTED)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, ValueError) as problem:
        raise BadNetwork('The file could not be read as a table (%s). ' % str(problem)[:160].strip()
                         + EXPECTED)


def keep(table, name):
    """Store an uploaded network and return its record."""
    expire()
    while True:
        number = 10 ** 17 + secrets.randbelow(9 * 10 ** 17)
        if not Document.objects.filter(idd=number).exists():
            break
    relative = '%s/%d.npz' % (FOLDER, number)
    path     = os.path.join(settings.MEDIA_ROOT, relative)
    tables.write(path, table)
    try:
        return Document.objects.create(idd=number, docfile=relative, name=os.path.basename(name)[:255],
                                       rows=table.shape[0], cols=table.shape[1])
    except BaseException:
        _remove(path)
        raise


def find(number):
    """The record of the upload with this number (as the address gives it), or None when there is no
    such upload on the server."""
    number = str(number)
    if not number.isdigit() or len(number) > 18:
        return None
    record = Document.objects.filter(idd=int(number)).order_by('-id').first()
    return record if record is not None and _path(record) else None


def table(record):
    """The network of an upload.  Files from before uploads were converted on arrival are text, and
    are checked now as a new upload is; BadNetwork if one of them holds no network."""
    path = _path(record)
    if path.endswith('.npz'):
        return tables.read(path)
    with open(path, 'rb') as handle:
        return parse(handle, os.path.getsize(path))


def expire(now=None):
    """Delete the uploads that have had their time, the oldest ones while the uploads together take
    more room than they are allowed, and the files in the uploads' folder that no record names."""
    now = now or timezone.now()
    if settings.GRAND_UPLOAD_DAYS:
        limit = now - datetime.timedelta(days=settings.GRAND_UPLOAD_DAYS)
        for record in Document.objects.filter(uploaded__lt=limit):
            _delete(record)
    room, named = settings.GRAND_UPLOAD_MAX_GB * 1e9, set()
    for record in Document.objects.order_by('-uploaded', '-id'):         # newest first
        path  = _path(record)
        try:
            room -= os.path.getsize(path) if path else 0
        except OSError:
            path = None
        if settings.GRAND_UPLOAD_MAX_GB and room < 0:
            _delete(record)
        elif path:
            named.add(os.path.abspath(path))
    folder = os.path.join(settings.MEDIA_ROOT, FOLDER)
    if os.path.isdir(folder):
        for entry in os.scandir(folder):
            if os.path.abspath(entry.path) not in named and _age(entry.path) > 86400:
                _remove(entry.path)


def _path(record):
    """Where the file of an upload is; None when the record names no file that is on the disk."""
    try:
        path = record.docfile.path if record.docfile else None
    except (SuspiciousFileOperation, ValueError):
        return None
    return path if path and os.path.isfile(path) else None


def _delete(record):
    path = _path(record)
    if path:
        _remove(path)
    record.delete()


def _age(path):
    """Seconds since a file was written; 0 when it is not there (any more) or is no file."""
    try:
        return time.time() - os.path.getmtime(path) if os.path.isfile(path) else 0
    except OSError:
        return 0


def _remove(path):
    """Remove a file.  Two uploads may tidy up at the same moment, so it may already be gone."""
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
