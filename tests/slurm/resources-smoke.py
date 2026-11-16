#!/usr/bin/env python3
"""Run inside a one-CPU, 256-MiB Slurm allocation; never deliberately exhaust RAM."""
import json
import os
from pathlib import Path
import resource
import socket
import subprocess

assert len(os.sched_getaffinity(0)) == 1
relative = next(line.split('::', 1)[1] for line in Path('/proc/self/cgroup').read_text().splitlines() if line.startswith('0::'))
path = Path('/sys/fs/cgroup' + relative)
limits = []
while str(path).startswith('/sys/fs/cgroup'):
    file = path / 'memory.max'
    if file.exists():
        value = file.read_text().strip()
        if value != 'max':
            limits.append(int(value))
    if path == Path('/sys/fs/cgroup'):
        break
    path = path.parent
effective = min(limits)
assert 240 * 1024**2 <= effective <= 270 * 1024**2, effective
assert resource.getrlimit(resource.RLIMIT_MEMLOCK)[0] == resource.RLIM_INFINITY
assert os.stat('/tmp').st_uid == os.getuid()
mount = subprocess.check_output(['findmnt', '-rn', '--target', '/tmp', '-o', 'SOURCE'], text=True).strip()
assert 'job-namespaces' in mount, mount
print(json.dumps({'host': socket.gethostname(), 'job': os.environ['SLURM_JOB_ID'],
                  'affinity_cpus': len(os.sched_getaffinity(0)), 'memory_max_bytes': effective,
                  'memlock_unlimited': True, 'private_tmp': mount}))
