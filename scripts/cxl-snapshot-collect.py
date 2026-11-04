#!/usr/bin/env python3
"""Read configuration into a tar stream; run through SSH, never install on nodes."""
import datetime
import glob
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tarfile


def command(argv, timeout=20):
    try:
        r = subprocess.run(argv, capture_output=True, timeout=timeout, check=False)
        return {'argv': argv, 'rc': r.returncode,
                'stdout': r.stdout.decode(errors='replace')[:2000000],
                'stderr': r.stderr.decode(errors='replace')[:200000]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {'argv': argv, 'rc': -1, 'error': str(exc)}


def main():
    if os.geteuid() != 0:
        raise SystemExit('Collector requires sudo for protected recovery files')
    os.chdir('/')
    node = socket.gethostname().split('.')[0]
    if node not in {'cxl05', 'cxl07', 'cxl09'}:
        raise SystemExit('Refusing to snapshot an unexpected host')
    commands = {
        'os': ['cat', '/etc/os-release'], 'kernel': ['uname', '-a'],
        'cpu': ['lscpu'], 'numa': ['numactl', '--hardware'],
        'disks': ['lsblk', '-J', '-o', 'NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS,MODEL,UUID'],
        'mounts': ['findmnt', '--json'], 'space': ['df', '-hT'],
        'addresses': ['ip', '-j', 'address'], 'routes': ['ip', '-j', 'route', 'show', 'table', 'all'],
        'rdma': ['rdma', 'link', 'show'], 'pci': ['lspci', '-nn'],
        'packages': ['dpkg-query', '-W'], 'holds': ['apt-mark', 'showhold'],
        'dkms': ['dkms', 'status'], 'hfi1_module': ['modinfo', 'hfi1'],
        'nvidia_module': ['modinfo', 'nvidia'],
        'loaded_gpu_driver': ['cat', '/proc/driver/nvidia/version'],
        'running_hfi_version': ['cat', '/sys/module/hfi1/version'],
        'failed_units': ['systemctl', '--failed', '--no-pager'],
        'services': ['systemctl', 'show', 'ssh', 'chrony', 'firewalld', 'munge', 'slurmd',
                     'slurmctld', 'slurmdbd', 'mariadb', 'nfs-server', 'datadog-agent',
                     'submit-slurm-metrics.timer', 'nvidia-persistenced',
                     '-p', 'Id,LoadState,ActiveState,SubState,UnitFileState,FragmentPath,DropInPaths'],
        'clock': ['chronyc', 'tracking'], 'clock_sources': ['chronyc', 'sources'],
        'firewall': ['firewall-cmd', '--list-all-zones'],
        'exports': ['exportfs', '-v'], 'users': ['getent', 'passwd'],
        'groups': ['getent', 'group'], 'slurmd_hardware': ['slurmd', '-C'],
        'cuda_compiler': ['/usr/local/cuda-13.3/bin/nvcc', '--version'],
        'mpi_version': ['/apps/openmpi/5.0.8/bin/mpirun', '--version'],
        'apptainer': ['apptainer', '--version'],
        'controller': ['scontrol', 'show', 'config'],
        'queue': ['squeue', '-h', '-o', '%i %u %T %N %j'],
        'nodes': ['sinfo', '-N', '-h', '-o', '%N %T'],
        'project_acl': ['getfacl', '-p', '/projects/phoenix', '/shared/home'],
    }
    metadata = {'node': node, 'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'commands': {k: command(v) for k, v in commands.items()},
                'exclusions': ['NFS user/project/application data', 'OS disk image',
                               'running-job checkpoint state', 'raw shell histories',
                               '/etc/shadow and MariaDB system account tables']}
    db_dump = None
    if node == 'cxl09':
        size = command(['mariadb', '--batch', '--skip-column-names', '-e',
                        "SELECT COALESCE(SUM(data_length+index_length),0) FROM information_schema.tables WHERE table_schema='slurm_acct_db'"])
        metadata['accounting_size'] = size
        try:
            if size['rc'] != 0 or int(size['stdout'].strip()) > 128 * 1024 * 1024:
                raise ValueError('Database size unavailable or exceeds 128 MiB snapshot limit')
            r = subprocess.run(['mariadb-dump', '--single-transaction', '--quick',
                                '--skip-lock-tables', '--databases', 'slurm_acct_db'],
                               capture_output=True, timeout=45, check=False)
            metadata['accounting_dump'] = {'rc': r.returncode, 'bytes': len(r.stdout),
                                          'stderr': r.stderr.decode(errors='replace')}
            if r.returncode == 0:
                db_dump = r.stdout
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            metadata['accounting_dump'] = {'rc': -1, 'error': str(exc)}
    roots = [
        '/etc/apt', '/etc/netplan', '/etc/systemd/network', '/etc/systemd/system',
        '/etc/NetworkManager/system-connections', '/etc/ssh', '/etc/slurm', '/etc/munge',
        '/etc/mysql', '/etc/nhc', '/usr/etc/nhc', '/etc/security', '/etc/pam.d',
        '/etc/sudoers', '/etc/sudoers.d', '/etc/firewalld', '/etc/chrony', '/etc/audit',
        '/etc/apparmor.d', '/etc/modprobe.d', '/etc/modules-load.d', '/etc/udev/rules.d',
        '/etc/profile.d', '/etc/ld.so.conf.d', '/etc/exports', '/etc/exports.d',
        '/etc/fstab', '/etc/hosts', '/etc/hostname', '/etc/nsswitch.conf',
        '/etc/passwd', '/etc/group', '/etc/subuid', '/etc/subgid', '/etc/datadog-agent',
        '/etc/default', '/etc/sysctl.conf', '/etc/sysctl.d', '/etc/lmod',
        '/etc/cxl-monitor', '/opt/cxl-monitor',
        '/etc/cxl-exporters', '/usr/local/libexec/cxl-exporters/health_textfile.py',
        '/usr/local/libexec/cxl-exporters/slurm_textfile.py',
        '/etc/scc26-cxl-detected', '/usr/share/lmod/lmod/init', '/apps/modulefiles',
        '/usr/lib/x86_64-linux-gnu/pmix2/share/pmix-mca-params.conf',
        '/var/spool/slurmd/conf-cache', '/run/slurm/conf',
    ]
    roots += glob.glob('/usr/src/opxs-modules-dkms-cuda-*/dkms.conf')
    roots += glob.glob('/usr/local/sbin/scc26*')
    manifest, errors, seen = [], [], set()
    def selected(info):
        if info.name in seen:
            return None
        seen.add(info.name)
        if not (info.isfile() or info.isdir() or info.issym()):
            return None
        if info.isfile():
            if info.size > 32 * 1024 * 1024:
                errors.append({'path': info.name, 'error': 'file exceeds 32 MiB configuration limit'})
                return None
            try:
                data = Path('/' + info.name).read_bytes()
                manifest.append({'path': info.name, 'size': len(data),
                                 'sha256': hashlib.sha256(data).hexdigest()})
            except OSError as exc:
                errors.append({'path': info.name, 'error': str(exc)})
                return None
        return info
    def add_bytes(tar, name, data):
        info = tarfile.TarInfo(name)
        info.mode, info.size = 0o600, len(data)
        tar.addfile(info, io.BytesIO(data))
    with tarfile.open(fileobj=sys.stdout.buffer, mode='w|gz') as tar:
        for root in roots:
            if not os.path.lexists(root):
                continue
            try:
                tar.add(root, arcname=root.lstrip('/'), recursive=True, filter=selected)
            except OSError as exc:
                errors.append({'path': root, 'error': str(exc)})
        if db_dump is not None:
            add_bytes(tar, 'recovery/slurm_acct_db.sql', db_dump)
        metadata['files'] = manifest
        metadata['file_errors'] = errors
        metadata['finished_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        add_bytes(tar, 'recovery/metadata.json', json.dumps(metadata, indent=2).encode())


if __name__ == '__main__':
    main()
