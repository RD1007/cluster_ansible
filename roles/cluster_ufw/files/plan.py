#!/usr/bin/env python3
"""Compile an explicit, bounded service policy. Pure planning, no firewall commands."""
import ipaddress
import json
import sys


def build(c):
    networks = {k: ipaddress.ip_network(c['networks'][k], strict=True) for k in ('admin', 'users', 'opa1', 'opa2')}
    assert all(n.version == 4 and n.prefixlen >= 8 for n in networks.values())
    assert all(not a.overlaps(b) for i, a in enumerate(networks.values()) for b in list(networks.values())[i+1:])
    def hosts(key):
        values = c[key]
        assert values, 'Missing ' + key
        return [str(ipaddress.IPv4Address(v)) for v in values]
    admin = [str(ipaddress.IPv4Network(v)) for v in c['admin_sources']]
    assert admin and all(ipaddress.ip_network(v).prefixlen > 0 for v in admin)
    operator = ipaddress.IPv4Address(c['operator_address'])
    assert any(operator in ipaddress.ip_network(s) for s in admin), 'Current operator must retain SSH'
    peers = hosts('compute_addresses')
    nuc, login, storage = [str(ipaddress.IPv4Address(c[k])) for k in ('nuc_address', 'login_address', 'storage_address')]
    colocated = c.get('login_on_nuc', False)
    if colocated:
        assert login == nuc, 'Combined login/controller must use the configured NUC service endpoint'
        assert c.get('shared_login_egress_reviewed', False), 'Review UID-aware user egress before enabling shared-host UFW'
    assert storage in peers and len(set(peers + [nuc, login])) == len(peers) + (1 if colocated else 2)
    role = c['role']; assert role in ('nuc', 'login', 'compute', 'storage')
    rules = []
    def rule(direction, src='any', dst='any', port=None, proto=None):
        d = dict(direction=direction, from_ip=src, to_ip=dst)
        if port is not None: d['port'] = str(port)
        if proto: d['proto'] = proto
        if d not in rules: rules.append(d)
    for source in admin: rule('in', source, port=22, proto='tcp')
    for dns in hosts('dns_servers'):
        for proto in ('tcp', 'udp'): rule('out', dst=dns, port=53, proto=proto)
    for ntp in hosts('ntp_servers'): rule('out', dst=ntp, port=123, proto='udp')
    if role == 'login':
        assert c['user_sources']
        for src in c['user_sources']:
            net=ipaddress.IPv4Network(src);assert net.prefixlen > 0
            rule('in', str(net), port=22, proto='tcp')
        for dst in c['external_ssh_destinations']:
            net=ipaddress.IPv4Network(dst);assert net.prefixlen > 0
            assert not net.overlaps(networks['admin']), 'Guest external SSH must not expose admin/BMC subnet'
            rule('out', dst=str(net), port=22, proto='tcp')
        rule('out', dst=nuc, port=6817, proto='tcp')
        rule('out', dst=nuc, port=6819, proto='tcp')
        rule('out', dst=storage, port=2049, proto='tcp')
        for peer in peers:
            rule('out', dst=peer, port=22, proto='tcp')
            rule('out', dst=peer, port=6818, proto='tcp')
            rule('in', peer, port=c['srun_ports'], proto='tcp')
    elif role == 'nuc':
        if colocated:
            assert c['user_sources']
            for src in c['user_sources']:
                net = ipaddress.IPv4Network(src); assert net.prefixlen > 0
                rule('in', str(net), port=22, proto='tcp')
            rule('out', dst=storage, port=2049, proto='tcp')
            for peer in peers: rule('in', peer, port=c['srun_ports'], proto='tcp')
            for dst in c['external_ssh_destinations']:
                net = ipaddress.IPv4Network(dst); assert net.prefixlen > 0
                assert not net.overlaps(networks['admin'])
                rule('out', dst=str(net), port=22, proto='tcp')
        for peer in peers + [login]: rule('in', peer, port=6817, proto='tcp')
        rule('in', login, port=6819, proto='tcp')
        for peer in peers:
            for port in (22,6818,9100,9835): rule('out', dst=peer, port=port, proto='tcp')
            rule('in', peer, port=c['srun_ports'], proto='tcp')
        rule('out', dst=login, port=22, proto='tcp')
        for bmc in c['bmc_addresses']:
            ip=str(ipaddress.IPv4Address(bmc));assert ipaddress.ip_address(ip) in networks['admin']
            rule('out', dst=ip, port=623, proto='udp')
            rule('out', dst=ip, port=443, proto='tcp')
        if c.get('allow_nuc_https'): rule('out', port=443, proto='tcp')
    else:
        rule('in', login, port=22, proto='tcp')
        rule('in', nuc, port=6818, proto='tcp')
        for port in (9100,9835): rule('in', nuc, port=port, proto='tcp')
        rule('out', dst=nuc, port=6817, proto='tcp')
        rule('out', dst=login, port=c['srun_ports'], proto='tcp')
        rule('out', dst=nuc, port=c['srun_ports'], proto='tcp')
        rule('out', dst=storage, port=2049, proto='tcp')
        # MPI/OPX bootstrap can use dynamic ports. Trust only exact compute peers,
        # not the entire users subnet, and the physically isolated OPA networks.
        for peer in peers:
            rule('in', peer);rule('out', dst=peer)
        for rail in ('opa1','opa2'):
            rule('in', str(networks[rail]), str(networks[rail]))
            rule('out', str(networks[rail]), str(networks[rail]))
        if role == 'storage':
            for peer in peers+[login]:rule('in', peer, port=2049, proto='tcp')
    for r in c.get('extra_rules', []):
        assert r['direction'] in ('in','out')
        for key in ('from_ip','to_ip'):
            if r.get(key,'any') != 'any': ipaddress.ip_network(r[key],strict=False)
        assert r.get('proto') in (None,'tcp','udp')
        assert r.get('port') is None or all(v.isdigit() and 0 < int(v) < 65536 for v in str(r['port']).split(':'))
        rule(**dict(direction=r['direction'],src=r.get('from_ip','any'),dst=r.get('to_ip','any'),port=r.get('port'),proto=r.get('proto')))
    return rules


if __name__ == '__main__':
    print(json.dumps(build(json.load(sys.stdin)),indent=2))
