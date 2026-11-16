#!/usr/bin/env python3
"""Compile the current private-network UFW policy. No live firewall operations."""
import argparse
import ipaddress
import hashlib
import json
from pathlib import Path
import re

FILES = ('before.rules', 'before6.rules', 'after.rules', 'after6.rules',
         'user.rules', 'user6.rules', 'ufw.conf', 'sysctl.conf')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def build(topology, settings, host):
    net = ipaddress.ip_network(settings['private_network'], strict=True)
    controller = topology['controller']
    nodes = topology['nodes']
    hosts = [controller, *nodes]
    addresses = [str(ipaddress.ip_address(h['address'])) for h in hosts]
    require(len(addresses) == len(set(addresses)), 'Duplicate host addresses')
    require(all(ipaddress.ip_address(a) in net for a in addresses), 'Host outside private network')
    require(host in [h['name'] for h in hosts], 'Unknown host')
    for field in ('nuc_private_interface', 'nuc_uplink_interface', 'compute_interface'):
        require(re.fullmatch(r'[a-zA-Z0-9_-]{1,15}', settings[field]), 'Invalid interface')
    require(settings['nuc_private_interface'] != settings['nuc_uplink_interface'], 'Interfaces overlap')
    require(settings['dynamic_ports'] == '1024:65535', 'Review changed compatibility range')
    require(settings['exporter_ports'] == '9100,9835', 'Review changed exporter endpoints')
    selected = next(h for h in hosts if h['name'] == host)
    is_nuc = host == controller['name']
    interface = settings['nuc_private_interface'] if is_nuc else settings['compute_interface']
    address = selected['address']
    commands = []
    def rule(action, direction, proto=None, source='any', ports=None, iface=interface, destination=address):
        args = [action, direction, 'on', iface]
        if proto: args += ['proto', proto]
        args += ['from', source, 'to', destination]
        if ports: args += ['port', ports]
        commands.append(args)
    if is_nuc:
        rule('allow', 'in', 'tcp', str(net), '22')
        for proto in ('tcp', 'udp'): rule('allow', 'in', proto, str(net), '53')
        rule('allow', 'in', 'udp', 'any', '67', destination='any')
        rule('allow', 'in', 'udp', str(net), '123')
        if topology.get('home_storage', {}).get('server') == host:
            rule('allow', 'in', 'tcp', topology['home_storage']['export_clients'], '2049')
        for n in nodes:
            rule('allow', 'in', 'tcp', n['address'], '6817,6819')
            for proto in ('tcp', 'udp'):
                rule('allow', 'in', proto, n['address'], '111')
                rule('allow', 'in', proto, n['address'], settings['dynamic_ports'])
        commands.append(['route', 'allow', 'in', 'on', interface, 'out', 'on', settings['nuc_uplink_interface'], 'from', str(net), 'to', 'any'])
        for family in ('any',):
            rule('deny', 'out', 'udp', 'any', '1900,5353', iface=settings['nuc_uplink_interface'], destination=family)
    else:
        rule('allow', 'in', 'tcp', controller['address'], '22,6818,9100,9835')
        # An exporter denial must precede the broad peer compatibility allowance.
        rule('deny', 'in', 'tcp', 'any', settings['exporter_ports'])
        trusted = [h for h in hosts if h['name'] != host]
        for peer in trusted:
            rule('allow', 'in', 'tcp', peer['address'], '22,6818')
            if host == topology['storage']:
                for proto in ('tcp', 'udp'): rule('allow', 'in', proto, peer['address'], '111')
            for proto in ('tcp', 'udp'):
                rule('allow', 'in', proto, peer['address'], settings['dynamic_ports'])
    return {'profile': settings['profile'], 'host': host, 'address': address, 'is_nuc': is_nuc,
            'private_network': str(net), 'private_interface': interface, 'uplink_interface': settings['nuc_uplink_interface'] if is_nuc else None,
            'uplink_address': settings['nuc_uplink_address'] if is_nuc else None,
            'commands': commands, 'defaults': {'incoming': 'deny', 'outgoing': 'allow', 'routed': 'deny'}}


