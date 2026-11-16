#!/usr/bin/env python3
"""Ensure nested SSH preserves commands and uses only the reviewed NUC."""

import importlib.util
from pathlib import Path
import shlex
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/ssh-via-nuc.py"
SPEC = importlib.util.spec_from_file_location("ssh_via_nuc", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class TransportTests(unittest.TestCase):
    def test_preserves_remote_command_and_quoting(self):
        inner = ["-o", "StrictHostKeyChecking=yes", "gatech@10.0.0.5", "sh -c 'echo $HOME; printf \"a b\"'"]
        arguments = MODULE.arguments(inner)
        self.assertEqual(arguments[-2], "gatech@10.0.0.1")
        self.assertEqual(shlex.split(arguments[-1]), ["ssh", *inner])
        self.assertIn("HostKeyAlias=brainard-6.cc.gatech.edu", arguments)
        self.assertNotIn("-A", arguments)


if __name__ == "__main__":
    unittest.main()
