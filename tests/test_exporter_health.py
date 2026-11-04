#!/usr/bin/env python3
"""Check monitoring failure signals, without nodes or hardware."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('health', ROOT / 'roles/cxl_exporters/files/health_textfile.py')
health = importlib.util.module_from_spec(spec)
spec.loader.exec_module(health)


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.config = {'mounts': [{'path': '/projects', 'types': ['nfs4']}], 'services': ['slurmd.service']}
        self.active = lambda unit: subprocess.CompletedProcess([], 0, 'active\n', '')

    def test_missing_mount_is_not_hidden_by_healthy_root_filesystem(self):
        value = health.collect(self.config, '1 0 8:1 / / rw - ext4 /dev/root rw\n', self.active)
        self.assertIn('cxl_mount_present{mountpoint="/projects"} 0', value)
        self.assertIn('cxl_health_collection_success 1', value)

    def test_local_directory_or_wrong_mount_type_is_not_a_shared_mount(self):
        value = health.collect(self.config, '2 1 8:1 / /projects rw - ext4 /dev/root rw\n', self.active)
        self.assertIn('cxl_mount_present{mountpoint="/projects"} 0', value)
        value = health.collect(self.config, '2 1 0:1 / /projects rw - nfs4 cxl09:/srv/cxl/projects rw\n', self.active)
        self.assertIn('cxl_mount_present{mountpoint="/projects"} 1', value)

    def test_service_down_differs_from_collector_command_failure(self):
        down = lambda unit: subprocess.CompletedProcess([], 3, 'inactive\n', '')
        value = health.collect(self.config, '', down)
        self.assertIn('cxl_service_active{service="slurmd.service"} 0', value)
        self.assertIn('cxl_health_collection_success 1', value)
        def timeout(unit):
            raise subprocess.TimeoutExpired('systemctl', 5)
        self.assertIn('cxl_health_collection_success 0', health.collect(self.config, '', timeout))

    def test_corrupted_cached_exporter_is_rejected_before_deployment(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'nvidia_gpu_exporter-nvml_1.17.0_linux_x86_64.tar.gz').write_bytes(b'corrupt')
            result = subprocess.run([sys.executable, str(ROOT / 'scripts/stage-cxl-exporters.py'), '--directory', tmp],
                                    capture_output=True, text=True, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Cached artifact checksum differs', result.stderr)
            self.assertFalse(Path(tmp, 'nvidia_gpu_exporter').exists())


class SlurmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('slurm_metrics', ROOT / 'roles/cxl_exporters/files/slurm_textfile.py')
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def node(self, name, cpus):
        return {'name': name, 'cpus': cpus, 'alloc_cpus': 0, 'gres': 'gpu:4(S:0-1)',
                'gres_used': 'gpu:(null):0(IDX:N/A)', 'state': ['IDLE'], 'partitions': ['compute', 'gpu']}

    def test_slurm_25_queue_objects_and_multiple_partitions_do_not_inflate_totals(self):
        nodes = {'nodes': [self.node('a', 192), self.node('b', 192), self.node('c', 64)]}
        jobs = {'jobs': [{'job_state': ['RUNNING'], 'partition': 'compute',
                          'cpus': {'set': True, 'infinite': False, 'number': 4}}]}
        value = self.module.collect(nodes, jobs)
        self.assertIn('cxl_slurm_nodes_total 3', value)
        self.assertIn('cxl_slurm_cpus_total 448', value)
        self.assertIn('cxl_slurm_gpus_total 12', value)
        self.assertIn('cxl_slurm_jobs_in_queue{state="RUNNING"} 1', value)
        self.assertIn('cxl_slurm_partition_cpus{partition="gpu"} 448', value)

    def test_typed_gpu_indices_and_missing_nodes_fail_closed(self):
        self.assertEqual(self.module.gpus('gpu:rtx:2(IDX:0,1),gpu:h100:2(IDX:2,3)'), 4)
        with self.assertRaises((ValueError, KeyError)):
            self.module.collect({'sinfo': []}, {'jobs': []})

    def test_duplicate_nodes_and_invalid_allocations_are_rejected(self):
        node = self.node('a', 192)
        with self.assertRaises(ValueError):
            self.module.collect({'nodes': [node, node]}, {'jobs': []})
        node['alloc_cpus'] = 193
        with self.assertRaises(ValueError):
            self.module.collect({'nodes': [node]}, {'jobs': []})


if __name__ == '__main__':
    unittest.main()
