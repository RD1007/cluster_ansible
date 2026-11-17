"""Refuse retirement with allocations, jobs, reservations, or unexpected live topology."""
import argparse
import json
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument('--bin', required=True)
parser.add_argument('--active', required=True)
parser.add_argument('--retired', required=True)
args = parser.parse_args()
active = set(json.loads(args.active))
retired = set(json.loads(args.retired))
assert active and retired and not active & retired


def run(*argv):
    return subprocess.check_output([args.bin + '/' + argv[0], *argv[1:]], text=True)


nodes = json.loads(run('scontrol', 'show', 'nodes', '--json'))['nodes']
assert {n['name'] for n in nodes} <= active | retired
assert active <= {n['name'] for n in nodes}
for node in nodes:
    if node['name'] in retired:
        assert not node['alloc_cpus'] and not node['alloc_memory'], node['name']
# Retired nodes must not appear in job allocations or explicit requested-node lists.
for field in ('%N', '%n'):
    listing = run('squeue', '-h', '-o', '%i|' + field)
    for line in listing.splitlines():
        identifier, expression = line.split('|', 1)
        if expression in ('', '(null)', 'N/A'):
            continue
        expanded = set(run('scontrol', 'show', 'hostnames', expression).split())
        assert not expanded & retired, ('Job references retired node', identifier)
reservations = json.loads(run('scontrol', 'show', 'reservations', '--json'))
for reservation in reservations.get('reservations', []):
    expression = reservation.get('node_list') or reservation.get('nodes')
    if isinstance(expression, str) and expression and expression != 'ALL':
        assert not set(run('scontrol', 'show', 'hostnames', expression).split()) & retired
print(json.dumps({'active': sorted(active), 'retired': sorted(retired), 'safe': True}))
