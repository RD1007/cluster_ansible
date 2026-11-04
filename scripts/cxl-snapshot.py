#!/usr/bin/env python3
"""Capture encrypted CXL recovery archives without changing node configuration."""
import argparse
import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parent.parent


def sha256(path):
    h = hashlib.sha256()
    with path.open('rb') as src:
        for block in iter(lambda: src.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jump', default='gatech@209.234.162.155')
    parser.add_argument('--user', default='rdillon9')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--key-file', type=Path,
                        default=Path.home() / '.local/share/cluster-ansible/recovery.passphrase')
    args = parser.parse_args()
    os.umask(0o077)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out = (args.output or ROOT / 'local/snapshots' / stamp).resolve()
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    key = args.key_file.expanduser().resolve()
    key.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not key.exists():
        with key.open('x') as f:
            f.write(secrets.token_hex(32) + '\n')
    if key.stat().st_mode & 0o077:
        raise SystemExit('Recovery passphrase file must have mode 0600')
    gpg_home = out / '.gnupg'
    gpg_home.mkdir(mode=0o700)
    gpg = ['gpg', '--no-options', '--homedir', str(gpg_home), '--batch', '--yes',
           '--no-symkey-cache', '--pinentry-mode', 'loopback', '--passphrase-file', str(key)]
    index = {'created_utc': stamp, 'key_file': str(key),
             'git_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
             'nodes': {}, 'artifacts': {}, 'scope': 'Configuration and accounting; not application data or a disk image'}
    munge_hashes = []
    collector = (ROOT / 'scripts/cxl-snapshot-collect.py').read_bytes()

    def verify(path, node=False):
        hashes, metadata, members = {}, None, []
        with (out / 'verification.log').open('ab') as err:
            proc = subprocess.Popen(gpg + ['--decrypt', str(path)], stdout=subprocess.PIPE, stderr=err)
            try:
                with tarfile.open(fileobj=proc.stdout, mode='r|gz') as tar:
                    for item in tar:
                        members.append(item.name)
                        if not item.isfile():
                            continue
                        stream = tar.extractfile(item)
                        if item.name == 'recovery/metadata.json':
                            metadata = json.load(stream)
                        else:
                            digest = hashlib.sha256()
                            for block in iter(lambda: stream.read(1024 * 1024), b''):
                                digest.update(block)
                            hashes[item.name] = digest.hexdigest()
                if proc.wait(timeout=30) != 0:
                    raise RuntimeError('Archive decryption verification failed')
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        if node:
            if not metadata or metadata['file_errors']:
                raise RuntimeError('Snapshot has missing metadata or configuration read errors; inspect encrypted metadata')
            for f in metadata['files']:
                if hashes.get(f['path']) != f['sha256']:
                    raise RuntimeError('Configuration changed during capture; archive manifest verification failed')
            for required in ('etc/munge/munge.key', 'etc/fstab', 'etc/ssh/sshd_config'):
                if required not in hashes:
                    raise RuntimeError('Missing required recovery file: ' + required)
            munge_hashes.append(hashes['etc/munge/munge.key'])
            if metadata['node'] == 'cxl09' and (
                metadata.get('accounting_dump', {}).get('rc') != 0 or
                'recovery/slurm_acct_db.sql' not in hashes
            ):
                raise RuntimeError('Accounting database dump is missing or failed')
        return metadata, len(members)

    for node in ('cxl05', 'cxl07', 'cxl09'):
        path = out / (node + '.tar.gz.gpg')
        with (out / (node + '-capture.log')).open('wb') as err:
            ssh = subprocess.Popen(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=20',
                                    '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=3',
                                    '-J', args.jump, args.user + '@' + node, 'sudo -n python3 -'],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err)
            enc = subprocess.Popen(gpg + ['--cipher-algo', 'AES256', '--output', str(path), '--symmetric'],
                                   stdin=ssh.stdout, stderr=err)
            ssh.stdout.close()
            try:
                ssh.stdin.write(collector)
                ssh.stdin.close()
                enc_rc = enc.wait(timeout=300)
                ssh_rc = ssh.wait(timeout=30)
                if enc_rc or ssh_rc:
                    raise RuntimeError('Capture failed for ' + node + '; see private capture log')
            finally:
                for proc in (ssh, enc):
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
        metadata, count = verify(path, node=True)
        failures = [name for name, result in metadata['commands'].items() if result['rc'] != 0]
        index['nodes'][node] = {'archive': path.name, 'sha256': sha256(path), 'bytes': path.stat().st_size,
                                'members': count, 'started_utc': metadata['started_utc'],
                                'finished_utc': metadata['finished_utc'], 'optional_command_failures': failures,
                                'accounting_dump': metadata.get('accounting_dump', {}).get('rc') == 0}
        print(node + ': encrypted archive decrypted and file hashes verified', flush=True)
    index['munge_keys_match'] = len(set(munge_hashes)) == 1
    if not index['munge_keys_match']:
        raise RuntimeError('Munge keys differ across nodes')

    bundle = out / 'main.bundle'
    subprocess.run(['git', 'bundle', 'create', str(bundle), 'main'], cwd=ROOT, check=True)
    index['artifacts'][bundle.name] = {'sha256': sha256(bundle), 'bytes': bundle.stat().st_size}
    workspace = out / 'controller-workspace.tar.gz.gpg'
    files = subprocess.check_output(['git', 'ls-files', '-c', '-o', '--exclude-standard', '-z'], cwd=ROOT).split(b'\0')
    with (out / 'controller-capture.log').open('wb') as err:
        enc = subprocess.Popen(gpg + ['--cipher-algo', 'AES256', '--output', str(workspace), '--symmetric'],
                               stdin=subprocess.PIPE, stderr=err)
        try:
            with tarfile.open(fileobj=enc.stdin, mode='w|gz') as tar:
                for raw in sorted(set(files)):
                    if raw:
                        name = os.fsdecode(raw)
                        path = ROOT / name
                        if path.is_file() or path.is_symlink():
                            tar.add(path, arcname=name, recursive=False)
                env = ROOT / '.env.cxl'
                if env.exists():
                    tar.add(env, arcname='.env.cxl', recursive=False)
                vendor = ROOT / 'local/vendor-install-evidence/CN5000_OPXSoftware-UBUNTU26.04-12.4.0.0.16.tgz'
                if not vendor.exists() or sha256(vendor) != 'a42be74f4f5884404d100fb0caacecc633eba7c904e9f9698b0266ac35970474':
                    raise RuntimeError('Captured vendor distribution is missing or has a different checksum')
                tar.add(vendor, arcname=str(vendor.relative_to(ROOT)), recursive=False)
                exporter_cache = ROOT / 'local/exporter-artifacts'
                for name in ('nvidia_gpu_exporter', 'GPU-LICENSE',
                             'nvidia_gpu_exporter-nvml_1.17.0_linux_x86_64.tar.gz'):
                    artifact = exporter_cache / name
                    if artifact.exists():
                        tar.add(artifact, arcname=str(artifact.relative_to(ROOT)), recursive=False)
                monitor_cache = ROOT / 'local/cxl-monitor-artifacts'
                for name in ('ndctl-v81.tar.gz', 'build-options.txt',
                             'cxl-monitor-81-tracefs-ubuntu26-amd64.tar.gz'):
                    artifact = monitor_cache / name
                    if artifact.exists():
                        tar.add(artifact, arcname=str(artifact.relative_to(ROOT)), recursive=False)
            enc.stdin.close()
            if enc.wait(timeout=120):
                raise RuntimeError('Controller workspace encryption failed')
        finally:
            if enc.poll() is None:
                enc.kill()
                enc.wait()
    _, count = verify(workspace)
    index['artifacts'][workspace.name] = {'sha256': sha256(workspace), 'bytes': workspace.stat().st_size,
                                         'members': count, 'contains_private_env': True,
                                         'contains_cornelis_distribution': True,
                                         'contains_exporter_artifacts': (ROOT / 'local/exporter-artifacts/nvidia_gpu_exporter').exists()}
    (out / 'INDEX.json').write_text(json.dumps(index, indent=2) + '\n')
    (out / 'SHA256SUMS').write_text(''.join(
        sha256(p) + '  ' + p.name + '\n'
        for p in sorted(out.iterdir()) if p.is_file() and p.name.endswith(('.gpg', '.bundle'))))
    print('Snapshot complete: ' + str(out), flush=True)
    print('Recovery key file (keep a separate secure copy): ' + str(key), flush=True)


if __name__ == '__main__':
    main()
