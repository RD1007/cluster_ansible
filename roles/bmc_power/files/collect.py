#!/usr/bin/env python3
"""Read BMC DCMI chassis watts; never issue power-control commands."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time


def parse_watts(output):
    found = re.search(r'Instantaneous power reading:\s*([0-9]+(?:\.[0-9]+)?)\s*Watts', output, re.I)
    if not found:
        raise ValueError('DCMI instantaneous watts unavailable')
    # Some devices expose an inactive/stale DCMI reading. Treat that as missing.
    active = re.search(r'Power reading state is:\s*(\w+)', output, re.I)
    if active and active.group(1).lower() != 'activated':
        raise ValueError('DCMI power reading is not active')
    watts = float(found.group(1))
    if not 0 < watts < 20000:
        raise ValueError('Out-of-range chassis watts')
    return watts


def collect(config, runner=subprocess.run, clock=time.time):
    now = clock()
    lines = ['# HELP phoenix_chassis_power_watts BMC-reported chassis watts, not total rack power.',
             '# TYPE phoenix_chassis_power_watts gauge',
             'phoenix_bmc_expected_nodes %d' % config['expected_nodes']]
    for target in config['targets']:
        name = target['name']
        assert re.fullmatch(r'cxl(?:05|07|09)', name)
        label = '{monitored_cluster="cxl",monitored_node="%s"}' % name
        try:
            result = runner(['ipmitool', '-I', 'lanplus', '-H', target['address'], '-U', target['username'],
                             '-L', 'USER', '-f', target['password_file'], '-N', '2', '-R', '1',
                             'dcmi', 'power', 'reading'], capture_output=True, text=True, timeout=12, check=True)
            watts = parse_watts(result.stdout)
            lines += ['phoenix_chassis_power_watts%s %g' % (label, watts),
                      'phoenix_bmc_sample_timestamp_seconds%s %g' % (label, now),
                      'phoenix_bmc_collection_success%s 1' % label]
        except (subprocess.SubprocessError, ValueError, OSError):
            # Omit watts entirely rather than reporting a failed sensor as zero.
            lines += ['phoenix_bmc_collection_success%s 0' % label]
    return '\n'.join(lines) + '\n'


def main():
    with open('/etc/phoenix-bmc/config.json') as f:
        config = json.load(f)
    directory = Path(config['textfile_dir'])
    with tempfile.NamedTemporaryFile(mode='w', dir=directory, suffix='.tmp', delete=False) as f:
        f.write(collect(config)); path = Path(f.name)
    path.chmod(0o644)
    os.replace(path, directory / 'phoenix-bmc.prom')


if __name__ == '__main__':
    main()
