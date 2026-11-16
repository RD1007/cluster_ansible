#!/usr/bin/env python3
"""Enrollment regressions: safe input, selected-user scope and read-only preflight."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]

def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    value = importlib.util.module_from_spec(spec); spec.loader.exec_module(value)
    return value

enroll = load('onboarding', 'scripts/enroll-user.py')
limits = load('accounting', 'roles/cluster_user_limits/files/apply_limits.py')
PUBLIC = json.loads((ROOT / 'vars/team-identities.json').read_text())['users'][0]['pubkey']
VALUES = dict(zip(enroll.LIMIT_KEYS, (2, 4, 2048, 4096, 0, 0, 1, 3, 30)), partitions=['compute'])

class OnboardingTests(unittest.TestCase):
    def user(self):
        return dict(name='visitor1', uid=30000, gid=30000, kind='guest',
                    pubkey=PUBLIC, software_groups=[], limits=dict(VALUES))

    def fixture(self, root):
        inventory = root / 'inventories/competition/group_vars/all'
        inventory.mkdir(parents=True)
        (inventory / 'users.yml').write_text('cluster_accounts_team_users: []\n')
        (root / 'inventories/cn5000').mkdir(parents=True)
        (root / 'accounts/competition').mkdir(parents=True)
        (root / 'vars').mkdir()
        (root / 'vars/competition-cluster.json').write_text(json.dumps({'controller': {'address': '10.0.0.1'}}))
        key = root / 'public key with spaces.pub'; key.write_text(PUBLIC + '\n')
        config = root / 'limits.json'; config.write_text(json.dumps(VALUES))
        return ['enroll-user.py', 'visitor1', '--public-key', str(key),
                '--limits-json', str(config), '--full-name', 'CORE visitor']

    def invoke(self, root, argv, runner=None):
        with patch.object(enroll, 'ROOT', root), patch.object(sys, 'argv', argv), contextlib.redirect_stdout(io.StringIO()):
            if runner:
                with patch.object(enroll.subprocess, 'run', side_effect=runner), patch.object(enroll.shutil, 'which', return_value='/venv/bin/ansible-playbook'):
                    enroll.main()
            else:
                enroll.main()

    def test_reject_private_key_options_and_multiline(self):
        for bad in ['-----BEGIN OPENSSH PRIVATE KEY-----', 'command="sh" ' + PUBLIC, PUBLIC + '\n' + PUBLIC]:
            with self.subTest(key=bad[:30]), self.assertRaises(ValueError):
                enroll.validate_user(dict(self.user(), pubkey=bad))

    def test_privilege_identity_and_description_checks(self):
        for change in [dict(name='gatech'), dict(name='guest;id'), dict(uid=True), dict(uid=60000),
                       dict(admin=True), dict(software_groups=['phoenix']), dict(comment='bad:field')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                enroll.validate_user(dict(self.user(), **change))
        self.assertIn('SHA256:', enroll.validate_user(dict(self.user(), comment='CORE visitor')))

    def test_limits_are_finite_consistent_and_not_booleans(self):
        for change in [dict(unlimited=True), dict(cpus_per_job=5), dict(cpus_total=True),
                       dict(gpus_total=-1), dict(running_jobs=4), dict(partitions=['compute', 'compute'])]:
            user = self.user(); user['limits'].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError): enroll.validate_user(user)

    def test_write_only_and_rerun_preserve_identity(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); argv = self.fixture(root) + ['--write']
            self.invoke(root, argv)
            first = (root / 'accounts/competition/visitor1.yml').read_text()
            self.invoke(root, argv)
            self.assertEqual(first, (root / 'accounts/competition/visitor1.yml').read_text())
            self.assertEqual(yaml.safe_load(first)['enrolled_visitor1']['comment'], 'CORE visitor')
            with self.assertRaises(ValueError): self.invoke(root, argv + ['--uid', '30001'])

    def test_decline_leaves_no_registry(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); argv = self.fixture(root)
            with patch.object(sys.stdin, 'isatty', return_value=True), patch('builtins.input', return_value='0'):
                self.invoke(root, argv)
            self.assertEqual(list((root / 'accounts/competition').glob('*.yml')), [])

    def test_argv_uses_reviewed_transport_and_single_user_flags(self):
        real_run = subprocess.run
        for mode, includes_slurm, applies in [('--apply', True, True), ('--apply-os', False, True), ('--preflight', True, False)]:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as d:
                root = Path(d); argv = self.fixture(root) + [mode, '--no-ask-become-pass']
                seen = []
                def run(command, **kwargs):
                    if command[0] == 'ssh-keygen': return real_run(command, **kwargs)
                    seen.append(command)
                    return subprocess.CompletedProcess(command, 0)
                self.invoke(root, argv, run)
                self.assertEqual(len(seen), 1)
                command = seen[0]
                self.assertEqual(command[command.index('-i') + 1], str(root / 'inventories/cn5000'))
                extra = json.loads(command[command.index('--extra-vars') + 1])
                self.assertEqual(extra['cluster_enroll_name'], 'visitor1')
                self.assertEqual(extra['onboarding_include_slurm'], includes_slurm)
                self.assertEqual(extra['onboarding_apply'], applies)
                self.assertFalse(extra['onboarding_allow_existing'])
                self.assertNotIn('--limit', command)

    def test_failed_deployment_keeps_registry_for_recovery(self):
        real_run = subprocess.run
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); argv = self.fixture(root) + ['--apply']
            def run(command, **kwargs):
                if command[0] == 'ssh-keygen': return real_run(command, **kwargs)
                self.assertIn('--ask-become-pass', command)
                raise subprocess.CalledProcessError(2, command)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(subprocess.CalledProcessError):
                self.invoke(root, argv, run)
            self.assertTrue((root / 'accounts/competition/visitor1.yml').exists())

    def plan(self):
        config = dict(cluster='cxl', users=[self.user()], accounts={'guest': 'guests'})
        return config, limits.commands(config)

    def queries(self, *args):
        if args == ('show', 'cluster', 'format=Cluster'): return ['cxl']
        if args == ('show', 'assoc', 'format=User,QOS'): return ['rdillon9|normal']
        if args[0:2] == ('show', 'assoc'): return []
        raise AssertionError(args)

    def control(self, command, **kwargs):
        self.assertNotIn('-i', command)
        if command[1:] == ['show', 'config']: return 'AccountingStorageEnforce = associations,limits,qos\n'
        if command[1:] == ['show', 'partition', '-o']: return 'PartitionName=compute State=UP\n'
        raise AssertionError(command)

    def test_scheduler_preflight_queries_only(self):
        config, plans = self.plan()
        with patch.object(limits, 'query', side_effect=self.queries), patch.object(limits.subprocess, 'check_output', side_effect=self.control):
            limits.preflight(config, plans)
            plans[0]['partitions'] = ['missing']
            with self.assertRaisesRegex(AssertionError, 'Unknown partition'): limits.preflight(config, plans)

    def test_refuse_controller_without_qos_enforcement(self):
        config, plans = self.plan()
        with patch.object(limits, 'query', side_effect=self.queries), patch.object(limits.subprocess, 'check_output', return_value='AccountingStorageEnforce = associations\n'):
            with self.assertRaisesRegex(AssertionError, 'Controller must already enforce'): limits.preflight(config, plans)

    def test_refuse_alternate_association_or_shared_qos(self):
        config, plans = self.plan()
        for alternate, shared in [(True, False), (False, True)]:
            def queries(*args):
                if args == ('show', 'assoc', 'format=User,QOS') and shared: return ['someone_else|user_visitor1']
                if args[0:2] == ('show', 'assoc') and args[-1] == 'format=Account,Partition' and alternate: return ['phoenix|compute']
                return self.queries(*args)
            with patch.object(limits, 'query', side_effect=queries), patch.object(limits.subprocess, 'check_output', side_effect=self.control):
                with self.assertRaises(AssertionError): limits.preflight(config, plans)

    def test_verify_rejects_unrestricted_qos_path(self):
        config, plans = self.plan()
        with patch.object(limits, 'query', return_value=['guests|compute|normal,user_visitor1|user_visitor1']):
            with self.assertRaisesRegex(AssertionError, 'Association verification failed'): limits.verify(config, plans)
        with patch.object(limits, 'query', side_effect=[['guests|compute|user_visitor1|user_visitor1'], ['guests|None']]):
            limits.verify(config, plans)

if __name__ == '__main__':
    unittest.main()
