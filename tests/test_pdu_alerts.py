#!/usr/bin/env python3
"""Exercise real rules at threshold boundaries, lost scrapes and recovery."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[1]
LABELS = '{job="team-pdu",cluster="cxl",node="rack-power",instance="140.221.169.160",environment="competition"}'


def alert(name, expected, at='1m'):
    return {'expr': 'count(ALERTS{alertname="' + name + '",alertstate="firing"}) or vector(0)',
            'eval_time': at, 'exp_samples': [{'labels': '{}', 'value': expected}]}


def metric(name, values):
    return {'series': name + LABELS, 'values': values}


tests = []
for watts, warning, severe in [(8999, 0, 0), (9000, 1, 0), (9499, 1, 0),
                               (9500, 1, 1), (10100, 1, 1)]:
    tests.append({'name': str(watts) + ' watts', 'interval': '15s',
                  'input_series': [metric('up', '1+0x8'), metric('phoenix_pdu_power_watts', f'{watts}+0x8')],
                  'promql_expr_test': [alert('RackPowerWarning', warning), alert('RackPowerSevere', severe),
                                      alert('PDUReadingUnavailable', 0),
                                      {'expr': 'sum(phoenix_rack_power_headroom_watts)', 'eval_time': '1m',
                                       'exp_samples': [{'labels': '{}', 'value': 10000 - watts}]}]})

for name, inputs, at in [
    ('failed scrape despite cached metric', [metric('up', '0+0x8'), metric('phoenix_pdu_power_watts', '2300+0x8')], '1m'),
    ('missing watts despite exporter up', [metric('up', '1+0x8')], '1m'),
    ('stale watts despite exporter up', [metric('up', '1+0x8'), metric('phoenix_pdu_power_watts', '2300 _ _ _ _ _ _ _ _')], '90s'),
]:
    tests.append({'name': name, 'interval': '15s', 'input_series': inputs,
                  'promql_expr_test': [alert('PDUReadingUnavailable', 1, at),
                                      {'expr': 'phoenix_rack_power_watts', 'eval_time': at, 'exp_samples': []},
                                      {'expr': 'phoenix_rack_power_headroom_watts', 'eval_time': at, 'exp_samples': []}]})

tests.append({'name': 'severe alert recovers when measured power falls', 'interval': '15s',
              'input_series': [metric('up', '1+0x8'),
                               metric('phoenix_pdu_power_watts', '9500 9500 8000 8000 8000 8000 8000')],
              'promql_expr_test': [alert('RackPowerSevere', 1, '15s'), alert('RackPowerSevere', 0),
                                  alert('RackPowerWarning', 0), alert('PDUReadingUnavailable', 0)]})

with tempfile.TemporaryDirectory() as temporary:
    directory = Path(temporary)
    shutil.copyfile(ROOT / 'monitoring/prometheus/phoenix-pdu-alerts.yml', directory / 'rules.yml')
    fixture = directory / 'test.yml'
    fixture.write_text(yaml.safe_dump({'rule_files': ['rules.yml'], 'evaluation_interval': '15s', 'tests': tests}))
    executable = str(Path(shutil.which(sys.argv[1]) or sys.argv[1]).resolve())
    subprocess.run([executable, 'test', 'rules', str(fixture)], cwd=directory, check=True)
print('Power boundary, above-limit, missing/stale reading and recovery tests passed.')
