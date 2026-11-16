#!/usr/bin/env python3
"""Recovery must reject modified or incomplete source software and unrelated mounts."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

restore = load('restore', 'roles/nuc_shared_storage/files/restore_software.py')
mounts = load('mounts', 'roles/shared_homes/files/mount_transition.py')


class RecoveryTests(unittest.TestCase):
    def fixture(self, root):
        (root / 'bin').mkdir()
        (root / 'bin/srun').write_bytes(b'verified source binary')
        (root / 'bin/link').symlink_to('srun')
        return {'bin/srun': {'sha256': hashlib.sha256(b'verified source binary').hexdigest()},
                'bin/link': {'link': 'srun'}}

    def test_exact_files_and_links_pass(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            restore.verify(root, self.fixture(root))

    def test_changed_binary_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); manifest = self.fixture(root)
            (root / 'bin/srun').write_bytes(b'other build')
            with self.assertRaises(AssertionError):
                restore.verify(root, manifest)

    def test_missing_plugin_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); manifest = self.fixture(root)
            (root / 'bin/link').unlink()
            with self.assertRaises(AssertionError):
                restore.verify(root, manifest)

    def test_unexpected_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); manifest = self.fixture(root)
            (root / 'bin/unknown-plugin').write_bytes(b'unverified')
            with self.assertRaises(KeyError):
                restore.verify(root, manifest)

    def test_symlink_substitution_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); manifest = self.fixture(root)
            (root / 'bin/srun').unlink()
            (root / 'bin/srun').symlink_to('/etc/passwd')
            with self.assertRaises(AssertionError):
                restore.verify(root, manifest)

    def test_project_and_utility_transition_only_matches_the_right_export(self):
        for name in ['projects', 'utilities']:
            profile = {'mount_path': '/' + name, 'export_path': '/srv/phoenix/' + name,
                       'server': 'brainard-6', 'address': '10.0.0.1'}
            old = {'source': 'cxl09:/srv/cxl/' + name, 'fstype': 'nfs4'}
            self.assertEqual(mounts.classify(old, profile, False), 'retired')
            current = {'source': '10.0.0.1:/srv/phoenix/' + name, 'fstype': 'nfs4'}
            self.assertEqual(mounts.classify(current, profile, False), 'current')
            with self.assertRaises(ValueError):
                mounts.classify({'source': 'cxl09:/srv/cxl/home', 'fstype': 'nfs4'}, profile, False)


if __name__ == '__main__':
    unittest.main()
