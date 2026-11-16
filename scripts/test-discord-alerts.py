#!/usr/bin/env python3
"""Run on the NUC: explicitly send one Discord test and its recovery via Alertmanager."""
import datetime
import json
import re
import time
import urllib.request
import uuid

BASE = 'http://127.0.0.1:9093'


def counters():
    with urllib.request.urlopen(BASE + '/metrics', timeout=10) as response:
        lines = response.read().decode().splitlines()
    result = {}
    for metric in ['alertmanager_notifications_total', 'alertmanager_notifications_failed_total']:
        result[metric] = sum(
            float(line.rsplit(' ', 1)[1]) for line in lines
            if line.startswith(metric + '{') and re.search(r'integration="discord"', line)
        )
    return result


def timestamp(value):
    return value.isoformat().replace('+00:00', 'Z')


def submit(alert):
    request = urllib.request.Request(
        BASE + '/api/v2/alerts', data=json.dumps([alert]).encode(),
        headers={'Content-Type': 'application/json'}, method='POST',
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        if response.status != 200:
            raise RuntimeError('Alertmanager rejected the test alert')


def wait_for_delivery(before, phase):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        current = counters()
        if current['alertmanager_notifications_failed_total'] > before['alertmanager_notifications_failed_total']:
            raise RuntimeError(phase + ': Discord notification failed; inspect Alertmanager locally')
        if current['alertmanager_notifications_total'] > before['alertmanager_notifications_total']:
            print(phase + ': Alertmanager reports successful Discord delivery', flush=True)
            return
        time.sleep(2)
    raise RuntimeError(phase + ': timed out waiting for a Discord delivery attempt')


def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    alert = {
        'labels': {'alertname': 'DiscordDeliveryTest', 'cluster': 'nuc',
                   'node': 'brainard-6', 'severity': 'info', 'environment': 'test',
                   'test_id': uuid.uuid4().hex},
        'annotations': {
            'summary': 'TEST: Phoenix Discord notification delivery',
            'description': 'Planned monitoring test only. No cluster fault or power-limit event. A recovery message follows.',
        },
        'startsAt': timestamp(now), 'endsAt': timestamp(now + datetime.timedelta(minutes=10)),
    }
    before = counters()
    try:
        submit(alert)
        wait_for_delivery(before, 'Test alert')
    finally:
        before_recovery = counters()
        alert['endsAt'] = timestamp(datetime.datetime.now(datetime.timezone.utc))
        submit(alert)
    wait_for_delivery(before_recovery, 'Recovery')


if __name__ == '__main__':
    main()
