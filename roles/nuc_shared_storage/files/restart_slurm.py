#!/usr/bin/env python3
"""Reload a Slurm daemon only when its executable still belongs to the retired mount."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def properties(unit):
    text = subprocess.check_output(['systemctl', 'show', unit, '-p', 'MainPID', '-p', 'ActiveState', '-p', 'SubState'], text=True, timeout=5)
    return dict(line.split('=', 1) for line in text.splitlines())


def main():
    unit, prefix = sys.argv[1:]
    assert unit in ['slurmd', 'slurmctld', 'slurmdbd']
    binary = prefix + '/sbin/' + unit
    status = properties(unit)
    old = int(status['MainPID'])
    if old:
        entry = os.stat(binary)
        expected = (os.major(entry.st_dev), os.minor(entry.st_dev), entry.st_ino)
        for line in Path('/proc/' + str(old) + '/maps').read_text().splitlines():
            parts = line.split(maxsplit=5)
            if len(parts) == 6 and parts[5] == binary:
                major, minor = (int(v, 16) for v in parts[3].split(':'))
                if (major, minor, int(parts[4])) == expected and status['ActiveState'] == 'active':
                    print(json.dumps({'unit': unit, 'changed': False, 'pid': old, 'mount_current': True}))
                    return
                break
    subprocess.run(['systemctl', '--no-block', 'stop', unit], check=True, timeout=8)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if properties(unit)['ActiveState'] in ['inactive', 'failed']:
            break
        time.sleep(0.5)
    # KillMode=process can leave forked workers holding the listening socket.
    # The playbook excludes active teammate jobs before this maintenance.
    killed = subprocess.run(['systemctl', 'kill', '--kill-whom=all', '--signal=SIGKILL', unit],
                            capture_output=True, timeout=5)
    forced = killed.returncode == 0
    time.sleep(0.5)
    subprocess.run(['systemctl', '--no-block', 'start', unit], check=True, timeout=8)
    start = time.monotonic()
    while time.monotonic() - start < 50:
        status = properties(unit)
        if status['ActiveState'] == 'active' and int(status['MainPID']) and int(status['MainPID']) != old:
            print(json.dumps({'unit': unit, 'changed': True, 'old_pid': old,
                              'pid': int(status['MainPID']), 'forced_stop': forced}))
            return
        if time.monotonic() - start > 5 and status['ActiveState'] == 'deactivating' and not forced:
            # The deployment playbook requires an empty queue. This kills only
            # the stuck daemon unit and its internal children, never user jobs.
            subprocess.run(['systemctl', 'kill', '--kill-whom=all', '--signal=SIGKILL', unit], check=True, timeout=5)
            forced = True
        if status['ActiveState'] == 'failed':
            raise RuntimeError('Daemon failed to reload: ' + unit)
        time.sleep(0.5)
    raise RuntimeError('Daemon still blocked; do not claim job readiness: ' + repr(status))


if __name__ == '__main__':
    main()
