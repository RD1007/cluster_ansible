#!/usr/bin/env python3
"""Current-network boundaries, compatibility exceptions and safe before-rule edits."""
import copy
import importlib.util
import ipaddress
import json
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('current',ROOT/'roles/cluster_ufw/files/current.py')
current=importlib.util.module_from_spec(spec);spec.loader.exec_module(current)
TOPOLOGY=json.loads((ROOT/'vars/competition-cluster.json').read_text())
SETTINGS=json.loads((ROOT/'vars/firewall-current.json').read_text())


def accepts(policy, interface, source, port, proto='tcp'):
    for rule in policy['commands']:
        if rule[0]=='route' or rule[1]!='in':continue
        if rule[rule.index('on')+1]!=interface:continue
        if 'proto' in rule and rule[rule.index('proto')+1]!=proto:continue
        network=rule[rule.index('from')+1]
        if network!='any' and ipaddress.ip_address(source) not in ipaddress.ip_network(network):continue
        ports=rule[rule.index('port')+1].split(',') if 'port' in rule else []
        if ports and not any((int(p.split(':')[0])<=port<=int(p.split(':')[-1])) for p in ports):continue
        return rule[0]=='allow'
    return False


class CurrentFirewallTests(unittest.TestCase):
    def plan(self, host='brainard-6'):return current.build(TOPOLOGY,SETTINGS,host)

    def test_private_ssh_and_interface_boundary(self):
        p=self.plan()
        self.assertTrue(accepts(p,'enp86s0','10.0.1.10',22))
        self.assertFalse(accepts(p,'enx6c6e072e714e','10.0.0.5',6817))
        self.assertFalse(accepts(p,'enp86s0','140.221.169.129',22))

    def test_compute_peers_cannot_use_exporter_exception(self):
        for host in ('cxl05','cxl07','cxl09'):
            p=self.plan(host)
            peer='10.0.0.5' if host!='cxl05' else '10.0.0.7'
            for port in (9100,9835):
                self.assertTrue(accepts(p,'eno1np0','10.0.0.1',port))
                self.assertFalse(accepts(p,'eno1np0',peer,port))
            self.assertTrue(accepts(p,'eno1np0',peer,50000))
            self.assertTrue(accepts(p,'eno1np0',peer,50001,'udp'))
            self.assertFalse(accepts(p,'eno1np0','10.0.1.10',22))

    def test_nfs_homes_allow_private_subnet_but_job_callbacks_do_not(self):
        for host, interface in [('brainard-6','enp86s0'),('cxl09','eno1np0')]:
            p=self.plan(host)
            for port in (111,2049,50000):
                self.assertEqual(accepts(p,interface,'10.0.0.5',port), port != 111 or host == 'brainard-6' or host == TOPOLOGY['storage'])
                self.assertEqual(accepts(p,interface,'10.0.1.10',port), host == 'brainard-6' and port == 2049)

    def test_dhcp_allows_initial_source_without_lease(self):
        self.assertTrue(accepts(self.plan(),'enp86s0','0.0.0.0',67,'udp'))
        self.assertFalse(accepts(self.plan(),'enx6c6e072e714e','0.0.0.0',67,'udp'))

    def test_outbound_and_gateway_policy_preserve_downloads(self):
        p=self.plan()
        self.assertEqual(p['defaults'],{'incoming':'deny','outgoing':'allow','routed':'deny'})
        self.assertIn(['route','allow','in','on','enp86s0','out','on','enx6c6e072e714e','from','10.0.0.0/16','to','any'],p['commands'])
        self.assertFalse(any(r[0]=='route' for r in self.plan('cxl07')['commands']))

    def test_bad_topology_is_rejected(self):
        with self.assertRaises(ValueError):self.plan('unknown')
        topology=copy.deepcopy(TOPOLOGY);topology['nodes'][0]['address']='192.0.2.5'
        with self.assertRaises(ValueError):current.build(topology,SETTINGS,'cxl05')
        topology['nodes'][0]['address']=TOPOLOGY['controller']['address']
        with self.assertRaises(ValueError):current.build(topology,SETTINGS,'cxl05')

    def before(self, ipv6=False, extra_nat=''):
        prefix='ufw6' if ipv6 else 'ufw'
        return ('' if ipv6 else '*nat\n:POSTROUTING ACCEPT [0:0]\n'
                '-A POSTROUTING -s 10.0.0.0/16 -o enx6c6e072e714e -j MASQUERADE\n'+extra_nat+'COMMIT\n')+(
            f'*filter\n-A {prefix}-before-input -i lo -j ACCEPT\n'
            f'-A {prefix}-before-input -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT\n'
            f'-A {prefix}-before-input -p icmp -j ACCEPT\n'
            f'-A {prefix}-before-input -p udp --dport 5353 -j ACCEPT\nCOMMIT\n')

    def test_boundary_follows_established_and_precedes_discovery_both_families(self):
        for family in (False,True):
            result=current.before_rules(self.before(family),self.plan())
            self.assertLess(result.index('RELATED,ESTABLISHED'),result.index('UPLINK BOUNDARY'))
            self.assertLess(result.index('-i enx6c6e072e714e -p udp -j DROP'),result.index('--dport 5353'))
            self.assertIn('-p icmp -j ACCEPT',result)
            self.assertNotIn('*nat',result)

    def test_other_nat_rules_are_preserved(self):
        extra='-A POSTROUTING -j LIBVIRT_PRT\n'
        result=current.before_rules(self.before(extra_nat=extra),self.plan())
        self.assertIn('*nat',result);self.assertIn(extra,result)
        self.assertNotIn('-s 10.0.0.0/16 -o enx6c6e072e714e -j MASQUERADE',result)

    def test_unknown_or_already_managed_before_rules_require_review(self):
        for value in ['*filter\nCOMMIT\n',current.before_rules(self.before(),self.plan())]:
            with self.assertRaises(ValueError):current.before_rules(value,self.plan())

    def test_compute_before_rules_are_unchanged(self):
        original=self.before();self.assertEqual(current.before_rules(original,self.plan('cxl07')),original)


if __name__=='__main__':unittest.main()
