#!/usr/bin/env python3
"""Prepare a private-home user; optionally apply OS accounts, never Slurm."""
import argparse
import fcntl
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r'^[a-z][a-z0-9_]{0,30}$')
LIMIT_KEYS = ('cpus_per_job', 'cpus_total', 'memory_mb_per_job', 'memory_mb_total',
              'gpus_per_job', 'gpus_total', 'running_jobs', 'submitted_jobs', 'wall_minutes')


class IndentedDumper(yaml.SafeDumper):
    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


def dump_policy(value):
    return yaml.dump(value, Dumper=IndentedDumper, sort_keys=False)


def validate_user(user):
    if not NAME.fullmatch(user['name']) or user['name'] in ('root', 'gatech'):
        raise ValueError('Use an ordinary lowercase username, never root or gatech')
    if user['kind'] != 'guest' or user['uid'] < 30000 or user['gid'] < 30000:
        raise ValueError('Additional users require dedicated identities starting at 30000')
    limits = user['limits']
    if limits.get('unlimited', False):
        raise ValueError('Additional users must have finite limits; unlimited is reserved for the team')
    for key in LIMIT_KEYS:
        if type(limits.get(key)) is not int or limits[key] < (0 if key.startswith('gpus_') else 1):
            raise ValueError('Invalid or missing finite limit: ' + key)
    for stem in ('cpus', 'memory_mb', 'gpus'):
        if limits[stem + '_per_job'] > limits[stem + '_total']:
            raise ValueError(stem + ' per-job limit exceeds total limit')
    if limits['running_jobs'] > limits['submitted_jobs']:
        raise ValueError('Running-job limit exceeds submitted-job limit')
    if not limits.get('partitions') or any(not NAME.fullmatch(p) for p in limits['partitions']):
        raise ValueError('At least one valid partition is required')
    with tempfile.NamedTemporaryFile(mode='w', suffix='.pub') as public:
        public.write(user['pubkey'] + '\n'); public.flush()
        subprocess.run(['ssh-keygen', '-lf', public.name], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def choose_id(users):
    occupied = {u[k] for u in users for k in ('uid', 'gid')}
    return next(i for i in range(30000, 60000) if i not in occupied)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('username', nargs='?')
    parser.add_argument('--public-key', type=Path)
    parser.add_argument('--limits-json', type=Path, help='Noninteractive limits input; all fields required')
    parser.add_argument('--write', action='store_true', help='Save the registry entry after preview')
    parser.add_argument('--apply-os', action='store_true', help='Explicitly deploy OS accounts, with interactive sudo')
    args = parser.parse_args()
    name = args.username or input('Username: ').strip()
    if not NAME.fullmatch(name) or name in ('root', 'gatech'):
        raise SystemExit('Invalid additional username')
    inv = ROOT / 'inventories/competition'
    registry = ROOT / 'accounts/competition'
    # Keep the lock outside Git; parallel enrollment cannot reserve the same ID.
    lockdir = ROOT / 'local/user-enrollment'; lockdir.mkdir(parents=True, exist_ok=True)
    with (lockdir / 'registry.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        policy = yaml.safe_load((inv / 'group_vars/all/users.yml').read_text())
        users = policy.get('cluster_accounts_team_users')
        if not isinstance(users, list):
            users = json.loads((ROOT / policy['cluster_accounts_team_registry']).read_text())['users']
        for file in sorted(registry.glob('*.yml')):
            users += list(yaml.safe_load(file.read_text()).values())
        existing = next((u for u in users if u['name'] == name), None)
        if existing and existing['kind'] != 'guest':
            raise SystemExit('This is an existing team identity; edit its reviewed policy instead')
        keyfile = args.public_key or Path(input('SSH public-key file (.pub): ').strip()).expanduser()
        pubkey = keyfile.read_text().strip()
        if '\n' in pubkey or pubkey.startswith('-----'):
            raise SystemExit('Provide one SSH PUBLIC key, never a private key')
        if args.limits_json:
            limits = json.loads(args.limits_json.read_text())
        else:
            prior = existing.get('limits', {}) if existing else {}
            defaults = dict(zip(LIMIT_KEYS, (1, 1, 2048, 2048, 0, 0, 1, 3, 30)))
            limits = {}
            for key, default in defaults.items():
                value = input(f'{key} [{prior.get(key, default)}]: ').strip()
                limits[key] = int(value or prior.get(key, default))
            parts = input('Allowed partitions, comma-separated [compute]: ').strip()
            limits['partitions'] = [p.strip() for p in (parts or 'compute').split(',')]
        uid = existing['uid'] if existing else choose_id(users)
        user = {'name': name, 'uid': uid, 'gid': existing['gid'] if existing else uid,
                'kind': 'guest', 'pubkey': pubkey, 'software_groups': [], 'limits': limits}
        validate_user(user)
        print(dump_policy({'enrolled_' + name: user}))
        print('Private home:', '/shared/home/' + name)
        print('No sudo, no team groups. UID/GID are reserved candidates, checked on every host before deployment.')
        if not (args.write or args.apply_os):
            if not sys.stdin.isatty() or input('Save this registry entry? [y/N]: ').lower() != 'y':
                print('Preview only; nothing saved or deployed.'); return
        target = registry / (name + '.yml')
        with tempfile.NamedTemporaryFile(mode='w', dir=registry, delete=False) as f:
            f.write(dump_policy({'enrolled_' + name: user}))
            temp = Path(f.name)
        temp.chmod(0o644); temp.replace(target)
        print('Saved:', target)
    if args.apply_os:
        subprocess.run(['ansible-playbook', '-i', str(inv), str(ROOT / 'playbooks/cluster_accounts.yml'),
                        '-e', 'cluster_access_apply=true', '-e', 'cluster_enroll_name=' + name,
                        '--ask-become-pass'], cwd=ROOT, check=True)
    else:
        print('No hosts contacted. Use --apply-os later to create OS accounts after reviewing network/mount readiness.')
    print('Slurm remains untouched. Accounting enrollment is a separate explicit playbook after controller activation.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, subprocess.CalledProcessError) as error:
        print('Enrollment failed:', error, file=sys.stderr)
        sys.exit(1)
