"""Tests of the scripts the server runs by the clock (src/server/)."""
import datetime
import gzip
import importlib.util
import io
import os
import sqlite3
import tempfile
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(settings.BASE_DIR, 'src', 'server', name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Bucket:
    """Stands for the bucket: keeps what it is given, or loses the last `lost` bytes of it."""
    def __init__(self, lost=0):
        self.files, self.lost = {}, lost

    def upload_file(self, path, bucket, key):
        with open(path, 'rb') as f:
            content = f.read()
        self.files[bucket, key] = content[:len(content) - self.lost]

    def head_object(self, Bucket, Key):
        return {'ContentLength': len(self.files[Bucket, Key])}


class Cloud:
    """Stands for the part of AWS that keeps the snapshots."""
    def __init__(self, snapshots):
        self.snapshots, self.deleted = snapshots, []

    def describe_volumes(self, Filters):
        assert Filters == [{'Name': 'attachment.instance-id', 'Values': ['i-1']}]
        return {'Volumes': [{'VolumeId': 'vol-1'}]}

    def create_snapshot(self, VolumeId, Description, TagSpecifications):
        self.created = VolumeId, {t['Key']: t['Value'] for t in TagSpecifications[0]['Tags']}
        return {'SnapshotId': 'new'}

    def describe_snapshots(self, OwnerIds, Filters):
        assert OwnerIds == ['self'] and [f['Name'] for f in Filters] == ['tag:made-by']
        return {'Snapshots': [s for s in self.snapshots if s['mark'] in Filters[0]['Values']]}

    def delete_snapshot(self, SnapshotId):
        self.deleted.append(SnapshotId)


class BackupTests(SimpleTestCase):
    def setUp(self):
        self.backup = load('backup')
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, 'db.sqlite3')
        db = sqlite3.connect(self.path)
        db.execute('create table network (name text)')
        db.executemany('insert into network values (?)', [('network %d' % i,) for i in range(5000)])
        db.commit()
        db.close()

    def test_the_copy_can_be_restored(self):
        bucket = Bucket()
        self.backup.copy_database(self.path, 'backups/site/db.gz', bucket)
        restored = self.path + '.restored'
        with open(restored, 'wb') as f:
            f.write(gzip.decompress(bucket.files['granddb', 'backups/site/db.gz']))
        db = sqlite3.connect(restored)
        self.assertEqual(db.execute('select count(*), max(name) from network').fetchone(), (5000, 'network 999'))
        db.close()

    def test_an_incomplete_or_damaged_copy_is_an_error(self):
        with self.assertRaises(RuntimeError):
            self.backup.copy_database(self.path, 'key', Bucket(lost=1))
        with open(self.path, 'r+b') as f:   # zeros over the middle of the file
            f.seek(os.path.getsize(self.path) // 2)
            f.write(bytes(20000))
        bucket = Bucket()
        with self.assertRaises((RuntimeError, sqlite3.DatabaseError)):
            self.backup.copy_database(self.path, 'key', bucket)
        self.assertEqual(bucket.files, {})

    def made(self, name, day, mark=None, state='completed'):
        return {'SnapshotId': name, 'StartTime': datetime.datetime(2026, 1, 1) + datetime.timedelta(days=day),
                'mark': mark or self.backup.MARK, 'State': state}

    def test_only_its_own_oldest_snapshots_are_deleted(self):
        cloud = Cloud([self.made('week%d' % i, 7 * i) for i in (3, 1, 7, 2, 5, 6, 4)]
                      + [self.made('by-hand', 1, mark='someone'), self.made('unfinished', 8, state='pending')])
        self.assertEqual(self.backup.weekly_snapshot(cloud, 'i-1', datetime.datetime(2026, 2, 26)),
                         ('new', ['week2', 'week1']))
        self.assertEqual(cloud.deleted, ['week2', 'week1'])
        self.assertEqual(cloud.created, ('vol-1', {'Name': 'grand-server-2026-02-26', 'made-by': self.backup.MARK}))

    def test_a_snapshot_is_due_after_a_week_or_when_the_last_one_failed(self):
        for last, due in [(self.made('week0', 0), False), (self.made('failed', 0, state='error'), True),
                          (self.made('of-someone', 0, mark='someone'), True)]:
            new, old = self.backup.weekly_snapshot(Cloud([last]), 'i-1', datetime.datetime(2026, 1, 7, 8))
            self.assertEqual((new, old), ('new' if due else None, []))
        new, old = self.backup.weekly_snapshot(Cloud([self.made('week0', 0)]), 'i-1', datetime.datetime(2026, 1, 8))
        self.assertEqual((new, old), ('new', []))


class CheckSiteTests(SimpleTestCase):
    def test_only_a_page_of_the_site_counts_as_an_answer(self):
        check = load('check_site')

        def page(content, status=200):
            answer = io.BytesIO(content)
            answer.status = status
            return answer
        for answer, expected in [(page(b'<title>GRAND</title>'), True), (page(b'Welcome to nginx!'), False),
                                 (page(b'GRAND', 502), False), (OSError('no answer'), False)]:
            with mock.patch('urllib.request.urlopen', side_effect=[answer]):
                self.assertIs(check.answers(), expected)
