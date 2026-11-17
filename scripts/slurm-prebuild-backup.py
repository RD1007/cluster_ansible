#!/usr/bin/env python3
"""Stream encrypted cutover or source-deployment recovery copies through the NUC."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
PROFILE = json.loads((ROOT / "vars/competition-cluster.json").read_text())
COLLECTOR = r'''
import datetime, hashlib, io, json, os, pathlib, socket, subprocess, sys, tarfile
require_stopped = __REQUIRE_STOPPED__
source_deployment = __SOURCE_DEPLOYMENT__
source_version = __SOURCE_VERSION__
shared_storage = __SHARED_STORAGE__
if os.geteuid() != 0:
    raise SystemExit('Root access required for protected recovery files')
host = socket.gethostname().split('.')[0]
if host not in ['brainard-6', 'cxl05', 'cxl07', 'cxl09']:
    raise SystemExit('Unexpected backup host')
if require_stopped:
    for service in ['slurmd', 'slurmctld', 'slurmdbd']:
        state = subprocess.check_output(['systemctl', 'show', service, '-p', 'ActiveState', '--value'], text=True).strip()
        if state not in ['inactive', 'failed']:
            raise SystemExit('Final backup requires stopped Slurm services: ' + service)
roots = ['/etc/slurm', '/etc/munge', '/etc/pam.d', '/etc/security', '/etc/ssh',
         '/etc/sudoers', '/etc/sudoers.d', '/etc/default/slurmd',
         '/etc/default/slurmctld', '/etc/default/slurmdbd', '/etc/fstab',
         '/etc/exports', '/etc/exports.d', '/etc/hosts', '/etc/mysql',
         '/etc/ld.so.conf.d', '/etc/systemd/system/slurmd.service',
         '/etc/systemd/system/slurmctld.service', '/etc/systemd/system/slurmdbd.service',
         '/etc/systemd/system/slurmd.service.d', '/etc/systemd/system/slurmctld.service.d',
         '/etc/systemd/system/slurmdbd.service.d', '/var/spool/slurmd/conf-cache',
         '/home/gatech/.ssh/authorized_keys']
if host == 'cxl09':
    roots.append('/var/spool/slurmctld')
if source_deployment:
    roots += ['/etc/profile.d', '/etc/apptainer', '/etc/subuid', '/etc/subgid',
              '/etc/lmod', '/etc/phoenix-bmc', '/etc/apparmor.d',
              '/etc/ufw', '/etc/sysctl.d', '/etc/chrony', '/etc/netplan',
              '/etc/NetworkManager', '/etc/systemd/system', '/etc/default',
              '/usr/local/bin', '/usr/local/libexec', '/opt/phoenix-gateway',
              '/usr/local/lib/slurm/' + source_version + '/security',
              '/etc/systemd/system/phoenix-slurm-metrics.service',
              '/etc/systemd/system/phoenix-slurm-metrics.timer',
              '/usr/local/libexec/cxl-exporters', '/etc/cxl-exporters',
              '/etc/passwd', '/etc/group', '/etc/shadow', '/etc/gshadow',
              '/etc/apparmor.d/phoenix-apptainer-userns',
              '/etc/systemd/system/cxl-chassis-power.service',
              '/etc/systemd/system/cxl-chassis-power.timer',
              '/usr/lib/x86_64-linux-gnu/pmix2/share/pmix-mca-params.conf']
    if host == 'brainard-6':
        roots += ['/etc/dnsmasq.conf', '/etc/dnsmasq.d', '/etc/dhcp',
                  '/var/lib/slurmctld', '/etc/prometheus', '/etc/grafana',
                  '/etc/default/prometheus-node-exporter', '/var/lib/grafana/phoenix-dashboards',
                  '/etc/systemd/system/prometheus.service.d',
                  '/etc/systemd/system/prometheus-alertmanager.service.d',
                  '/etc/systemd/system/prometheus-snmp-exporter.service.d']
    if host == 'cxl09':
        roots.append('/utilities/slurm/configs')
if shared_storage:
    if host != 'brainard-6':
        raise SystemExit('Shared storage is backed up from its NUC backing paths only')
    roots = ['/srv/phoenix/projects/apps', '/srv/phoenix/utilities', '/home/gatech/.ssh']
    for home in pathlib.Path('/srv/phoenix/home').iterdir():
        if home.is_dir() and not home.is_symlink():
            roots += [str(home / name) for name in ['.ssh', '.bashrc', '.profile', '.bash_profile']]
paths = set()
for root in roots:
    p = pathlib.Path(root)
    if os.path.lexists(p):
        paths.add(p)
        if p.is_dir() and not p.is_symlink():
            paths.update(p.rglob('*'))
metadata = {'host': host, 'utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'live_controller_copy': host == 'cxl09' and not require_stopped, 'files': {},
            'note': 'Stopped-state cutover backup' if require_stopped else
                    'Controller is not stopped. Take a final coordinated stopped-state backup at cutover.'}
if source_deployment:
    metadata['deployment'] = 'source-' + source_version
    metadata['live_controller_copy'] = host == 'brainard-6'
    metadata['note'] = 'Post-migration online recovery snapshot; controller state is not a stopped-state checkpoint.'
blobs = {}
total = 0
for p in sorted(paths):
    if p.is_file() and not p.is_symlink():
        if shared_storage:
            digest = hashlib.sha256()
            with p.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(chunk)
            metadata['files'][str(p).lstrip('/')] = digest.hexdigest()
            continue
        if p.stat().st_size > 32 * 1024 * 1024:
            raise SystemExit('Recovery file exceeds per-file safety limit')
        data = p.read_bytes()
        total += len(data)
        if total > 256 * 1024 * 1024:
            raise SystemExit('Recovery files exceed aggregate safety limit')
        blobs[p] = data
        metadata['files'][str(p).lstrip('/')] = hashlib.sha256(data).hexdigest()
for p, data in blobs.items():
    if hashlib.sha256(p.read_bytes()).digest() != hashlib.sha256(data).digest():
        raise SystemExit('Recovery file changed during capture; retry while idle')
dump = None
if host == ('brainard-6' if source_deployment else 'cxl09'):
    result = subprocess.run(['mariadb-dump', '--single-transaction', '--quick',
                             '--skip-lock-tables', '--databases', 'slurm_acct_db'],
                            capture_output=True, timeout=60)
    if result.returncode or not result.stdout:
        raise SystemExit('Accounting database dump failed; no complete backup produced')
    dump = result.stdout
    metadata['files']['recovery/slurm_acct_db.sql'] = hashlib.sha256(dump).hexdigest()
    metadata['database_snapshot'] = 'single-transaction'
    grant = subprocess.run(['mariadb', '--batch', '--raw', '--skip-column-names', '--execute',
                            "SHOW CREATE USER 'slurm'@'localhost'"],
                           capture_output=True, text=True, timeout=15, check=True).stdout
    ddl = grant[grant.index('CREATE USER'):].strip() + ';\n'
    ddl += "GRANT ALL PRIVILEGES ON slurm_acct_db.* TO 'slurm'@'localhost';\n"
    grant_path = pathlib.Path('/recovery/slurm-database-user.sql')
    blobs[grant_path] = ddl.encode()
    metadata['files']['recovery/slurm-database-user.sql'] = hashlib.sha256(ddl.encode()).hexdigest()
grafana = None
if source_deployment and host == 'brainard-6':
    import sqlite3
    source = sqlite3.connect('file:/var/lib/grafana/grafana.db?mode=ro', uri=True, timeout=15)
    target = sqlite3.connect(':memory:')
    try:
        source.backup(target, pages=128, sleep=0.01)
        grafana = target.serialize()
    finally:
        target.close(); source.close()
    metadata['files']['recovery/grafana.db'] = hashlib.sha256(grafana).hexdigest()
    metadata['grafana_snapshot'] = 'sqlite-online-backup'
metadata['packages'] = subprocess.run(['dpkg-query', '-W'], capture_output=True,
                                      text=True, check=True).stdout
metadata['services'] = subprocess.run(['systemctl', 'show', 'slurmd', 'slurmctld',
                                      'slurmdbd', 'munge', 'mariadb', '-p',
                                      'Id,ActiveState,SubState,MainPID,UnitFileState'],
                                     capture_output=True, text=True, check=True).stdout
with tarfile.open(fileobj=sys.stdout.buffer, mode='w|gz', dereference=False) as archive:
    for p in sorted(paths):
        if p not in blobs and not (p.is_dir() or p.is_symlink() or (shared_storage and p.is_file())):
            continue
        info = archive.gettarinfo(str(p), arcname=str(p).lstrip('/'))
        if p in blobs:
            info.size = len(blobs[p]); archive.addfile(info, io.BytesIO(blobs[p]))
        elif shared_storage and p.is_file() and not p.is_symlink():
            with p.open('rb') as stream:
                archive.addfile(info, stream)
        else:
            archive.addfile(info)
    def add(name, data):
        info = tarfile.TarInfo(name); info.mode = 0o600; info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
    if dump is not None:
        add('recovery/slurm_acct_db.sql', dump)
        add('recovery/slurm-database-user.sql', blobs[pathlib.Path('/recovery/slurm-database-user.sql')])
    if grafana is not None:
        add('recovery/grafana.db', grafana)
    add('recovery/manifest.json', json.dumps(metadata).encode())
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--require-stopped', action='store_true', help='Refuse the final backup if any Slurm daemon is active')
    parser.add_argument('--source-deployment', action='store_true',
                        help='Back up the migrated NUC database/controller and source runtime configuration')
    parser.add_argument('--hosts', nargs='+',
                        choices=[node['name'] for node in [PROFILE['controller'], *PROFILE['nodes']]],
                        help='Explicit hosts to capture when other nodes are offline; omissions are recorded')
    parser.add_argument('--shared-storage', action='store_true',
                        help='Capture NUC shared software and personal SSH/login files, excluding application data')
    parser.add_argument('--key-file', type=Path,
                        default=Path.home() / '.local/share/cluster-ansible/recovery.passphrase')
    args = parser.parse_args()
    if args.source_deployment and args.require_stopped:
        parser.error('Use source-deployment for online post-migration recovery, not the historical stopped cutover snapshot')
    if args.shared_storage and (not args.source_deployment or args.hosts != [PROFILE['controller']['name']]):
        parser.error('Shared storage requires --source-deployment --hosts brainard-6')
    os.umask(0o077)
    key = args.key_file.expanduser().resolve()
    if not key.is_file() or key.stat().st_mode & 0o077:
        raise SystemExit('An existing private recovery passphrase file is required')
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    output = args.output or ROOT / 'local/slurm-prebuild-backups' / stamp
    output.mkdir(parents=True, mode=0o700, exist_ok=False)
    gnupg = output / '.gnupg'; gnupg.mkdir(mode=0o700)
    gpg = ['gpg', '--no-options', '--homedir', str(gnupg), '--batch', '--yes',
           '--no-symkey-cache', '--pinentry-mode', 'loopback', '--passphrase-file', str(key)]
    index = {'created_utc': stamp, 'scope': 'Protected configuration, controller state and transactional accounting dump',
             'final_stopped_state_backup_required': not args.require_stopped,
             'source_deployment': args.source_deployment, 'archives': {}}
    if args.shared_storage:
        index['scope'] = 'Shared software, personal SSH/login files, transactional accounting and Grafana; application datasets excluded'
    index['excluded_hosts'] = [node['name'] for node in [PROFILE['controller'], *PROFILE['nodes']]
                               if args.hosts and node['name'] not in args.hosts]
    for node in [PROFILE['controller'], *PROFILE['nodes']]:
        host, ip = node['name'], node['address']
        if args.hosts and host not in args.hosts:
            continue
        remote = ['sudo.ws', '-n', 'python3', '-']
        if host != 'brainard-6':
            remote = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-o',
                      'StrictHostKeyChecking=yes', '-o', 'HostKeyAlias=' + host,
                      'gatech@' + ip, *remote]
        destination = output / (host + '.tar.gz.gpg')
        with (output / (host + '.log')).open('wb') as log:
            ssh = subprocess.Popen(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
                                    '-o', 'StrictHostKeyChecking=yes', '-o',
                                    'HostKeyAlias=' + PROFILE['controller']['host_key_alias'], 'gatech@' + PROFILE['controller']['address'],
                                    shlex.join(remote)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log)
            encrypt = subprocess.Popen(gpg + ['--cipher-algo', 'AES256', '--output', str(destination), '--symmetric'],
                                       stdin=ssh.stdout, stderr=log)
            ssh.stdout.close()
            try:
                collector = COLLECTOR.replace('__REQUIRE_STOPPED__', repr(args.require_stopped))
                collector = collector.replace('__SOURCE_DEPLOYMENT__', repr(args.source_deployment))
                collector = collector.replace('__SOURCE_VERSION__', repr(PROFILE['slurm']['version']))
                collector = collector.replace('__SHARED_STORAGE__', repr(args.shared_storage))
                ssh.stdin.write(collector.encode()); ssh.stdin.close()
                if encrypt.wait(timeout=1200 if args.shared_storage else 150) or ssh.wait(timeout=10):
                    raise RuntimeError('Backup failed for ' + host + '; inspect its private log')
            finally:
                for child in [ssh, encrypt]:
                    if child.poll() is None:
                        child.kill(); child.wait()
            decrypt = subprocess.Popen(gpg + ['--decrypt', str(destination)], stdout=subprocess.PIPE, stderr=log)
            manifest = None; hashes = {}
            try:
                with tarfile.open(fileobj=decrypt.stdout, mode='r|gz') as archive:
                    for member in archive:
                        if not member.isfile():
                            continue
                        stream = archive.extractfile(member)
                        if member.name == 'recovery/manifest.json':
                            manifest = json.load(stream)
                        else:
                            digest = hashlib.sha256()
                            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                                digest.update(chunk)
                            hashes[member.name] = digest.hexdigest()
                if decrypt.wait(timeout=10) or not manifest or hashes != manifest['files']:
                    raise RuntimeError('Encrypted archive verification failed for ' + host)
                database_host = 'brainard-6' if args.source_deployment else 'cxl09'
                state_prefix = 'var/lib/slurmctld/' if args.source_deployment else 'var/spool/slurmctld/'
                if host == database_host and not args.shared_storage and ('recovery/slurm_acct_db.sql' not in hashes or
                                             not any(p.startswith(state_prefix) for p in hashes)):
                    raise RuntimeError('Required accounting/controller recovery data missing')
            finally:
                if decrypt.poll() is None:
                    decrypt.kill(); decrypt.wait()
        index['archives'][host] = {'path': destination.name, 'bytes': destination.stat().st_size,
                                   'sha256': hashlib.sha256(destination.read_bytes()).hexdigest(),
                                   'verified_files': len(hashes)}
        print(host + ': encrypted backup decrypted and all file hashes verified', flush=True)
    (output / 'INDEX.json').write_text(json.dumps(index, indent=2) + '\n')
    print('Backup directory: ' + str(output.resolve()), flush=True)


if __name__ == '__main__':
    main()
