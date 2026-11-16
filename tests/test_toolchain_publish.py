#!/usr/bin/env python3
"""Publishing must reject modified, incomplete or escaping staged artifacts."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('publish',ROOT/'roles/shared_toolchains/files/publish.py')
publish=importlib.util.module_from_spec(spec);spec.loader.exec_module(publish)

class ToolchainPublishTests(unittest.TestCase):
    def fixture(self, path):
        (path/'library').write_bytes(b'verified')
        (path/'alias').symlink_to('library')
        return {'library':{'sha256':hashlib.sha256(b'verified').hexdigest()},'alias':{'link':'library'}}

    def test_verified_component(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);publish.verify(p,self.fixture(p))

    def test_modified_component(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);m=self.fixture(p);(p/'library').write_bytes(b'other build')
            with self.assertRaises(AssertionError):publish.verify(p,m)

    def test_missing_component(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);m=self.fixture(p);(p/'alias').unlink()
            with self.assertRaises(AssertionError):publish.verify(p,m)

    def test_external_symlink_is_rejected_even_if_manifest_names_it(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'alias').symlink_to('/etc/passwd')
            with self.assertRaises(AssertionError):publish.verify(p,{'alias':{'link':'/etc/passwd'}})

if __name__=='__main__':unittest.main()
