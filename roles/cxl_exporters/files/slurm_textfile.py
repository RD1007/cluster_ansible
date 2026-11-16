#!/usr/bin/env python3
"""Read Slurm 25/26 JSON into bounded, explicit Prometheus resource/queue gauges."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time


def label(value):
    return str(value).replace('\\', '\\\\').replace('\n', '\\n').replace('"', '\\"')


def integer(value):
    if isinstance(value, dict):
        if not value.get('set') or value.get('infinite'):
            raise ValueError('Required resource count is not a finite set number')
        value = value['number']
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError('Invalid resource count')
    return value


def gpus(gres):
    if not isinstance(gres, str):
        raise ValueError('Expected the Slurm GRES string')
    total = 0
    for entry in re.split(r',(?![^()]*\))', gres):
        if entry.startswith('gpu:'):
            entry = re.sub(r'\([^)]*\)$', '', entry)
            total += integer(int(entry.rsplit(':', 1)[1]))
    return total


def collect(nodes_response, jobs_response):
    if nodes_response.get('errors') or jobs_response.get('errors'):
        raise ValueError('Slurm returned errors')
    nodes, jobs = nodes_response['nodes'], jobs_response['jobs']
    if not isinstance(nodes, list) or not nodes or not isinstance(jobs, list):
        raise ValueError('Missing Slurm nodes or queue response')
    if len({n['name'] for n in nodes}) != len(nodes):
        raise ValueError('Duplicate physical nodes in response')
    totals = Counter(nodes=len(nodes))
    states, partitions, queue, partition_queue = Counter(), {}, Counter(), Counter()
    for node in nodes:
        cpus, allocated = integer(node['cpus']), integer(node['alloc_cpus'])
        gpu_total, gpu_allocated = gpus(node['gres']), gpus(node['gres_used'])
        if allocated > cpus or gpu_allocated > gpu_total:
            raise ValueError('Allocated resources exceed node resources')
        totals.update(cpus=cpus, cpus_allocated=allocated, gpus=gpu_total, gpus_allocated=gpu_allocated)
        if not isinstance(node['state'], list) or not node['state']:
            raise ValueError('Missing node state flags')
        states.update(node['state'])
        for part in node['partitions']:
            partitions.setdefault(part, Counter()).update(nodes=1, cpus=cpus, gpus=gpu_total)
    for job in jobs:
        state = job['job_state']
        if isinstance(state, list):
            state = state[0] if len(state) == 1 else '+'.join(sorted(state))
        if not isinstance(state, str) or not state:
            raise ValueError('Missing job state')
        queue[state] += 1
        partition_queue[(job['partition'], state)] += 1
    rows = []
    def metric(name, help_text, samples):
        rows.extend(['# HELP ' + name + ' ' + help_text, '# TYPE ' + name + ' gauge'])
        rows.extend(name + labels + ' ' + str(value) for labels, value in samples)
    for key in ('nodes', 'cpus', 'gpus'):
        metric('cxl_slurm_' + key + '_total', 'Total configured unique-node resources.', [('', totals[key])])
    for key in ('cpus', 'gpus'):
        metric('cxl_slurm_' + key + '_allocated', 'Currently allocated resources.', [('', totals[key + '_allocated'])])
    metric('cxl_slurm_nodes', 'Nodes carrying a Slurm state flag; flags can overlap.',
           [('{state="' + label(state) + '"}', count) for state, count in sorted(states.items())])
    for key in ('nodes', 'cpus', 'gpus'):
        metric('cxl_slurm_partition_' + key, 'Configured resources per partition; partitions can overlap.',
               [('{partition="' + label(part) + '"}', count[key]) for part, count in sorted(partitions.items())])
    standard_states = {'PENDING', 'RUNNING', 'COMPLETING', 'CONFIGURING', 'SUSPENDED'}
    metric('cxl_slurm_jobs_in_queue', 'Jobs currently present in squeue, not historical completed jobs.',
           [('{state="' + label(state) + '"}', queue[state]) for state in sorted(standard_states | set(queue))])
    metric('cxl_slurm_partition_jobs_in_queue', 'Current queue jobs per partition and state.',
           [('{partition="' + label(part) + '",state="' + label(state) + '"}', partition_queue[(part, state)])
            for part in sorted(partitions) for state in sorted(standard_states | set(queue))])
    return '\n'.join(rows) + '\n'


def query(argv):
    result = subprocess.run(argv, capture_output=True, text=True, timeout=10, check=True)
    return json.loads(result.stdout)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    parser.add_argument('--slurm-bin-dir', default='/usr/bin')
    args = parser.parse_args()
    success, content = 1, ''
    try:
        directory = Path(args.slurm_bin_dir)
        content = collect(query([str(directory / 'scontrol'), 'show', 'nodes', '--json']),
                          query([str(directory / 'squeue'), '--json']))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
        success = 0
        print('Slurm collection failed: ' + str(exc), file=__import__('sys').stderr)
    content += '# HELP cxl_slurm_collection_success Slurm CLI and schema collection succeeded.\n'
    content += '# TYPE cxl_slurm_collection_success gauge\ncxl_slurm_collection_success ' + str(success) + '\n'
    content += '# HELP cxl_slurm_collection_timestamp_seconds Last Slurm collection attempt.\n'
    content += '# TYPE cxl_slurm_collection_timestamp_seconds gauge\ncxl_slurm_collection_timestamp_seconds ' + str(time.time()) + '\n'
    output = Path(args.output)
    with tempfile.NamedTemporaryFile(mode='w', dir=output.parent, prefix='.cxl-slurm-', delete=False) as f:
        pending = Path(f.name)
        try:
            f.write(content)
            f.flush()
            os.fchmod(f.fileno(), 0o644)
            os.replace(pending, output)
        finally:
            pending.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