def before_rules(text, policy):
    """Preserve unrelated chains and NAT. Patch only our exact duplicate and boundary."""
    if not policy['is_nuc']: return text
    lines = text.splitlines()
    exact = f"-A POSTROUTING -s {policy['private_network']} -o {policy['uplink_interface']} -j MASQUERADE"
    # Never silently guess about another NAT spelling or another owner.
    require(lines.count(exact) <= 1, 'Duplicate saved cluster NAT rules require review')
    if exact in lines:
        index = lines.index(exact)
        begin = max(i for i in range(index) if lines[i].startswith('*'))
        end = next(i for i in range(index, len(lines)) if lines[i] == 'COMMIT')
        require(lines[begin] == '*nat', 'Cluster NAT rule is in an unexpected table')
        lines.pop(index)
        body = [s for s in lines[begin + 1:end - 1] if s.strip() and not s.startswith('#')]
        if body == [':POSTROUTING ACCEPT [0:0]']:
            del lines[begin:end]
    marker = '# BEGIN PHOENIX UPLINK BOUNDARY'
    require(marker not in lines, 'Existing current-profile boundary requires reviewed refresh')
    anchor = '-A ufw-before-input -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT'
    # IPv6 uses ufw6-before-input; stateful replies precede our boundary.
    if anchor not in lines: anchor = anchor.replace('ufw-before', 'ufw6-before')
    require(lines.count(anchor) == 1, 'Unrecognized established-input handling')
    chain = anchor.split()[1]
    additions = [marker,
                 f"-A {chain} -i {policy['uplink_interface']} -p tcp -j DROP",
                 f"-A {chain} -i {policy['uplink_interface']} -p udp -j DROP",
                 '# END PHOENIX UPLINK BOUNDARY']
    if chain == 'ufw-before-input':
        additions += [f"-A {chain} -i {policy['private_interface']} -s 0.0.0.0/32 -d 255.255.255.255/32 -p udp --sport 68 --dport 67 -j ACCEPT"]
    at = lines.index(anchor) + 1
    lines[at:at] = additions
    return '\n'.join(lines) + '\n'


BUNDLE_FILES = ('current.py', 'collect_current.py', 'recovery.py', 'transition.py',
                'sandbox.py', 'timer_entry.py', 'preflight.py',
                'phoenix-firewall-rollback@.service', 'phoenix-firewall-rollback@.timer',
                'topology.json', 'settings.json')


def load_inputs():
    base=Path(__file__).resolve().parent
    topology=base/'topology.json';settings=base/'settings.json'
    if not topology.exists():topology=base.parents[2]/'vars/competition-cluster.json'
    if not settings.exists():settings=base.parents[2]/'vars/firewall-current.json'
    return json.loads(topology.read_text()),json.loads(settings.read_text())


def bundle_sources():
    base=Path(__file__).resolve().parent
    aliases={'topology.json':'competition-cluster.json','settings.json':'firewall-current.json'}
    result=[]
    for name in BUNDLE_FILES:
        path=base/name
        if not path.exists():
            path=(base.parent/'templates'/name if name.endswith(('.service','.timer'))
                  else base.parents[2]/'vars'/aliases.get(name,name))
        result.append({'name':name,'source':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    return result


def source_manifest():
    return {entry['name']:entry['sha256'] for entry in bundle_sources()}


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--topology', type=Path, required=True)
    p.add_argument('--settings', type=Path, required=True)
    p.add_argument('--host', required=True)
    a = p.parse_args()
    print(json.dumps(build(json.loads(a.topology.read_text()), json.loads(a.settings.read_text()), a.host), indent=2))


if __name__ == '__main__': main()
