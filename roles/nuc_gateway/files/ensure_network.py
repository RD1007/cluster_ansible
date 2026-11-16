#!/usr/bin/env python3
"""Activate only the reviewed saved NUC profiles if their static addresses are absent."""
import json
import subprocess
import sys


def addresses(interface):
    data = json.loads(subprocess.check_output(['ip', '-j', 'address', 'show', 'dev', interface], text=True, timeout=5))
    return [a['local'] + '/' + str(a['prefixlen']) for link in data for a in link['addr_info'] if a['family'] == 'inet']


def main():
    profiles = json.load(open(sys.argv[1]))
    changed = False
    for p in profiles:
        saved = subprocess.check_output(['nmcli', '-g', 'connection.interface-name,ipv4.addresses',
                                         'connection', 'show', p['uuid']], text=True, timeout=5).splitlines()
        assert saved[0] == p['interface'] and p['address'] in saved[1].split(','), 'Saved profile differs from reviewed network'
        if p['address'] not in addresses(p['interface']):
            subprocess.run(['nmcli', 'device', 'set', p['interface'], 'managed', 'yes'], check=True, timeout=5)
            subprocess.run(['nmcli', '--wait', '30', 'connection', 'up', p['uuid'], 'ifname', p['interface']],
                           check=True, stdout=subprocess.DEVNULL, timeout=35)
            assert p['address'] in addresses(p['interface']), 'Expected address did not return'
            changed = True
    print(json.dumps({'changed': changed, 'addresses_ready': True}))


if __name__ == '__main__':
    main()
