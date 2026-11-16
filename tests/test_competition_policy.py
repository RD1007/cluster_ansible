#!/usr/bin/env python3
"""Offline regressions for identity safety, network boundaries and failed power sensors."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import contextlib
import io
import sys

ROOT = Path(__file__).resolve().parents[1]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    obj = importlib.util.module_from_spec(spec); spec.loader.exec_module(obj)
    return obj


enroll = module('enroll', 'scripts/enroll-user.py')
fw = module('firewall', 'roles/cluster_ufw/files/plan.py')
bmc = module('bmc', 'roles/bmc_power/files/collect.py')
limits = module('limits', 'roles/cluster_user_limits/files/apply_limits.py')


class PolicyTests(unittest.TestCase):
    def test_reservation_checks_both_uid_and_gid(self):
        self.assertEqual(enroll.choose_id([{'uid': 30000, 'gid': 30001}]), 30002)

    def test_no_missing_or_unlimited_accounting(self):
        user = {'name': 'guest1', 'kind': 'guest', 'limits': {
            'cpus_per_job': 2, 'cpus_total': 4, 'memory_mb_per_job': 2048, 'memory_mb_total': 4096,
            'gpus_per_job': 0, 'gpus_total': 0, 'running_jobs': 1, 'submitted_jobs': 3,
            'wall_minutes': 30, 'partitions': ['compute']}}
        config = {'cluster': 'cxl', 'accounts': {'guest': 'guests'}, 'users': [user]}
        plan = limits.commands(config)[0]
        self.assertIn('MaxTRESPerJob=cpu=2,mem=2048M,gres/gpu=0', plan['settings'])
        self.assertIn('MaxTRESPerUser=cpu=4,mem=4096M,gres/gpu=0', plan['settings'])
        user['limits']['cpus_total'] = 1
        with self.assertRaises(AssertionError): limits.commands(config)
        user['limits'].pop('cpus_total')
        with self.assertRaises(AssertionError): limits.commands(config)

    def test_team_unlimited_explicitly_clears_caps(self):
        user={'name':'rdillon9','kind':'team','limits':{'unlimited':True,'partitions':['compute']}}
        config={'cluster':'cxl','accounts':{'team':'phoenix'},'users':[user]}
        plan=limits.commands(config)[0]
        self.assertIn('MaxTRESPerJob=cpu=-1,mem=-1,gres/gpu=-1',plan['settings'])
        self.assertIn('MaxTRESPerUser=cpu=-1,mem=-1,gres/gpu=-1',plan['settings'])
        self.assertIn('MaxWall=-1',plan['settings'])
        self.assertIn('MaxJobsPerUser=-1',plan['settings'])
        self.assertIn('MaxSubmitJobsPerUser=-1',plan['settings'])

    def test_additional_users_cannot_select_unlimited(self):
        user={'name':'guest1','kind':'guest','limits':{'unlimited':True,'partitions':['compute']}}
        config={'cluster':'cxl','accounts':{'guest':'guests'},'users':[user]}
        with self.assertRaises(AssertionError):limits.commands(config)
        with self.assertRaises(ValueError):
            enroll.validate_user(dict(user,uid=30000,gid=30000,pubkey='not-used'))

    def network(self, role):
        return {'role': role, 'networks': {'admin':'10.10.0.0/24','users':'10.20.0.0/24',
                'opa1':'10.30.0.0/24','opa2':'10.40.0.0/24'}, 'admin_sources':['10.10.0.0/24'],
                'operator_address':'10.10.0.2','user_sources':['192.168.10.0/24'],
                'compute_addresses':['10.20.0.5','10.20.0.7','10.20.0.9'],
                'nuc_address':'10.10.0.2','login_address':'10.20.0.2','storage_address':'10.20.0.9',
                'dns_servers':['10.10.0.1'],'ntp_servers':['10.10.0.1'],
                'bmc_addresses':['10.10.0.105'],'external_ssh_destinations':['192.0.2.0/24'],
                'srun_ports':'60001:61000','allow_nuc_https':True}

    def test_guest_has_no_bmc_or_general_https_allowance(self):
        rules = fw.build(self.network('login'))
        self.assertFalse(any(r['direction']=='out' and r.get('port') in ('443','623') for r in rules))
        self.assertFalse(any(r['direction']=='out' and r['to_ip']=='any' for r in rules))
        self.assertTrue(any(r['direction']=='in' and r.get('port')=='60001:61000' for r in rules))
        self.assertTrue(any(r['to_ip']=='10.10.0.2' and r.get('port')=='6817' for r in rules))

    def test_overlap_and_missing_admin_recovery_fail(self):
        c=self.network('nuc');c['networks']['opa2']=c['networks']['admin']
        with self.assertRaises(AssertionError):fw.build(c)
        c=self.network('nuc');c['operator_address']='192.0.2.1'
        with self.assertRaises(AssertionError):fw.build(c)

    def test_combined_nuc_login_has_explicit_user_ssh_and_storage(self):
        c=self.network('nuc');c['login_address']=c['nuc_address'];c['login_on_nuc']=True
        with self.assertRaises(AssertionError):fw.build(c)
        c['shared_login_egress_reviewed']=True
        rules=fw.build(c)
        self.assertTrue(any(r['direction']=='in' and r['from_ip']=='192.168.10.0/24' and r.get('port')=='22' for r in rules))
        self.assertTrue(any(r['direction']=='out' and r['to_ip']=='10.20.0.9' and r.get('port')=='2049' for r in rules))
        import yaml
        inv=yaml.safe_load((ROOT/'inventories/competition/hosts.yml').read_text())
        self.assertEqual(list(inv['all']['children']['login']['hosts']),['brainard-6'])
        self.assertNotIn('phoenix-login', (ROOT/'inventories/competition/hosts.yml').read_text())

    def test_no_public_compute_exporters(self):
        rules=fw.build(self.network('compute'))
        for r in rules:
            if r['direction']=='in' and r.get('port') in ('9100','9835'):
                self.assertEqual(r['from_ip'],'10.10.0.2')

    def test_sensor_failure_is_absent_not_zero_and_read_only(self):
        targets=[{'name':'cxl05','address':'10.10.0.105','username':'metrics','password_file':'/private/cxl05'}]
        seen=[]
        def ok(argv, **kwargs):
            seen.append(argv)
            return subprocess.CompletedProcess(argv,0,'Instantaneous power reading: 1500 Watts\nPower reading state is: activated\n','')
        text=bmc.collect({'expected_nodes':3,'targets':targets},runner=ok,clock=lambda:1000)
        self.assertIn(' 1500',text)
        self.assertEqual(seen[0][-3:],['dcmi','power','reading'])
        self.assertIn('-f',seen[0]);self.assertNotIn('-P',seen[0])
        def fail(argv, **kwargs):raise subprocess.TimeoutExpired(argv,12)
        text=bmc.collect({'expected_nodes':3,'targets':targets},runner=fail,clock=lambda:1000)
        self.assertNotIn('phoenix_chassis_power_watts{',text)
        self.assertIn('collection_success{',text);self.assertIn(' 0\n',text)
        with self.assertRaises(ValueError):bmc.parse_watts('Instantaneous power reading: 100 Watts\nPower reading state is: deactivated')

    def test_registry_rerun_preserves_identity_without_deployment(self):
        import yaml
        public = yaml.safe_load((ROOT/'inventories/cxl/group_vars/all/users.yml').read_text())['users_ssh_users'][0]['pubkey']
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary); inv=root/'inventories/competition'
            (inv/'group_vars/all').mkdir(parents=True);(root/'accounts/competition').mkdir(parents=True)
            (inv/'group_vars/all/users.yml').write_text('cluster_accounts_team_users: []\n')
            key=root/'test.pub';key.write_text(public+'\n')
            values={'cpus_per_job':1,'cpus_total':2,'memory_mb_per_job':1024,'memory_mb_total':2048,
                    'gpus_per_job':0,'gpus_total':0,'running_jobs':1,'submitted_jobs':2,'wall_minutes':30,'partitions':['compute']}
            limitsfile=root/'limits.json';limitsfile.write_text(json.dumps(values))
            argv=['enroll-user.py','guest1','--public-key',str(key),'--limits-json',str(limitsfile),'--write']
            with patch.object(enroll,'ROOT',root),patch.object(sys,'argv',argv),contextlib.redirect_stdout(io.StringIO()):
                enroll.main();first=(root/'accounts/competition/guest1.yml').read_text()
                enroll.main();second=(root/'accounts/competition/guest1.yml').read_text()
            self.assertEqual(first,second)
            self.assertEqual(yaml.safe_load(first)['enrolled_guest1']['software_groups'],[])

    def test_account_creation_never_includes_slurm_role(self):
        import yaml
        plays=yaml.safe_load((ROOT/'playbooks/cluster_accounts.yml').read_text())
        self.assertEqual(plays[0]['roles'],['cluster_accounts'])
        self.assertTrue(plays[0]['any_errors_fatal'])


if __name__ == '__main__':
    unittest.main()
