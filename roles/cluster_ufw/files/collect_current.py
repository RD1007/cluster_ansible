#!/usr/bin/env python3
"""Read-only current-policy baseline. No package, service or firewall mutations."""
import hashlib
import json
import re
from pathlib import Path
import subprocess
import sys

FILES = ('before.rules', 'before6.rules', 'after.rules', 'after6.rules',
         'user.rules', 'user6.rules', 'ufw.conf', 'sysctl.conf')


def run(*args):
    return subprocess.check_output(args, text=True, timeout=15)


def fingerprint():
    h = hashlib.sha256()
    for path in sorted(Path('/etc/ufw').rglob('*')):
        if path.is_file(): h.update(str(path).encode() + path.read_bytes())
    h.update(Path('/etc/default/ufw').read_bytes())
    return h.hexdigest()


def collect(policy):
    state = run('ufw', 'status', 'verbose')
    if state.strip() != 'Status: inactive':
        raise SystemExit('Preparation only accepts the reviewed inactive-UFW baseline')
    interfaces = json.loads(run('ip', '-j', '-4', 'address'))
    addresses = {i['ifname']: [a['local'] for a in i['addr_info']] for i in interfaces}
    if policy['address'] not in addresses.get(policy['private_interface'], []):
        raise SystemExit('Private address/interface changed; review before compiling')
    if policy['is_nuc'] and policy['uplink_address'].split('/')[0] not in addresses.get(policy['uplink_interface'], []):
        raise SystemExit('Uplink changed; review before compiling')
    for service in ('firewalld', 'nftables'):
        r = subprocess.run(['systemctl', 'is-active', service], capture_output=True, text=True)
        if r.stdout.strip() in ('active','reloading','activating'): raise SystemExit('Another firewall manager is active')
    added = run('ufw', 'show', 'added')
    saved = [line.strip() for line in added.splitlines() if line.startswith('ufw ')]
    expected = ['ufw allow OpenSSH', f"ufw route allow in on {policy['private_interface']} out on {policy['uplink_interface']}"] if policy['is_nuc'] else []
    if sorted(saved) != sorted(expected):
        raise SystemExit('Saved UFW user rules differ from the reviewed baseline')
    defaults = dict(line.split('=',1) for line in Path('/etc/default/ufw').read_text().splitlines() if line and not line.startswith('#') and '=' in line)
    expected_defaults = {'IPV6':'yes','MANAGE_BUILTINS':'no','IPT_SYSCTL':'/etc/ufw/sysctl.conf'}
    if any(defaults.get(k,'').strip().strip('\"') != v for k,v in expected_defaults.items()):
        raise SystemExit('Unreviewed UFW IPv6, builtin-chain or sysctl-file settings')
    sysctls = Path('/etc/ufw/sysctl.conf').read_text().splitlines()
    if any(line.strip() and not line.lstrip().startswith('#') and not line.strip().startswith(('net/ipv4/', 'net/ipv6/', 'net.ipv4.', 'net.ipv6.')) for line in sysctls):
        raise SystemExit('Sandbox requires exclusively namespaced network sysctls')
    boot = subprocess.run(['systemctl','is-enabled','ufw'],capture_output=True,text=True,timeout=15).stdout.strip()
    if boot not in ('enabled','disabled'):raise SystemExit('Unreviewed UFW boot state: '+boot)
    result = {'boot_enabled': boot, 'policy': policy, 'fingerprint': fingerprint(),
              'files': {f: (Path('/etc/ufw') / f).read_text() for f in FILES},
              'defaults': Path('/etc/default/ufw').read_text(), 'saved_rules': saved,
              'iptables': run('iptables-save'), 'ip6tables': run('ip6tables-save'),
              'forwarding': run('sysctl', '-n', 'net.ipv4.ip_forward').strip()}
    normalized = '\n'.join(re.sub(r'\[\d+:\d+\]', '[0:0]', line)
                           for text in (result['iptables'], result['ip6tables'])
                           for line in text.splitlines() if not line.startswith('#'))
    result['rules_fingerprint'] = hashlib.sha256(normalized.encode()).hexdigest()
    return result


def main():
    print(json.dumps(collect(json.load(sys.stdin))))


if __name__ == '__main__': main()
