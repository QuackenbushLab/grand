# Deploying (current setup)

Server: Ubuntu, nginx -> gunicorn (`/run/gunicorn.sock`), Python 3.8 virtualenv in `~/venv38`,
code in `~/granddb` (deployed with `git pull`). Packages: `requirements.txt`.
On a host built with "Fresh server (Ubuntu 24.04)" below, the virtualenv is `~/venv312` instead.

**Code update** (after pushing to GitHub `master`):

    cd ~/granddb && git pull --no-edit origin master
    ~/venv38/bin/python manage.py migrate
    ~/venv38/bin/python manage.py migrate --database=stats
    sudo systemctl restart gunicorn

**TF name aliases.** A query may give the current symbol of a gene a TF list still holds under an older one
(THAP12 for PRKRIR). The other names each list's names go by are asked of mygene.info on the first query after
the list changes and kept beside it in `src/cluereg/data/tfNames.csv.aliases.json` and
`src/diseaseEnr/TF_names_v_1.01.csv.aliases.json` (git-ignored, rebuilt on demand, 8 to 16 seconds). Delete
them to have them rebuilt.

**Copies kept on the server.** The pages that draw a network keep in `cache/` (git-ignored) what they would
otherwise fetch on every request: a copy of each network they have drawn (`cache/networks/`, at most
`GRAND_NETWORK_CACHE_GB` = 25 GB, the copies used longest ago make room), the edges each motif supports, the mean
expression of the expression tables, and the gene symbols mygene.info gave (`cache/gene_symbols.npz`, each name
asked again after 30 days). All of it is made again on demand, and a file replaced in the bucket is noticed and
read again, so the folder can be deleted at any time. To fill it ahead of the visitors, after a release or on a
new server:

    cd ~/granddb && ~/venv312/bin/python manage.py copy_networks

This copies the 64 networks of "Network comparison" and asks for the symbols of their genes: about 10 GB and
10 minutes the first time, a check of each file afterwards. Networks visitors upload are kept in `media/` for
`GRAND_UPLOAD_DAYS` = 30 days (`grandapp/uploads.py`).

**Data update** (`scp` of a new `db.sqlite3`): run the two `migrate` commands above, then restart gunicorn.

**CLUEreg data** are only partly in git. In git: `src/cluereg/data/sparse_cmapreg.npz` and `sparse_cmapregtf.npz`
(compound signatures). Git-ignored, on the server only: `src/cluereg/data/drugNamesAug.csv` and `drugNames.csv`
(compound list and annotations), the null tables `data/resDfTF.csv`, `resDfGene.csv`, `resDfTFTau.csv`,
`resDfGeneTau.csv` (12 GB) and the structure images `static/molcluereg/<compound>.svg`. All of them list the
compounds in the same order, one row or column per compound, so they are replaced together: copy the server-only
files, `git pull`, rebuild the null tables' line index, restart gunicorn. Replaced on 18 December 2026 by the
rebuilt database (19,812 compounds); the files in use until then are kept on the server in `~/cluereg_2019/`.

A CLUEreg query needs about a hundred rows of each null table, so it reads them through an index of where each
line starts, `data/resDf*.csv.lines.npz` (160 KB each, 16 seconds to build). It also needs every compound's
p-value, for the false discovery rate, and reads those from `data/resDfGene.csv.values.npy` and
`resDfTF.csv.values.npy`, the same numbers as float64 arrays (1.6 GB each, 4 minutes to build).
**Whenever a null table is replaced, build the index and the arrays again**, or the query falls back to reading
the whole 12 GB and to correcting over the compounds it shows:

    cd ~/granddb && ~/venv312/bin/python src/cluereg/lib/index_null_tables.py data
The usage counters ("gene sets analyzed so far", CLUEreg result slots) live in `stats.sqlite3`,
so replacing `db.sqlite3` no longer resets them. Never overwrite `stats.sqlite3`.

**Backups** (`src/server/backup.py`, run by cron at 08:17 UTC; its messages are in `~/backup.log`)

| what | how often | kept |
|---|---|---|
| the two databases | every day, in `backups/site/` of the bucket `granddb` (private) | 90 days |
| the whole disk of the server | once a week, as a snapshot named `grand-server-<date>` | the last five |
| files of the bucket that were deleted or replaced | always (the bucket is versioned) | 90 days |

