#!/usr/bin/env python3
"""Protect the active vendor release when repairing APT authentication."""

import importlib.util
from pathlib import Path
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "roles/cxl_vendor/files/repair_repository_key.py"
SPEC = importlib.util.spec_from_file_location("repair_cornelis_key", SOURCE)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class RepositoryTests(unittest.TestCase):
    def test_repairs_trust_without_reverting_a_newer_repository(self):
        uri = "file:/opt/cornelis/CN5000_OPXSoftware-UBUNTU26.04-12.4.1.0.2"
        path, updated = MODULE.parse_source(f"# Keep this release\ndeb [trusted=yes arch=amd64] {uri} ./\n")
        self.assertEqual(str(path), uri.removeprefix("file:"))
        self.assertEqual(updated, f"# Keep this release\ndeb [arch=amd64 signed-by={MODULE.KEYRING}] {uri} ./\n")
        self.assertEqual(MODULE.parse_source(updated), (path, updated))

    def test_rejects_ambiguous_or_nonlocal_sources(self):
        for text in ["deb https://example.com ./\n", "deb file:/opt/elsewhere ./\n",
                     "deb file:/opt/cornelis/../other ./\n",
                     "deb file:/opt/cornelis/one ./\ndeb file:/opt/cornelis/two ./\n"]:
            with self.subTest(source=text), self.assertRaises(ValueError):
                MODULE.parse_source(text)

    def test_requires_review_before_replacing_a_different_key(self):
        with self.assertRaises(ValueError):
            MODULE.parse_source("deb [signed-by=/etc/apt/keyrings/other.gpg] file:/opt/cornelis/release ./\n")


if __name__ == "__main__":
    unittest.main()
