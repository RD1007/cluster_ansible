#!/usr/bin/env python3
"""Check migration safety gates and parse uninstalled units with systemd."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / 'local/slurm-source-prepared/26.05.6'
PREFIX = '/utilities/slurm/26.05.6'

gates = json.loads((BUNDLE / 'gates.json').read_text())
assert gates['cutover_ready'] is False and gates['live_changes_applied'] is False
assert gates['topology_validated'] is True and gates['pmix_validated'] is True
assert gates['accounting_migrated'] is True
conf = (BUNDLE / 'config/slurm.conf.candidate').read_text()
assert 'SlurmctldHost=brainard-6(10.0.0.1)' in conf
assert '10.22.51.' not in conf
assert 'NamespaceType=namespace/tmpfs' in conf and 'PrologFlags=Contain' in conf
assert conf.count(' Gres=gpu:4 ') == 3
assert 'StoragePass=__SUPPLY_PRIVATELY_AT_CUTOVER__' in (BUNDLE / 'config/slurmdbd.conf.example').read_text()
script = BUNDLE / 'scripts/stage-build.sh'
subprocess.run(['bash', '-n', str(script)], check=True)
plan = subprocess.run(['bash', str(script), '--plan'], check=True, capture_output=True, text=True)
assert 'DESTDIR only' in plan.stdout
assert subprocess.run(['bash', str(script), '--live'], capture_output=True).returncode != 0

with tempfile.TemporaryDirectory(prefix='slurm-source-test-') as temporary:
    root = Path(temporary)
    commands = root / 'commands'
    commands.mkdir()
    # Stage mode must refuse the head node before touching source/build paths.
    hostname = commands / 'hostname'
    hostname.write_text('#!/bin/sh\necho brainard-6\n')
    hostname.chmod(0o755)
    environment = dict(os.environ, PATH=str(commands) + ':' + os.environ['PATH'])
    refused = subprocess.run(['bash', str(script), '--stage', str(root / 'unavailable-source')],
                             env=environment, capture_output=True, text=True)
    assert refused.returncode != 0 and 'cxl09 only' in refused.stderr
    assert not (root / 'unavailable-source').exists()

    units = root / 'etc/systemd/system'
    units.mkdir(parents=True)
    names = ['slurmctld.service', 'slurmdbd.service', 'slurmd.service']
    for name in names:
        text = (BUNDLE / 'systemd' / name).read_text()
        assert 'ConditionPathExists=/etc/slurm/source-migration-ready' in text
        assert 'RequiresMountsFor=' + PREFIX in text
        assert 'ExecStart=' + PREFIX + '/sbin/' in text
        (units / name).write_text(text)
    dbd = (units / 'slurmdbd.service').read_text()
    assert 'Environment="SLURM_CONF=/etc/slurm/slurm.conf"' in dbd
    assert 'slurmdbd -D -f' not in dbd  # slurmdbd has no -f option in 26.05.6.

    # Fixtures satisfy dependencies/executable existence only. No daemon is run.
    for name in ['sysinit.target', 'basic.target', 'multi-user.target', 'network-online.target',
                 'remote-fs.target', 'local-fs.target', 'shutdown.target']:
        (units / name).write_text('[Unit]\nDescription=Offline verification fixture\n')
    for name in ['munge.service', 'mariadb.service']:
        (units / name).write_text('[Unit]\nDescription=Offline verification fixture\n'
                                  '[Service]\nType=oneshot\nExecStart=/usr/bin/true\nRemainAfterExit=yes\n')
    for name in ['usr/bin/true', *[PREFIX.lstrip('/') + '/sbin/' + s for s in ['slurmctld', 'slurmd', 'slurmdbd']]]:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('#!/bin/sh\nexit 0\n')
        path.chmod(0o755)
    (units / 'utilities.mount').write_text('[Unit]\nDescription=Offline mount fixture\n[Mount]\n'
                                          'What=10.0.0.9:/srv/cxl/utilities\nWhere=/utilities\n'
                                          'Type=nfs\nOptions=ro,hard,_netdev\n')
    assert shutil.which('systemd-analyze'), 'systemd-analyze is required for unit syntax validation'
    subprocess.run(['systemd-analyze', '--root=' + str(root), '--generators=no', 'verify',
                    *[str(units / name) for name in names]], check=True)
print('Offline source preparation: activation gates, staging refusal, shell syntax and systemd units passed.')
