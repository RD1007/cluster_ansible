"""Retirement must refuse jobs, allocated resources and reservations on a lost node."""
import contextlib
import io
import json
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch

CHECK = Path(__file__).resolve().parents[1] / 'roles/slurm_node_retirement/files/check.py'


class RetirementGuards(unittest.TestCase):
    def check(self, allocated=0, requested='', reservation=''):
        def output(argv, **kwargs):
            if argv[1:3] == ['show', 'nodes']:
                return json.dumps({'nodes': [
                    {'name': 'cxl05', 'alloc_cpus': 24, 'alloc_memory': 1000},
                    {'name': 'cxl07', 'alloc_cpus': 0, 'alloc_memory': 0},
                    {'name': 'cxl09', 'alloc_cpus': allocated, 'alloc_memory': 0}]})
            if argv[1:3] == ['show', 'reservations']:
                return json.dumps({'reservations': [{'node_list': reservation}] if reservation else []})
            if argv[1:3] == ['show', 'hostnames']:
                return argv[3] + '\n'
            if argv[0].endswith('squeue'):
                return '42|' + (requested if '%n' in argv[-1] else 'cxl05') + '\n'
            raise AssertionError(argv)
        args = ['check.py', '--bin', '/test/bin', '--active', '["cxl05","cxl07"]', '--retired', '["cxl09"]']
        with patch.object(sys, 'argv', args), patch('subprocess.check_output', side_effect=output), contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(CHECK), run_name='__main__')

    def test_running_work_on_surviving_node_is_allowed(self):
        self.check()

    def test_allocations_on_retired_node_are_blocked(self):
        with self.assertRaises(AssertionError):
            self.check(allocated=1)

    def test_pending_explicit_request_is_blocked(self):
        with self.assertRaises(AssertionError):
            self.check(requested='cxl09')

    def test_reservation_is_blocked(self):
        with self.assertRaises(AssertionError):
            self.check(reservation='cxl09')


if __name__ == '__main__':
    unittest.main()
