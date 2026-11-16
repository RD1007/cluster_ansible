#!/usr/bin/env python3
"""Publish read-only local BMC SYS_POWER readings; PDU remains rack authority."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time


def parse_watts(output):
    if not re.search(r'^Sensor ID\s*:\s*SYS_POWER\s*\(', output, re.M):
        raise ValueError('Unexpected sensor identity')
    if not re.search(r'^\s*Status\s*:\s*ok\s*$', output, re.M | re.I):
        raise ValueError('Power sensor is not healthy')
    reading = re.search(
        r'^\s*Sensor Reading\s*:\s*([0-9]+(?:\.[0-9]+)?)'
        r'(?:\s*\(\+/-\s*[0-9.]+\))?\s+Watts\s*$', output, re.M)
    if not reading or not 0 < float(reading[1]) < 25000:
        raise ValueError('Valid SYS_POWER watts unavailable')
    return float(reading[1])


def collect(runner=subprocess.run, clock=time.time):
    rows = []
    success = 0
    try:
        result = runner(['/usr/bin/ipmitool', '-I', 'open', 'sensor', 'get', 'SYS_POWER'],
                        capture_output=True, text=True, check=True, timeout=15)
        watts = parse_watts(result.stdout)
        rows += ['# HELP node_bmc_sys_power_watts BMC SYS_POWER sensor watts; not authoritative rack power.',
                 '# TYPE node_bmc_sys_power_watts gauge',
                 'node_bmc_sys_power_watts ' + str(watts)]
        success = 1
    except (OSError, subprocess.SubprocessError, ValueError):
        # A failed sensor is absent, never a fabricated zero-watt reading.
        pass
    rows += ['# HELP node_bmc_sys_power_collection_success Last local IPMI query succeeded.',
             '# TYPE node_bmc_sys_power_collection_success gauge',
             'node_bmc_sys_power_collection_success ' + str(success),
             '# HELP node_bmc_sys_power_timestamp_seconds Last local IPMI collection attempt.',
             '# TYPE node_bmc_sys_power_timestamp_seconds gauge',
             'node_bmc_sys_power_timestamp_seconds ' + str(clock())]
    return '\n'.join(rows) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    with tempfile.NamedTemporaryFile(mode='w', dir=args.output.parent,
                                     prefix='.bmc-power-', delete=False) as stream:
        pending = Path(stream.name)
        try:
            stream.write(collect())
            stream.flush()
            os.fchmod(stream.fileno(), 0o644)
            os.replace(pending, args.output)
        finally:
            pending.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
