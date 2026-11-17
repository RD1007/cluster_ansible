#!/usr/bin/env python3
"""Exercise shared configuration ownership without SSH, users, packages or daemons."""
import contextlib
import io
import importlib.util
import itertools
import json
from pathlib import Path
import re
import shlex
import tempfile
import sys
import unittest
from unittest.mock import patch

import jinja2
import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('monitoring', ROOT / 'filter_plugins/phoenix_monitoring.py')
monitoring = importlib.util.module_from_spec(spec)
spec.loader.exec_module(monitoring)
ENV = jinja2.Environment(undefined=jinja2.StrictUndefined, trim_blocks=True, keep_trailing_newline=True)
ENV.filters['to_json'] = json.dumps
NODES = [{'name': 'cxl05', 'address': '10.0.0.5'}, {'name': 'cxl07', 'address': '10.0.0.7'},
         {'name': 'cxl09', 'address': '10.0.0.9'}]


def render(path, **values):
    return ENV.from_string((ROOT / path).read_text()).render(**values)


def model(booth=True, competition=False, cpu=True, slurm=True, bmc=False, scope='full'):
    values = dict(nuc_monitoring_booth_enabled=booth, nuc_monitoring_competition_enabled=competition,
                  nuc_monitoring_slurm_source_enabled=slurm, bmc_power_enabled=bmc,
                  nuc_monitoring_competition_nodes=NODES, nuc_monitoring_cpu_nodes=NODES if cpu else [],
                  nuc_monitoring_test_targets=[], nuc_monitoring_config_scope=scope,
                  pdu_monitoring_host='140.221.169.160',
                  nuc_monitoring_pdu_scrape_interval='1s', nuc_monitoring_pdu_scrape_timeout='900ms')
    catalog = yaml.safe_load(render('roles/nuc_monitoring/templates/scrape-jobs.yml.j2', **values))
    base = yaml.safe_load(render('roles/nuc_monitoring/templates/prometheus.yml.j2', **values))
    flags = dict(booth=booth, competition=competition, cpu=cpu, slurm=slurm)
    return catalog, base, flags


