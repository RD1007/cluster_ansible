#!/usr/bin/env python3
"""Validate live monitors without creating trace events or changing memory."""
import json
from pathlib import Path
import subprocess
import time


def state(unit):
    lines = subprocess.check_output(['systemctl', 'show', unit, '-p',
                                     'ActiveState,SubState,MainPID,ConditionResult,UnitFileState'], text=True).splitlines()
    return dict(line.split('=', 1) for line in lines)


first = state('cxl-monitor')
assert first['ActiveState'] == 'active' and int(first['MainPID']) > 0, first
time.sleep(3)
second = state('cxl-monitor')
assert second['ActiveState'] == 'active' and second['MainPID'] == first['MainPID'], second
assert second['UnitFileState'] == 'enabled'
instance = Path('/sys/kernel/tracing/instances/cxl_monitor')
assert (instance / 'events/cxl/enable').read_text().strip() == '1'
assert (instance / 'tracing_on').read_text().strip() == '1'
assert Path('/proc/' + second['MainPID'] + '/exe').resolve() == Path('/opt/cxl-monitor/81-tracefs/bin/cxl')
fd_links = []
for fd in Path('/proc/' + second['MainPID'] + '/fd').iterdir():
    try:
        fd_links.append(str(fd.readlink()))
    except FileNotFoundError:
        continue
assert any('/instances/cxl_monitor/trace_pipe' in link for link in fd_links)
nd = state('ndctl-monitor')
dimms = list(Path('/sys/bus/nd/devices').glob('nmem*'))
if not dimms:
    assert nd['ActiveState'] == 'inactive' and nd['ConditionResult'] == 'no', nd
else:
    assert nd['ActiveState'] == 'active', nd
print(json.dumps({'cxl_monitor': second, 'private_trace_events_enabled': True,
                  'ndctl_monitor': nd, 'nvdimm_devices': len(dimms),
                  'fault_injection_performed': False}, indent=2))
