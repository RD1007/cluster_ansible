#!/usr/bin/env python3
"""Reject missing, unhealthy and invalid BMC power instead of reporting zero."""
import importlib.util
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'chassis', ROOT / 'roles/cxl_exporters/files/chassis_power_textfile.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

SAMPLE = 'Sensor ID : SYS_POWER (0x8)\nSensor Reading : 900 (+/- 0) Watts\nStatus : ok\n'


class PowerTests(unittest.TestCase):
    def test_real_sensor_format(self):
        self.assertEqual(module.parse_watts(SAMPLE), 900)

    def test_missing_bad_units_or_sensor_health_are_rejected(self):
        for output in [SAMPLE.replace('Watts', 'Amps'), SAMPLE.replace('ok', 'cr'),
                       SAMPLE.replace('900', '0'), SAMPLE.replace('900', '30000'),
                       SAMPLE.replace('SYS_POWER', 'CPU_POWER')]:
            with self.assertRaises(ValueError):
                module.parse_watts(output)

    def test_sensor_failure_clears_watts_and_exposes_failure(self):
        def fail(*args, **kwargs):
            raise subprocess.TimeoutExpired(args[0], 15)
        text = module.collect(fail, clock=lambda: 123)
        self.assertNotIn('node_bmc_sys_power_watts ', text)
        self.assertIn('node_bmc_sys_power_collection_success 0', text)
        self.assertIn('node_bmc_sys_power_timestamp_seconds 123', text)


if __name__ == '__main__':
    unittest.main()