class CleanupTests(unittest.TestCase):
    def test_current_job_labels_targets_and_intervals(self):
        catalog, base, flags = model()
        actual = monitoring.prometheus_config({}, catalog, 'full', flags, base)
        names = [job['job_name'] for job in actual['scrape_configs']]
        self.assertEqual(set(names), {'nuc-host', 'nuc-prometheus', 'nuc-alertmanager',
                                      'cxl-hosts-cpu', 'cxl-gpus', 'team-pdu', 'cxl-slurm-controller'})
        for name in ('cxl-hosts-cpu', 'cxl-gpus'):
            self.assertEqual(catalog[name]['scrape_interval'], '15s')
        self.assertEqual(catalog['team-pdu']['scrape_interval'], '1s')
        self.assertEqual(catalog['team-pdu']['scrape_timeout'], '900ms')
        self.assertEqual(catalog['cxl-slurm-controller']['scrape_interval'], '30s')
        self.assertEqual([s['targets'][0] for s in catalog['cxl-gpus']['static_configs']],
                         ['10.0.0.5:9835', '10.0.0.7:9835', '10.0.0.9:9835'])

    def test_full_feature_matrix_and_idempotence(self):
        for booth, competition, cpu, slurm, bmc in itertools.product((False, True), repeat=5):
            with self.subTest(booth=booth, competition=competition, cpu=cpu, slurm=slurm, bmc=bmc):
                catalog, base, flags = model(booth, competition, cpu, slurm, bmc)
                result = monitoring.prometheus_config({}, catalog, 'full', flags, base)
                self.assertEqual(result, monitoring.prometheus_config(result, catalog, 'full', flags, base))
                names = [job['job_name'] for job in result['scrape_configs']]
                self.assertEqual(len(names), len(set(names)))
                self.assertFalse({'cxl-hosts-cpu', 'cxl-hosts-and-slurm'} <= set(names))
                self.assertEqual('cxl-slurm-controller' in names, slurm)
                self.assertEqual('team-pdu' in names, booth)

    def test_every_scope_preserves_unrelated_integrations(self):
        custom = {'job_name': 'site-extra', 'static_configs': [{'targets': ['127.0.0.1:9199']}]}
        existing = {'scrape_configs': [custom], 'rule_files': ['/etc/prometheus/site.yml'],
                    'remote_write': [{'url': 'https://example.invalid/write'}]}
        for scope in ('full', 'booth', 'cpu', 'slurm', 'bmc'):
            catalog, base, flags = model(scope=scope)
            result = monitoring.prometheus_config(existing, catalog, scope, flags, base)
            self.assertIn(custom, result['scrape_configs'])
            self.assertIn('/etc/prometheus/site.yml', result['rule_files'])
            self.assertEqual(result['remote_write'], existing['remote_write'])
            self.assertEqual(result, monitoring.prometheus_config(result, catalog, scope, flags, base))

    def test_partial_jobs_do_not_remove_other_features(self):
        catalog, base, flags = model()
        result = monitoring.prometheus_config({}, catalog, 'full', flags, base)
        expected = {j['job_name'] for j in result['scrape_configs']}
        for scope in ('booth', 'cpu', 'slurm', 'bmc'):
            result = monitoring.prometheus_config(result, catalog, scope, flags, base)
            self.assertEqual({j['job_name'] for j in result['scrape_configs']}, expected)

    def test_duplicates_and_full_cluster_cpu_overlap_require_review(self):
        catalog, base, flags = model()
        with self.assertRaises(ValueError):
            monitoring.prometheus_config({'scrape_configs': [catalog['nuc-host']] * 2}, catalog, 'full', flags, base)
        with self.assertRaises(ValueError):
            monitoring.prometheus_config({'scrape_configs': [catalog['cxl-hosts-and-slurm']]}, catalog, 'cpu', flags, base)
        result = monitoring.prometheus_config({'scrape_configs': [catalog['cxl-hosts-and-slurm']]}, catalog, 'booth', flags, base)
        self.assertNotIn('cxl-hosts-cpu', [j['job_name'] for j in result['scrape_configs']])

    def test_source_exporter_retains_controller_services_with_bmc(self):
        for bmc in (False, True):
            text = render('roles/nuc_node_exporter/templates/defaults.j2', nuc_node_exporter_source_enabled=True,
                          nuc_node_exporter_bmc_enabled=bmc, nuc_node_exporter_textfile_dir='/var/lib/prometheus/node-exporter')
            args = shlex.split(shlex.split(text)[0].split('=', 1)[1])
            self.assertIn('--web.listen-address=127.0.0.1:9100', args)
            self.assertIn('--collector.textfile.directory=/var/lib/prometheus/node-exporter', args)
            pattern = next(a.split('=', 1)[1] for a in args if a.startswith('--collector.systemd.unit-include='))
            for service in ('slurmctld', 'slurmdbd', 'munge', 'mariadb', 'grafana-server'):
                self.assertTrue(re.fullmatch(pattern, service + '.service'))

    def test_exporter_guard_rejects_removing_custom_flags_or_collectors(self):
        proposed = render('roles/nuc_node_exporter/templates/defaults.j2', nuc_node_exporter_source_enabled=True,
                          nuc_node_exporter_bmc_enabled=True, nuc_node_exporter_textfile_dir='/var/lib/prometheus/node-exporter')
        self.assertTrue(monitoring.exporter_args_safe(proposed, proposed))
        with self.assertRaises(ValueError):
            monitoring.exporter_args_safe('ARGS="--collector.nfs"', proposed)
        with self.assertRaises(ValueError):
            monitoring.exporter_args_safe(proposed, 'ARGS="--collector.systemd"')

    def test_storage_reapplication_cannot_reopen_restricted_shares(self):
        spec = importlib.util.spec_from_file_location('storage', ROOT / 'filter_plugins/phoenix_storage.py')
        storage = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(storage)
        existing = {'exists': True, 'mode': '2770', 'gr_name': 'phoenix'}
        self.assertTrue(storage.directory_policy_safe(existing, {'path': '/projects/phoenix', 'mode': '2770', 'group': 'phoenix'}))
        with self.assertRaises(ValueError):
            storage.directory_policy_safe(existing, {'path': '/projects/apps', 'mode': '0775', 'group': 'sudo'})
        with self.assertRaises(ValueError):
            storage.directory_policy_safe({'exists': True, 'mode': '0711', 'gr_name': 'root'},
                                          {'path': '/shared/home', 'mode': '0755', 'group': 'root'})
        self.assertTrue(storage.directory_policy_safe({'exists': False}, {'path': '/projects/apps', 'mode': '0775'}))

    def test_hosts_normalization_keeps_unmanaged_aliases_and_is_idempotent(self):
        tasks = yaml.safe_load((ROOT / 'roles/slurm_source_install/tasks/main.yml').read_text())
        task = next(t for t in tasks if t['name'] == 'Normalize only the managed cluster names in local hosts files')
        original_code = task['ansible.builtin.command']['argv'][2]
        profile = json.loads((ROOT / 'vars/competition-cluster.json').read_text())
        with tempfile.TemporaryDirectory() as temporary:
            hosts = Path(temporary) / 'hosts'
            hosts.write_text('127.0.0.1 localhost\n10.22.51.5 cxl05 keep-alias # preserve me\n192.0.2.50 other-host\n')
            code = original_code.replace("'/etc/hosts'", repr(str(hosts))).replace("dir='/etc'", 'dir=' + repr(temporary))
            with patch.object(sys, 'argv', ['python3', json.dumps(profile)]), contextlib.redirect_stdout(io.StringIO()):
                exec(compile(code, 'hosts-normalizer', 'exec'), {})
                first = hosts.read_text()
                exec(compile(code, 'hosts-normalizer', 'exec'), {})
            self.assertEqual(first, hosts.read_text())
            self.assertIn('10.22.51.5 keep-alias # preserve me', first)
            self.assertIn('192.0.2.50 other-host', first)
            self.assertIn('10.0.0.1 brainard-6 brainard-6.cc.gatech.edu cxl-admin.scc.gatech.edu', first)
            for node in profile['nodes']:
                self.assertIn(node['address'] + ' ' + node['name'], first)

    def test_utilities_export_keeps_exact_clients_readonly_and_root_squashed(self):
        # Historical export template remains supported only for archived deployments.
        plays = yaml.safe_load((ROOT / 'playbooks/slurm_utilities_legacy.yml').read_text())
        task = next(t for p in plays for t in p.get('tasks', [])
                    if t['name'] == 'Configure a restricted export only when no existing entry is present')
        environment = jinja2.Environment(undefined=jinja2.StrictUndefined)
        environment.filters['regex_replace'] = lambda value, pattern, replacement: re.sub(pattern, replacement, value)
        text = environment.from_string(task['ansible.builtin.copy']['content']).render(
            slurm_source_utilities_clients=[{'address': address} for address in ['10.0.0.1', '10.0.0.5', '10.0.0.7']])
        lines = [line for line in text.splitlines() if line and not line.startswith('#')]
        self.assertEqual(lines, ['/srv/cxl/utilities ' + ' '.join(
            address + '(ro,sync,root_squash,no_subtree_check)' for address in ['10.0.0.1', '10.0.0.5', '10.0.0.7'])])

    def test_shared_admin_allowlist_stays_separate_from_guest_registry(self):
        registry = json.loads((ROOT / 'vars/team-identities.json').read_text())
        self.assertEqual(registry['gatech_members'], [u['name'] for u in registry['users']])
        self.assertEqual(len(set(u['uid'] for u in registry['users'])), 6)
        self.assertTrue(all(not u['admin'] and u['kind'] == 'team' for u in registry['users']))
        self.assertTrue(all(u['limits'] == {'unlimited': True, 'partitions': ['compute']} for u in registry['users']))

    def test_source_pam_block_keeps_local_module_and_enforcement(self):
        block = render('roles/compute_pam/templates/adoption.j2',
                       compute_pam_module='/usr/local/lib/slurm/26.05.6/security/pam_slurm_adopt.so')
        self.assertIn('account sufficient pam_access.so accessfile=/etc/security/cxl-slurm-admins.conf', block)
        self.assertIn('account required /usr/local/lib/slurm/26.05.6/security/pam_slurm_adopt.so', block)
        self.assertIn('action_no_jobs=deny action_adopt_failure=deny action_generic_failure=deny', block)
        self.assertIn('@include cxl-slurm-session', block)
        self.assertNotIn('/utilities/', block)

    def test_workload_choices_and_standalone_hpl_recipe_pins_are_preserved(self):
        policy = json.loads((ROOT / 'vars/opa-runtime.json').read_text())
        self.assertEqual(policy, {'login_gdrcopy': True, 'openmpi_gdrcopy': False,
                                  'hpl_gdrcopy': False, 'nccl_gdrcopy': True})
        pins = json.loads((ROOT / 'vars/hpl-software.json').read_text())['cpu']
        definition = (ROOT / 'hpl-ansible/containers/hpl-cpu.def').read_text()
        for key, value in [('HPL_VERSION', pins['version']), ('HPL_SHA256', pins['sha256']),
                           ('BLIS_TAG', pins['blis_tag']), ('BLIS_COMMIT', pins['blis_commit'])]:
            self.assertIn(key + '=' + value, definition)


if __name__ == '__main__':
    unittest.main()
