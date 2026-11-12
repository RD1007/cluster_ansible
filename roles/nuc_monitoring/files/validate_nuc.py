#!/usr/bin/env python3
"""Read-only acceptance checks; never manufacture production metrics."""
import json
import subprocess
import time
import urllib.parse
import urllib.request


def get(url):
    with urllib.request.urlopen(url, timeout=20) as response:
        return json.load(response)


assert get('http://127.0.0.1:3000/api/health')['database'] == 'ok'
for attempt in range(20):
    targets = get('http://127.0.0.1:9090/api/v1/targets')['data']['activeTargets']
    if targets and all(t['health'] == 'up' for t in targets):
        break
    time.sleep(5)
else:
    raise SystemExit('Not all configured scrape targets are healthy: ' + repr(
        [(t['labels'], t['lastError']) for t in targets]))
query = urllib.parse.quote('count(node_cpu_seconds_total{cluster="phoenix-test"})')
if any(t['labels'].get('cluster') == 'phoenix-test' for t in targets):
    assert get('http://127.0.0.1:9090/api/v1/query?query=' + query)['data']['result']
sockets = subprocess.check_output(['ss', '-ltnH'], text=True).splitlines()
for port in (3000, 9090, 9093, 9100):
    matching = [line.split()[3] for line in sockets if line.split()[3].endswith(':' + str(port))]
    assert matching and all(a.startswith('127.0.0.1:') for a in matching), (port, matching)
assert not any(line.split()[3].endswith(':9094') for line in sockets), 'Unexpected Alertmanager gossip listener'
print(json.dumps({'targets': [(t['labels']['job'], t['health']) for t in targets],
                  'local_only_listeners': True, 'grafana_database': 'ok'}))
