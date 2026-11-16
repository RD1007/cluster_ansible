#!/usr/bin/env python3
"""Capture an inactive-UFW baseline or restore only UFW-owned state and exact NAT."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, capture_output=True, timeout=30, **kwargs)


def capture(directory, gateway, network, uplink):
    if run('ufw', 'status').stdout.strip() != 'Status: inactive':
        raise ValueError('Capture requires inactive UFW; refuse to overwrite an active policy')
    boot = subprocess.run(['systemctl', 'is-enabled', 'ufw'], capture_output=True, text=True, timeout=15).stdout.strip()
    if boot not in ('enabled', 'disabled'):
        raise ValueError('Review unsupported UFW boot state: ' + boot)
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    shutil.copytree('/etc/ufw', directory / 'ufw')
    shutil.copy('/etc/default/ufw', directory / 'default-ufw')
    policies = {}
    for tool in ('iptables', 'ip6tables'):
        policies[tool] = [line.split()[1:] for line in run(tool, '-S').stdout.splitlines() if line.startswith('-P ')]
    keys = {'net.ipv4.ip_forward'}
    for line in Path('/etc/ufw/sysctl.conf').read_text().splitlines():
        line = line.strip()
        if not line or line.startswith('#'): continue
        key = line.split('=', 1)[0].strip().replace('/', '.')
        if not key.startswith(('net.ipv4.', 'net.ipv6.')): raise ValueError('Unexpected non-network sysctl')
        keys.add(key)
    sysctls = {key: run('sysctl', '-n', key).stdout.strip() for key in keys}
    shutil.copy(Path(__file__), directory / 'recovery.py')
    (directory / 'recovery.py').chmod(0o600)
    state = {'boot_enabled': boot, 'sysctls': sysctls, 'gateway': gateway, 'network': network, 'uplink': uplink, 'policies': policies,
             'forwarding': run('sysctl', '-n', 'net.ipv4.ip_forward').stdout.strip()}
    (directory / 'state.json').write_text(json.dumps(state))
    (directory / 'state.json').chmod(0o600)


def rollback(directory):
    # An independent timer and a manual recovery may race; serialize and honor commit.
    with (directory / 'recovery.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (directory / 'COMMITTED').exists() or (directory / 'ROLLED_BACK').exists(): return
        state = json.loads((directory / 'state.json').read_text())
        run('ufw', '--force', 'disable')
        # Restore only captured UFW configuration. Never restore a whole live ruleset.
        shutil.copytree(directory / 'ufw', '/etc/ufw', dirs_exist_ok=True)
        shutil.copy(directory / 'default-ufw', '/etc/default/ufw')
        for tool, values in state['policies'].items():
            for chain, policy in values: run(tool, '-P', chain, policy)
        # Changing ip_forward may reset other network defaults: restore it first,
        # then restore each captured dependent setting deterministically.
        run('sysctl', '-q', '-w', 'net.ipv4.ip_forward=' + state['forwarding'])
        remaining=[key+'='+state['sysctls'][key] for key in sorted(state['sysctls']) if key!='net.ipv4.ip_forward']
        if remaining: run('sysctl', '-q', '-w', *remaining)
        if state['gateway']:
            exact = ['-s', state['network'], '-o', state['uplink'], '-j', 'MASQUERADE']
            present = subprocess.run(['iptables', '-w', '10', '-t', 'nat', '-C', 'POSTROUTING', *exact], capture_output=True)
            if present.returncode: run('iptables', '-w', '10', '-t', 'nat', '-A', 'POSTROUTING', *exact)
        action = 'enable' if state['boot_enabled'] == 'enabled' else 'disable'
        run('systemctl', '--no-reload', action, 'ufw')
        if run('ufw', 'status').stdout.strip() != 'Status: inactive':
            raise ValueError('Recovery did not return UFW to its prior inactive state')
        (directory / 'ROLLED_BACK').write_text('Recovered inactive UFW configuration and boot policy\n')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('capture', 'rollback'))
    p.add_argument('directory', type=Path)
    p.add_argument('--gateway', action='store_true')
    p.add_argument('--network')
    p.add_argument('--uplink')
    a = p.parse_args()
    if os.geteuid() != 0: raise SystemExit('Root is required')
    if a.action == 'capture' and a.gateway and (not a.network or not a.uplink):
        p.error('Gateway capture requires explicit network and uplink')
    if a.action == 'capture': capture(a.directory, a.gateway, a.network, a.uplink)
    else: rollback(a.directory)


if __name__ == '__main__': main()
