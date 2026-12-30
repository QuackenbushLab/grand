"""Tells AWS every minute whether GRAND answers, run by cron on the server (notes.md, "Alarms").

It asks for the home page by its public address, so that the name, the certificate, the web server and
Django are all part of the check. An alarm sends an email when the answer is no for five minutes, or
when these messages stop, which is what happens when the server itself is down.
"""
import urllib.request

ADDRESS = 'https://grand.networkmedicine.org/'


def answers(address=ADDRESS):
    try:
        ask = urllib.request.Request(address, headers={'User-Agent': 'GRAND check_site.py'})
        with urllib.request.urlopen(ask, timeout=20) as page:
            return page.status == 200 and b'GRAND' in page.read()
    except Exception:
        return False


if __name__ == '__main__':
    import boto3
    boto3.client('cloudwatch', region_name='us-east-1').put_metric_data(
        Namespace='GRAND', MetricData=[{'MetricName': 'SiteAnswers', 'Value': int(answers())}])