To put a database back:

    cd ~ && DAY=2026-12-30
    ~/venv312/bin/python -c "import boto3; boto3.client('s3').download_file('granddb', 'backups/site/db-$DAY.sqlite3.gz', 'db.gz')"
    gunzip -c db.gz > db.sqlite3
    sudo systemctl stop gunicorn.socket gunicorn
    mv ~/granddb/db.sqlite3 ~/db.before.sqlite3 && mv db.sqlite3 ~/granddb/
    sudo systemctl start gunicorn.socket

To put a file of the bucket back, list its versions (`aws s3api list-object-versions --bucket granddb --prefix
<path of the file>`). For a deleted file, delete its delete marker (`aws s3api delete-object` with the marker's
`--version-id`). For a replaced one, copy the older version over it (`aws s3api copy-object --copy-source
'granddb/<path>?versionId=<id>'`; a file over 5 GB has to be downloaded and uploaded again).

To put the whole server back: in the EC2 console, make an image of the latest snapshot, start an instance from
it with the type, key pair and security group of the table below, and move the Elastic IP to it.

**Alarms.** `src/server/check_site.py` opens the home page every minute and tells CloudWatch whether it answered.
Two alarms (us-east-1) send an email: `GRAND website does not answer`, after five minutes without an answer or
without a message from the server, and `GRAND has no fresh backup`, after two days. Both scripts use the AWS key
in `~/.aws/`: when that key is replaced, put the new one there, or both alarms go off.

**Storage.** The files of the bucket are in S3 Intelligent-Tiering, which moves a file nobody opens for 30 and 90
days to cheaper storage, and back when it is opened. Links and speed stay the same. This is a rule of the bucket:
a new file needs nothing.

**Release checklist**
- bump `GRAND_VERSION` and `GRAND_LAST_UPDATE` in `granddb/settings.py` (shown on the home page and footer)
- add an entry to `grandapp/templates/partials/changelog.html`
- tag it: `git tag -a 1.8.1 -m 'GRAND 1.8.1' && git push origin 1.8.1` (the version links to the GitHub page of that tag)
- the green banner is `SITE_NOTICE` in `granddb/settings.py`; set it to `None` to hide it

**Secrets**: `SECRET_KEY` and the email credentials are in `granddb/local_settings.py`, which is not tracked by git.

**Templates**: every page extends `grandapp/templates/base.html` (head, CDN libraries, navbar,
footer); shared pieces are in `grandapp/templates/partials/`. Site styles: `static/css/site.css`.

---

# Fresh server (Ubuntu 24.04)

**Built on 18 December 2026** by the steps below. What exists now:

| | |
|---|---|
| instance | `i-00e52a264f0d1210f`, t3.xlarge (t3.2xlarge until 30 December 2026), us-east-1f, Ubuntu 24.04.5, 100 GB gp3 |
| address | Elastic IP `54.198.242.124` (the old host had none, so its address changed on every stop) |
| key pair | `grand-2026`, the public half of `Virginia.pem`. The old host's `CommonVirginia` key pair is **not** that key: `Virginia.pem` works there only because its public key was added to `~/.ssh/authorized_keys` by hand |
| security group | `sg-0dac9caf3712b56c1`, ports 22, 80 and 443 only (the old `grand` group also opened 3389, 3838, 5901, 8000, 8001, 8080, 8787 and 8888) |
| python | 3.12.3, `~/venv312`, Django 5.2.20, pandas 3.1.2, numpy 2.5.5, scipy 1.18.1 |
| timeouts | gunicorn `--timeout 1800`, nginx `proxy_read_timeout 1800s`. The old host used 60000 s in gunicorn and 6000 s in `nginx.conf`, so a stuck worker never recovered; a CLUEreg analysis takes about 40 s |

The old host kept `DEBUG`, `ALLOWED_HOSTS` and the `media/` handling in commits of its own, which made every
`git pull` there a merge. This host keeps them in `granddb/local_settings.py` instead (step 4), so its
checkout is a clean copy of `master` and `git pull` is a fast-forward.

`postgresql` is enabled on the old host but holds nothing but the empty template databases: the site is
SQLite only, and `psycopg2-binary` in the old `requirements.txt` was never used.


How to build a new host for GRAND on Python 3.12 and Django 5.2 LTS (`requirements.txt`) next to the
old Ubuntu 18.04 / Python 3.8 one, then move the site over. Everything runs as `ubuntu`, and the checkout
must be `/home/ubuntu/granddb`: the views open `data/`, `src/...` and `media/` relative to the working
directory, and download single-sample networks (`.h5`) to `/home/ubuntu/` (`pathsys` in `fetchNetwork`).
Before starting, compare with the old host's own config (`systemctl cat gunicorn gunicorn.socket`,
`/etc/nginx/sites-available/`, `/etc/nginx/nginx.conf`) and keep any setting it has that is missing below.

