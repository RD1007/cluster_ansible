#!/usr/bin/env python3
"""Reject cross-environment GPU totals and hidden missing data in booth views."""
import json
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
queries = []
for p in sorted((root / 'roles/nuc_monitoring/files/dashboards').glob('*.json')):
    dashboard = json.loads(p.read_text())
    assert dashboard['editable'] is False
    assert dashboard['uid'].startswith('phoenix-')
    assert dashboard['panels']
    for panel in dashboard['panels']:
        assert panel['fieldConfig']['defaults']['noValue'] == 'NO DATA'
        for target in panel['targets']:
            expr = target['expr']
            assert 'or vector(0)' not in expr
            if 'nvidia_smi_' in expr or 'cxl_slurm_' in expr:
                assert 'cluster="cxl"' in expr, (p, expr)
            queries.append(expr)
# Compile every dashboard expression using the same promtool rule parser.
import tempfile
with tempfile.TemporaryDirectory() as directory:
    rules = Path(directory) / 'dashboard-queries.json'
    rules.write_text(json.dumps({'groups': [{'name': 'dashboard-validation', 'rules': [
        {'record': 'dashboard_query_' + str(i), 'expr': q.replace('$cluster', 'cxl')}
        for i, q in enumerate(queries)]}]}))
    subprocess.run([sys.argv[1], 'check', 'rules', str(rules)], check=True)
print('Dashboard expressions parsed; test data excluded from competition resources; absence stays visible.')
