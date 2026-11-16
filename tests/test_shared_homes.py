#!/usr/bin/env python3
"""Mount migration rejects unrelated storage and preserves offline home data."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('homes', ROOT / 'roles/shared_homes/files/mount_transition.py')
homes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(homes)
PROFILE = {'server': 'brainard-6', 'address': '10.0.0.1',
           'export_path': '/srv/phoenix/home', 'mount_path': '/shared/home'}


class HomeMountTests(unittest.TestCase):
    def test_old_nfs_hostname_and_ip_are_recognized(self):
        for source in ('cxl09:/srv/cxl/home', '10.0.0.9:/srv/cxl/home'):
            for server in (False, True):
                self.assertEqual(homes.classify({'source': source, 'fstype': 'nfs4'}, PROFILE, server), 'retired')

    def test_current_client_is_not_detached_again(self):
        self.assertEqual(homes.classify({'source': '10.0.0.1:/srv/phoenix/home', 'fstype': 'nfs4'}, PROFILE, False), 'current')
        self.assertEqual(homes.classify(None, PROFILE, False), 'unmounted')

    def test_reject_other_mounts_and_accidental_server_nfs_loop(self):
        for record, server in [({'source': 'other:/home', 'fstype': 'nfs4'}, False),
                               ({'source': '/dev/root[/projects]', 'fstype': 'ext4'}, False),
                               ({'source': '10.0.0.1:/srv/phoenix/home', 'fstype': 'nfs4'}, True)]:
            with self.assertRaises(ValueError):
                homes.classify(record, PROFILE, server)

    def test_returning_old_server_bind_keeps_backing_data(self):
        self.assertEqual(homes.classify({'source': '/dev/md0[/srv/cxl/home]', 'fstype': 'ext4'}, PROFILE, False), 'retired')

    def test_current_server_requires_same_backing_directory(self):
        with patch.object(homes.Path, 'exists', return_value=True):
            with patch.object(homes.os.path, 'samefile', return_value=True):
                self.assertEqual(homes.classify({'source': '/dev/root', 'fstype': 'ext4'}, PROFILE, True), 'current')
            with patch.object(homes.os.path, 'samefile', return_value=False), self.assertRaises(ValueError):
                homes.classify({'source': '/dev/root', 'fstype': 'ext4'}, PROFILE, True)




if __name__ == '__main__':
    unittest.main()