**1. Packages** (24.04 ships Python 3.12; the scientific packages install as wheels):

    sudo apt update && sudo apt full-upgrade
    sudo apt install python3.12-venv git nginx certbot python3-certbot-nginx sqlite3 rsync

Open ports 22, 80 and 443 in the instance's security group (and `sudo ufw allow 'Nginx Full'` if ufw is on).
Give the instance a disk big enough for the data: check `du -sh ~/granddb ~/granddb/*` on the old host
(locally `data/` alone is 26 GB).

**2. Code and virtualenv** (once the Django 5.2 upgrade is on `master`; until the switch, do not
`git pull` on the old host: the code still runs there, but its copies of the admin, DRF and drf-yasg
static files, described at the end of this section, are for the new versions)

    git clone https://github.com/QuackenbushLab/grand.git ~/granddb
    python3.12 -m venv ~/venv312
    ~/venv312/bin/pip install -r ~/granddb/requirements.txt

**3. Files that are not in git**: copy them from the old host into the same paths. With the key loaded
locally (`ssh-add Virginia.pem`) and logged in with `ssh -A ubuntu@<new host>`, on the new host:

    OLD=ubuntu@3.238.134.118
    cd ~/granddb
    rsync -a $OLD:granddb/db.sqlite3 $OLD:granddb/stats.sqlite3 .
    rsync -a $OLD:granddb/granddb/local_settings.py granddb/
    rsync -a $OLD:granddb/media/ media/
    rsync -a $OLD:granddb/data/ data/
    rsync -a $OLD:granddb/static/data/ static/data/
    rsync -a $OLD:granddb/static/molcluereg/ static/molcluereg/
    # these folders mix tracked and untracked files: only add what the clone lacks
    rsync -a --ignore-existing $OLD:granddb/static/images/ static/images/
    rsync -a --ignore-existing $OLD:granddb/static/js/ static/js/
    rsync -a --ignore-existing $OLD:granddb/src/cluereg/data/ src/cluereg/data/
    rsync -a --ignore-existing $OLD:granddb/src/diseaseEnr/ src/diseaseEnr/
    git status --short

