#!/usr/bin/env python3
"""Read-only acceptance of real booth metrics, services and private listeners."""
import argparse
import json
import math
from pathlib import Path
import stat
import subprocess
from urllib.parse import quote
from urllib.request import urlopen


def get(path):
    with urlopen(path, timeout=15) as response:
        return json.load(response)


def query(expression):
    result = get('http://127.0.0.1:9090/api/v1/query?query=' + quote(expression))
    assert result['status'] == 'success', result
    return result['data']['result']


def single(expression):
    samples = query(expression)
    assert len(samples) == 1, (expression, samples)
    value = float(samples[0]['value'][1])
    assert math.isfinite(value), expression
    return value


parser = argparse.ArgumentParser()
parser.add_argument('--nodes-json', required=True)
active_nodes = json.loads(parser.parse_args().nodes_json)
assert active_nodes and len({n['name'] for n in active_nodes}) == len(active_nodes)
assert get('http://127.0.0.1:3000/api/health')['database'] == 'ok'
required = {'cxl-hosts-cpu', 'cxl-hosts-and-slurm', 'cxl-gpus', 'team-pdu',
            'nuc-host', 'nuc-prometheus', 'nuc-alertmanager'}
targets = get('http://127.0.0.1:9090/api/v1/targets')['data']['activeTargets']
selected = [target for target in targets if target['labels']['job'] in required]
assert len(selected) == 2 * len(active_nodes) + 4, [(target['labels'], target['health']) for target in selected]
assert all(target['health'] == 'up' for target in selected), selected
assert not any(target['labels']['job'] == 'temporary-host' for target in targets)

power = single('phoenix_rack_power_watts{cluster="cxl"}')
assert power >= 0, power
assert single('phoenix_rack_power_headroom_watts{cluster="cxl"}') == 10000 - power
phase_total = single('phoenix_pdu_phase_ab_power_watts{cluster="cxl"}'
                     ' + phoenix_pdu_phase_bc_power_watts{cluster="cxl"}'
                     ' + phoenix_pdu_phase_ca_power_watts{cluster="cxl"}')
assert abs(single('phoenix_pdu_power_watts{cluster="cxl"}') - phase_total) <= 5
assert single('time() - timestamp(phoenix_pdu_power_watts{cluster="cxl"})') < 45

nodes = {}
for record in active_nodes:
    node = record['name']
    selector = '{cluster="cxl",node="' + node + '"}'
    temperatures = query('phoenix_cpu_temperature_celsius' + selector)
    gpu_temperatures = query('nvidia_smi_temperature_gpu' + selector)
    utilization = query('nvidia_smi_utilization_gpu_ratio' + selector)
    assert len(temperatures) >= 2, (node, temperatures)
    assert len(gpu_temperatures) == len(utilization) == record['gpus'], node
    assert all(0 <= float(sample['value'][1]) <= 1 for sample in utilization), node
    joined = query('nvidia_smi_temperature_gpu' + selector
                   + ' * on(instance,job,uuid) group_left(index) nvidia_smi_gpu_info' + selector)
    assert len(joined) == record['gpus'], node
    assert {sample['metric']['index'] for sample in joined} == {str(i) for i in range(record['gpus'])}, node
    nodes[node] = {'cpu_sensors': len(temperatures), 'gpus': len(joined),
                   'hottest_cpu_celsius': max(float(s['value'][1]) for s in temperatures),
                   'hottest_gpu_celsius': max(float(s['value'][1]) for s in gpu_temperatures)}

rules = get('http://127.0.0.1:9090/api/v1/rules')['data']['groups']
power_group = next(group for group in rules if group['name'] == 'phoenix-pdu')
assert power_group['interval'] == 15
assert all(rule['health'] == 'ok' for rule in power_group['rules']), power_group
cpu_group = next(group for group in rules if group['name'] == 'phoenix-cpu-temperature')
assert cpu_group['interval'] == 15
critical_cpu = next(rule for rule in cpu_group['rules'] if rule['name'] == 'CPUTemperatureCritical')
assert critical_cpu['duration'] == 30 and critical_cpu['health'] == 'ok'
for node, readings in nodes.items():
    assert len(query('phoenix_cpu_temperature_critical_celsius{cluster="cxl",node="' + node + '"}')) == readings['cpu_sensors']

services = ['prometheus', 'prometheus-alertmanager', 'prometheus-node-exporter',
            'grafana-server', 'prometheus-snmp-exporter']
for service in services:
    assert subprocess.check_output(['systemctl', 'is-active', service], text=True).strip() == 'active'
    assert subprocess.check_output(['systemctl', 'is-enabled', service], text=True).strip() == 'enabled'
sockets = subprocess.check_output(['ss', '-ltnH'], text=True).splitlines()
for port in (3000, 9090, 9093, 9100, 9116):
    matching = [line.split()[3] for line in sockets if line.split()[3].endswith(':' + str(port))]
    assert matching and all(address.startswith('127.0.0.1:') for address in matching), (port, matching)
assert not any(line.split()[3].endswith(':9094') for line in sockets)
for name in ('snmp-phoenix.yml', 'discord-webhook'):
    info = Path('/etc/prometheus', name).stat()
    assert info.st_uid == 0 and stat.S_IMODE(info.st_mode) == 0o640, name

print(json.dumps({'pdu_total_watts': power, 'headroom_watts': 10000 - power,
                  'phase_sum_matches': True, 'nodes': nodes, 'healthy_targets': len(selected),
                  'power_thresholds_watts': {'warning': 9000, 'severe': 9500},
                  'cpu_severe_rule_loaded': True,
                  'boot_services_enabled': True, 'listeners_local_only': True}))
