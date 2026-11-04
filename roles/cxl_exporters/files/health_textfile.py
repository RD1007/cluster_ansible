#!/usr/bin/env python3
"""Publish expected mount and service health without stat'ing possibly hung NFS."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time


def escape(value):
    return value.replace('\\', '\\\\').replace('\n', '\\n').replace('"', '\\"')


def collect(config, mountinfo, service_query):
    mounts = {}
    for line in mountinfo.splitlines():
        left, separator, right = line.partition(' - ')
        if separator:
            mounts[left.split()[4]] = right.split()[0]
    rows = ['# HELP cxl_mount_present Expected shared mount is present with an allowed filesystem type.',
            '# TYPE cxl_mount_present gauge']
    for item in config['mounts']:
        present = mounts.get(item['path']) in item['types']
        rows.append('cxl_mount_present{mountpoint="' + escape(item['path']) + '"} ' + str(int(present)))
    rows += ['# HELP cxl_service_active Expected systemd unit is active.', '# TYPE cxl_service_active gauge']
    success = True
    for unit in config['services']:
        try:
            result = service_query(unit)
            active = result.returncode == 0 and result.stdout.strip() == 'active'
            success = success and result.returncode in (0, 3, 4)
        except (OSError, subprocess.TimeoutExpired):
            active, success = False, False
        rows.append('cxl_service_active{service="' + escape(unit) + '"} ' + str(int(active)))
    rows += ['# HELP cxl_health_collection_success Health collection completed without command errors.',
             '# TYPE cxl_health_collection_success gauge', 'cxl_health_collection_success ' + str(int(success)),
             '# HELP cxl_health_collection_timestamp_seconds Last completed health collection time.',
             '# TYPE cxl_health_collection_timestamp_seconds gauge',
             'cxl_health_collection_timestamp_seconds ' + str(time.time())]
    return '\n'.join(rows) + '\n'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text())
    content = collect(config, Path('/proc/self/mountinfo').read_text(),
                      lambda unit: subprocess.run(['systemctl', 'is-active', unit],
                                                  capture_output=True, text=True, timeout=5, check=False))
    output = Path(args.output)
    with tempfile.NamedTemporaryFile(mode='w', dir=output.parent, prefix='.cxl-health-', delete=False) as f:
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