That is: the database (`db.sqlite3`), the usage counters (`stats.sqlite3`), the secrets
(`granddb/local_settings.py`), user uploads (`media/`, committed only in the old host's checkout), the
tables the views read (`data/`, `src/cluereg/data/*.csv`, `src/diseaseEnr/*.csv`) and the files nginx serves
(`static/data/`, `static/images/`, `static/molcluereg/`, `static/js/*.csv`). On the old host,
`git status --short --ignored` lists anything else that is not in git. `git status --short` on the new host
should show no modified tracked files.

`stats.sqlite3` keeps changing on the old host: copy it again right before the switch (step 9), from a
consistent snapshot. On the old host:

    ~/venv38/bin/python -c "import sqlite3; sqlite3.connect('granddb/stats.sqlite3').backup(sqlite3.connect('stats-copy.sqlite3'))"

then on the new host: `rsync -a $OLD:stats-copy.sqlite3 ~/granddb/stats.sqlite3`.

**4. Settings**: `granddb/local_settings.py` holds `SECRET_KEY` and the email credentials. `settings.py`
also reads `DEBUG` and `ALLOWED_HOSTS` from it (the tracked values are for local development), so it
must contain:

    DEBUG = False
    ALLOWED_HOSTS = ['grand.networkmedicine.org', 'www.grand.networkmedicine.org']

`CSRF_TRUSTED_ORIGINS` in `settings.py` lists the same names with `https://`: Django 4+ rejects a form
whose `Origin` does not match the site, and behind nginx that match otherwise depends on the
`X-Forwarded-Proto` header (step 8). Add any new host name there too.

**5. Database and checks**

    cd ~/granddb
    ~/venv312/bin/python manage.py migrate
    ~/venv312/bin/python manage.py migrate --database=stats
    ~/venv312/bin/python manage.py check

Do not run `makemigrations`: it would create a migration for a `max_length` change on `netmod.geneform`
that was deliberately never applied.

**6. AWS**: networks are read from the `granddb` S3 bucket with `boto3.client('s3')` and the default
credentials. Give the new instance the same IAM role as the old one (or copy `~/.aws/` from it), then check:

    ~/venv312/bin/python -c "import boto3; print(boto3.client('s3').head_object(Bucket='granddb', Key='tissues/networks/Liver.csv')['ContentLength'])"

**7. gunicorn**, started by systemd on the first request to its socket.
`/etc/systemd/system/gunicorn.socket`:

    [Unit]
    Description=gunicorn socket

    [Socket]
    ListenStream=/run/gunicorn.sock

    [Install]
    WantedBy=sockets.target

`/etc/systemd/system/gunicorn.service`:

    [Unit]
    Description=gunicorn daemon for GRAND
    Requires=gunicorn.socket
    After=network.target

    [Service]
    User=ubuntu
    Group=www-data
    WorkingDirectory=/home/ubuntu/granddb
    ExecStart=/home/ubuntu/venv312/bin/gunicorn \
              --access-logfile - \
              --workers 3 \
              --timeout 300 \
              --bind unix:/run/gunicorn.sock \
              granddb.wsgi:application

    [Install]
    WantedBy=multi-user.target

`--timeout 300`: a CLUEreg analysis reads large tables from `data/` and took over a minute in local tests,
while gunicorn kills a worker after 30 s by default. Then:

    sudo systemctl daemon-reload
    sudo systemctl enable --now gunicorn.socket
    curl -s -o /dev/null -w '%{http_code}\n' --unix-socket /run/gunicorn.sock -H 'Host: grand.networkmedicine.org' http://localhost/

The last command should print 200 (logs: `journalctl -u gunicorn`).

**8. nginx** serves `/static/` straight from the checkout (there is no `collectstatic`) and passes
everything else to gunicorn. Its settings are in `src/server/nginx.conf`. They name the certificate, so copy
`/etc/letsencrypt/` from the old host first (as root, keeping its links):

    sudo cp ~/granddb/src/server/nginx.conf /etc/nginx/sites-available/granddb

A browser keeps a file of `/static/` for a day, and for a year when the page loads it with a version
(`main.css?v=2`). **Whenever such a file changes, raise the number where it is loaded.**

Then (nginx runs as `www-data`, and 24.04 creates home directories without access for others):

    sudo ln -s /etc/nginx/sites-available/granddb /etc/nginx/sites-enabled/
    sudo rm /etc/nginx/sites-enabled/default
    chmod o+x /home/ubuntu
    sudo nginx -t && sudo systemctl reload nginx

Test from your machine before switching, with the new host's address:
`curl -H 'Host: grand.networkmedicine.org' http://<new ip>/`, or point the name at it in your
`/etc/hosts` and try a network page, a drug page, a CLUEreg analysis, an upload and the contact form
(the mail goes out through Gmail SMTP, which may need attention from a new address).

**9. Switch**: copy `stats.sqlite3` once more (step 3), and any `media/` uploaded since; then point the DNS
name at the new host (or move the old host's Elastic IP to it). A systemd timer renews the certificate; Let's
Encrypt checks the name over HTTP, so try it after the switch:

    sudo certbot renew --dry-run

Then switch on the backup and the check of the site: `crontab ~/granddb/src/server/crontab`. Leave the old
host running until the DNS change has spread, and keep it (stopped) or a snapshot of its disk until you are
sure nothing is missing.

**Library static files**: `static/admin`, `static/rest_framework` and `static/drf-yasg` are copies of
those packages' static files and must match the installed versions. After upgrading Django,
djangorestframework or drf-yasg, refresh them on a development machine (virtualenv active) and commit:

    SP=$(python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
    rsync -a --delete --delete-excluded --exclude '*.map' $SP/django/contrib/admin/static/admin/ static/admin/
    rsync -a --delete --delete-excluded --exclude '*.map' $SP/rest_framework/static/rest_framework/ static/rest_framework/
    rsync -a --delete --delete-excluded --exclude '*.map' $SP/drf_yasg/static/drf-yasg/ static/drf-yasg/

`gunicorn.service` and `gunicorn.socket` at the top of the repository are the 2019 originals (old virtualenv
path); use the versions above.

---

# Historical setup notes (2019)

Creation date of GRAND October 1st 2019 at 8:37:39pm

Disks:
Follow this guide for mounting:
https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ebs-using-volumes.html

Disks specs:
Disk /dev/xvdd: 1000 GiB
Adipose_Subcutaneous_AllSamples.csv -> Brain_Other_AllSamples.csv 
Disk /dev/xvdb: 1000 GiB
Breast_AllSamples.csv -> Pituitary_AllSamples.csv (923)
Disk /dev/xvdc: 1000 GiB
Skeletal_Muscle_AllSamples.csv-> Whole_Blood_AllSample.csv (849)

AWS is :
/usr/local/bin/aws

Update to github is:

1. Transfer .csv files

- mysql database
` scp -r -i /Users/mab8354/Virginia.pem granddb/db.sqlite3 ubuntu@3.238.134.118:~/granddb/`

- data folder
` scp -r -i /Users/mab8354/Virginia.pem granddb/data/*.csv ubuntu@3.238.134.118:~/granddb/data/`

- molcluereg folder (can be skipped if no major changes)

` scp -r -i /Users/mab8354/Virginia.pem granddb/static/molcluereg/ ubuntu@3.238.134.118:~/granddb/static/`

- static/data folder

` scp -r -i /Users/mab8354/Virginia.pem granddb/static/data/*.csv ubuntu@3.238.134.118:~/granddb/static/data/`

- static/js folder

` scp -r -i /Users/mab8354/Virginia.pem granddb/static/js/ ubuntu@3.238.134.118:~/granddb/static/`

- images folder

` scp -r -i /Users/mab8354/Virginia.pem granddb/static/images/ ubuntu@3.238.134.118:~/granddb/static/`

2. set debug to false

3. change API adress in templates

4. change API address in help page redoc

and create db sqlite3 in the server.

run the server through

`python3 manage.py runserver`

import new db

`python3 load_data.py`

Requires

/!\ inside and outside venv

`python -m pip install "dask[complete]" `

`pip install boto3`

`pip3 install django django-widget-tweaks djangorestframework-datatables djangorestframework django-filter`

`pip3 install -U drf-yasg`

`pip3 install scipy pandas sklearn requests statsmodels`

` /home/ubuntu/venv/bin/python3 -m pip install mygene`

`apt: python3-pip python3-dev libpq-dev postgresql-contrib nginx curl`

Firewall

`sudo ufw allow 8000`

to block port

`sudo ufw delete allow 8000`

Launch server

`python3 manage.py runserver 0.0.0.0:8000`

Deployment:

/!\ Important local settings is on disk only, no github

SCP transfer

`scp -r -i /Volumes/home$/mab8354/Misc/amazonKey/Virginia.pem granddb/ ubuntu@3.238.134.118:`

`chmod -R 755 granddb`

`sudo -H pip3 install virtualenv`

`virtualenv venv38 --python=/usr/bin/python3.8`

`source venv38/bin/activate`

/!\ inside venv only

`pip3 install django gunicorn psycopg2-binary pillow`
`python -m pip install "dask[complete]" `
`pip install boto3`

To exit venv `deactivate`

Settings

`change API address in template`

`nano settings.py`

`ALLOWED_HOSTS = [ip,grand.tm4.org,www.grand.tm4.org]`

`STATIC_ROOT = os.path.join(BASE_DIR, 'static')`

Django

`sudo ufw allow 8000`

Gunicorn

paste `sudo nano /etc/systemd/system/gunicorn.socket`

paste `sudo nano /etc/systemd/system/gunicorn.service`

`sudo systemctl start gunicorn.socket`

`sudo systemctl enable gunicorn.socket`

`sudo systemctl status gunicorn.socket`

`sudo systemctl daemon-reload`

`sudo systemctl restart gunicorn`

**Nginx

`debug=FALSE` in settings

paste in `sudo nano /etc/nginx/sites-available/granddb` (and change IP address here)

`sudo ln -s /etc/nginx/sites-available/granddb /etc/nginx/sites-enabled`

allow file uploads up to 500 mb

sudo nano /etc/nginx/nginx.conf

sudo nginx -t

sudo systemctl restart nginx

sudo systemctl restart gunicorn

sudo ufw allow 'Nginx Full'



Don't forget 
`python3 manage.py collectstatic`

- Add static root in `settings.py`

STATIC_ROOT = os.path.join(BASE_DIR, 'static')

Then `python3 manage.py collectstatic`


EMAIL:

- Unlock captcha

- reset password if necessary

- enable less secure apps

https://stackoverflow.com/questions/20337040/getting-error-while-sending-email-through-gmail-smtp-please-log-in-via-your-w


- Renew HTTPS certificates automatically using crontab

https://www.nginx.com/blog/using-free-ssltls-certificates-from-lets-encrypt-with-nginx/

how to renew certbot certficiate 
https://www.nginx.com/blog/using-free-ssltls-certificates-from-lets-encrypt-with-nginx/

- check renewal of certificates
sudo certbot certificates
https://community.letsencrypt.org/t/how-to-find-certifications-expiry-date/48661

