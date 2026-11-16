#!/usr/bin/env python3
"""Read NUC-local prerequisites only; never stat or traverse shared mount paths."""
import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import subprocess


def run(arguments, timeout=8):
    try:
        result = subprocess.run(arguments, capture_output=True, text=True, timeout=timeout)
        return {'rc': result.returncode, 'stdout': result.stdout.strip(), 'stderr': result.stderr.strip()}
    except (OSError, subprocess.TimeoutExpired) as error:
        return {'error': str(error)}


def services():
    result = {}
    for name in ('slurmctld', 'slurmdbd', 'slurmd', 'munge', 'mariadb'):
        response = run(['systemctl', 'show', name,
                        '--property=LoadState,ActiveState,UnitFileState,MainPID,FragmentPath'])
        result[name] = dict(line.split('=', 1) for line in response.get('stdout', '').splitlines() if '=' in line)
    return result


def protected_files():
    result = {}
    for name in ('/etc/fstab', '/etc/pam.d/sshd', '/etc/munge/munge.key', '/etc/slurm/NUC-STAGED',
                 '/etc/slurm/source-migration-ready', '/etc/slurm/SOURCE-ACTIVE'):
        path = Path(name)
        try:
            metadata = path.lstat()
            # Never follow a protected path that has been redirected to NFS.
            if stat.S_ISREG(metadata.st_mode):
                result[name] = hashlib.sha256(path.read_bytes()).hexdigest()
            else:
                result[name] = 'not a regular local file'
        except FileNotFoundError:
            result[name] = None
    return result


assert socket.gethostname().split('.')[0] == 'brainard-6', 'This preflight is NUC-only'
before_services = services()
before_files = protected_files()
package_arguments = ['dpkg-query', '-W', '-f=${binary:Package}\t${Version}\t${db:Status-Status}\n']
before_packages = run(package_arguments)
assert before_packages.get('rc') == 0

report = {'host': socket.gethostname(), 'shared_filesystems_traversed': False,
          'services': before_services, 'changes_requested': False}
addresses = run(['ip', '-j', '-4', 'address', 'show'])
report['cluster_address_assigned'] = addresses.get('rc') == 0 and any(
    address.get('local') == '10.0.0.1'
    for interface in json.loads(addresses['stdout']) for address in interface.get('addr_info', []))
report['controller_name_resolution'] = run(['getent', 'ahostsv4', 'brainard-6'])
report['controller_alias_resolution'] = run(['getent', 'ahostsv4', 'cxl-admin.scc.gatech.edu'])
report['slurm_identity'] = run(['getent', 'passwd', 'slurm'])
report['slurm_group'] = run(['getent', 'group', 'slurm'])
report['munge_identity'] = run(['getent', 'passwd', 'munge'])
report['mount_table'] = [line for line in Path('/proc/self/mountinfo').read_text().splitlines()
                         if len(line.split()) > 4 and line.split()[4] in ('/utilities', '/shared/home', '/projects')]
report['listeners'] = [line for line in run(['ss', '-ltnH']).get('stdout', '').splitlines()
                       if line.split()[3].rsplit(':', 1)[-1] in ('6817', '6818', '6819', '3306')]

database = run(['mariadb', '--batch', '--skip-column-names', '--execute',
                "SELECT COUNT(*) FROM information_schema.SCHEMATA WHERE SCHEMA_NAME='slurm_acct_db'; "
                "SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA='slurm_acct_db'; "
                "SELECT COUNT(*) FROM mysql.user WHERE User='slurm' AND Host='localhost';"])
if database.get('rc') == 0:
    schema, tables, user = [int(value) for value in database['stdout'].splitlines()]
    report['accounting_database'] = {'schema_exists': bool(schema), 'tables': tables, 'local_slurm_user_exists': bool(user)}
else:
    report['accounting_database'] = {'inspection_succeeded': False, 'error': database.get('stderr', database.get('error'))}
try:
    report['source_archive_present_locally'] = stat.S_ISREG(Path('/home/gatech/slurm-26.05.6.tar.bz2').lstat().st_mode)
except FileNotFoundError:
    report['source_archive_present_locally'] = False
report['protected_state_unchanged'] = (before_services == services() and before_files == protected_files()
                                       and before_packages['stdout'] == run(package_arguments).get('stdout'))
assert report['protected_state_unchanged'], 'Protected state changed during the preflight; review concurrent work'
active_marker = before_files.get('/etc/slurm/source-migration-ready')
report['source_deployment_activated'] = bool(active_marker and active_marker != 'not a regular local file')
report['pending_before_activation'] = [] if report['source_deployment_activated'] else [
    'Restore cxl09 storage and validate the PMIx/NVML/PAM source staging build',
    'Validate GPU affinity and topology using the rebuilt slurmd on every compute node',
    'Provide a controller name/address that resolves consistently on all four hosts',
    'Back up and migrate the old cxl09 controller state and accounting database',
    'Copy the existing competition MUNGE key privately to the NUC',
    'Install the reviewed units/configuration only during coordinated cutover',
    'Stop and disable the old control plane before enabling the NUC controller',
]
if report['source_deployment_activated']:
    report['note'] = ('Source deployment is activated. This local-only check does not execute shared binaries; '
                      'use scontrol/sinfo and the acceptance playbooks for live scheduling validation.')
print(json.dumps(report, indent=2))
