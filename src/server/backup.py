"""Daily backup of GRAND, run by cron on the server (notes.md, "Backups").

Every day: a copy of the two databases, in backups/site/ of the bucket granddb. That folder is
private, and a rule of the bucket deletes each copy after 90 days.
Once a week: a snapshot of the whole disk of the server. The last five are kept.

A run that fails says so in ~/backup.log and is made up for the next day. When two days pass without a
complete run, an alarm sends an email.
"""
import datetime
import gzip
import os
import shutil
import sqlite3
import tempfile
import urllib.request

SITE = '/home/ubuntu/granddb'
DATABASES = ['db.sqlite3', 'stats.sqlite3']
BUCKET, FOLDER = 'granddb', 'backups/site/'
REGION, MARK, KEEP = 'us-east-1', 'grand-weekly-snapshot', 5


def copy_database(path, key, s3):
    """Copies a database to the bucket. The copy is whole even if the site writes at that moment; it is
    checked before it leaves, and its size once it is there."""
    with tempfile.TemporaryDirectory() as folder:
        copy = os.path.join(folder, 'copy')
        source, target = sqlite3.connect('file:%s?mode=ro' % path, uri=True), sqlite3.connect(copy)
        source.backup(target)
        state = target.execute('pragma quick_check').fetchone()[0]
        source.close()
        target.close()
        if state != 'ok':
            raise RuntimeError('%s: %s' % (path, state))
        with open(copy, 'rb') as whole, gzip.open(copy + '.gz', 'wb', 6) as packed:
            shutil.copyfileobj(whole, packed)
        size = os.path.getsize(copy + '.gz')
        s3.upload_file(copy + '.gz', BUCKET, key)
        if s3.head_object(Bucket=BUCKET, Key=key)['ContentLength'] != size:
            raise RuntimeError('%s is not complete in the bucket' % key)
    return size


def this_machine():
    """The identifier of this server, which AWS tells every server at a fixed address."""
    base = 'http://169.254.169.254/latest/'
    ask = urllib.request.Request(base + 'api/token', method='PUT', headers={'X-aws-ec2-metadata-token-ttl-seconds': '60'})
    token = urllib.request.urlopen(ask, timeout=5).read().decode()
    ask = urllib.request.Request(base + 'meta-data/instance-id', headers={'X-aws-ec2-metadata-token': token})
    return urllib.request.urlopen(ask, timeout=5).read().decode()


def weekly_snapshot(ec2, machine, now):
    """Takes a snapshot of the disk of this server when the last one is a week old, and deletes the oldest
    ones. Only snapshots that carry this script's mark count, and only they are ever deleted."""
    ours = ec2.describe_snapshots(OwnerIds=['self'], Filters=[{'Name': 'tag:made-by', 'Values': [MARK]}])['Snapshots']
    ours = sorted((s for s in ours if s['State'] != 'error'), key=lambda s: s['StartTime'], reverse=True)
    if ours and now - ours[0]['StartTime'] < datetime.timedelta(days=6, hours=12):
        return None, []
    disk = ec2.describe_volumes(Filters=[{'Name': 'attachment.instance-id', 'Values': [machine]}])['Volumes'][0]['VolumeId']
    tags = [{'Key': 'Name', 'Value': now.strftime('grand-server-%Y-%m-%d')}, {'Key': 'made-by', 'Value': MARK}]
    new = ec2.create_snapshot(VolumeId=disk, Description='GRAND server, weekly',
                              TagSpecifications=[{'ResourceType': 'snapshot', 'Tags': tags}])['SnapshotId']
    old = [s['SnapshotId'] for s in ours if s['State'] == 'completed'][KEEP:]
    for name in old:
        ec2.delete_snapshot(SnapshotId=name)
    return new, old


def main():
    import boto3
    now = datetime.datetime.now(datetime.timezone.utc)
    day = now.strftime('%Y-%m-%d')
    s3 = boto3.client('s3')
    for name in DATABASES:
        key = '%s%s-%s.sqlite3.gz' % (FOLDER, name.split('.')[0], day)
        size = copy_database(os.path.join(SITE, name), key, s3)
        print(day, 's3://%s/%s' % (BUCKET, key), '%.1f MB' % (size / 1e6), flush=True)
    new, old = weekly_snapshot(boto3.client('ec2', region_name=REGION), this_machine(), now)
    if new:
        print(day, 'snapshot', new, '| deleted:', ' '.join(old) or 'none', flush=True)
    # an alarm goes off when this message does not come for two days
    boto3.client('cloudwatch', region_name=REGION).put_metric_data(
        Namespace='GRAND', MetricData=[{'MetricName': 'BackupDone', 'Value': 1}])


if __name__ == '__main__':
    main()
