#!/usr/bin/env python3
"""Interactively enroll a private-home user through Ansible, with finite Slurm limits."""
import argparse
import fcntl
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r'^[a-z][a-z0-9_]{0,30}$')
KEY = re.compile(r'^(ssh-ed25519|ssh-rsa|ecdsa-sha2-[^ ]+) [A-Za-z0-9+/=]+(?: [^\r\n]*)?$')
LIMIT_KEYS = ('cpus_per_job', 'cpus_total', 'memory_mb_per_job', 'memory_mb_total',
              'gpus_per_job', 'gpus_total', 'running_jobs', 'submitted_jobs', 'wall_minutes')
PROMPTS = (
    ('cpus_per_job', 'Maximum CPUs in one job', 1),
    ('cpus_total', 'Maximum CPUs across running jobs', 1),
    ('memory_mb_per_job', 'Maximum memory in one job (MiB)', 2048),
    ('memory_mb_total', 'Maximum memory across running jobs (MiB)', 2048),
    ('gpus_per_job', 'Maximum GPUs in one job (0 = no GPUs)', 0),
    ('gpus_total', 'Maximum GPUs across running jobs (0 = no GPUs)', 0),
    ('running_jobs', 'Maximum simultaneous running jobs', 1),
    ('submitted_jobs', 'Maximum running plus pending jobs', 3),
    ('wall_minutes', 'Maximum runtime per job (minutes)', 30),
)


class IndentedDumper(yaml.SafeDumper):
    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


def dump_policy(value):
    return yaml.dump(value, Dumper=IndentedDumper, sort_keys=False)


def validate_user(user):
    if not NAME.fullmatch(user['name']) or user['name'] in ('root', 'gatech'):
        raise ValueError('Use an ordinary lowercase username, never root or gatech')
    if user['kind'] != 'guest' or any(type(user[k]) is not int or not 30000 <= user[k] < 60000 for k in ('uid', 'gid')):
        raise ValueError('Additional users require dedicated UID/GID values between 30000 and 59999')
    if user.get('admin') or user.get('software_groups'):
        raise ValueError('This onboarding command grants neither sudo nor shared software/project groups')
    comment = user.get('comment', '')
    if not isinstance(comment, str) or len(comment) > 128 or re.search(r'[:\x00-\x1f\x7f]', comment):
        raise ValueError('Name/description must be at most 128 characters without colons or control characters')
    limits = user['limits']
    if not isinstance(limits, dict) or limits.get('unlimited', False):
        raise ValueError('Additional users must have finite limits; unlimited is reserved for the team')
    for key in LIMIT_KEYS:
        if type(limits.get(key)) is not int or limits[key] < (0 if key.startswith('gpus_') else 1):
            raise ValueError('Invalid or missing finite limit: ' + key)
    for stem in ('cpus', 'memory_mb', 'gpus'):
        if limits[stem + '_per_job'] > limits[stem + '_total']:
            raise ValueError(stem + ' per-job limit exceeds total limit')
    if limits['running_jobs'] > limits['submitted_jobs']:
        raise ValueError('Running-job limit exceeds submitted-job limit')
    partitions = limits.get('partitions')
    if not isinstance(partitions, list) or not partitions or any(not isinstance(p, str) or not NAME.fullmatch(p) for p in partitions):
        raise ValueError('At least one valid partition is required')
    if len(partitions) != len(set(partitions)):
        raise ValueError('Partitions must not contain duplicates')
    if not isinstance(user['pubkey'], str) or not KEY.fullmatch(user['pubkey']):
        raise ValueError('Provide exactly one SSH public key, without authorized_keys options or private-key material')
    with tempfile.NamedTemporaryFile(mode='w', suffix='.pub') as public:
        public.write(user['pubkey'] + '\n'); public.flush()
        result = subprocess.run(['ssh-keygen', '-lf', public.name], check=True, capture_output=True, text=True)
    return result.stdout.strip()


def choose_id(users):
    occupied = {u[k] for u in users for k in ('uid', 'gid')}
    return next(i for i in range(30000, 60000) if i not in occupied)


def load_users():
    inv = ROOT / 'inventories/competition'
    policy = yaml.safe_load((inv / 'group_vars/all/users.yml').read_text())
    users = policy.get('cluster_accounts_team_users')
    if not isinstance(users, list):
        users = json.loads((ROOT / policy['cluster_accounts_team_registry']).read_text())['users']
    for file in sorted((ROOT / 'accounts/competition').glob('*.yml')):
        users += list(yaml.safe_load(file.read_text()).values())
    for field in ('name', 'uid', 'gid'):
        if len({u[field] for u in users}) != len(users):
            raise ValueError('Duplicate ' + field + ' in the local registry; reconcile it before enrollment')
    return users


def prompt_limits(prior):
    print('\nChoose finite scheduler limits. Memory is MiB; totals cover running jobs.')
    limits = {}
    for key, label, default in PROMPTS:
        while True:
            value = input(f'{label} [{prior.get(key, default)}]: ').strip()
            try:
                number = int(value or prior.get(key, default))
                if number < (0 if key.startswith('gpus_') else 1):
                    raise ValueError
                limits[key] = number
                break
            except ValueError:
                print('Enter a nonnegative integer for GPUs, or a positive integer for other limits.')
    default_parts = ','.join(prior.get('partitions', ['compute']))
    parts = input(f'Allowed partitions, comma-separated [{default_parts}]: ').strip()
    limits['partitions'] = [p.strip() for p in (parts or default_parts).split(',')]
    return limits


def deploy(args, name, existing):
    executable = shutil.which('ansible-playbook')
    if not executable:
        raise ValueError('ansible-playbook is unavailable; activate the Ansible environment and rerun. Registry is saved.')
    inventory = (args.inventory or ROOT / 'inventories/cn5000').expanduser().resolve()
    if not inventory.exists():
        raise ValueError('Inventory does not exist: ' + str(inventory))
    variables = {
        'cluster_enroll_name': name,
        'onboarding_apply': not args.preflight,
        'onboarding_preflight_only': args.preflight,
        'onboarding_allow_existing': bool(existing),
        'onboarding_include_slurm': not args.apply_os,
    }
    # Structured arguments, no shell interpolation of names, paths or keys.
    command = [executable, '-i', str(inventory), str(ROOT / 'playbooks/onboard_user.yml'),
               '--extra-vars', json.dumps(variables)]
    if not args.no_ask_become_pass:
        command.append('--ask-become-pass')
    print('\nRunning read-only preflight.' if args.preflight else '\nRunning Ansible for this user only.')
    print('Use the gatech sudo password for the NUC/compute nodes when prompted.')
    try:
        subprocess.run(command, cwd=ROOT, check=True)
    except subprocess.CalledProcessError:
        print('Enrollment stopped. The registry was retained for recovery. Some steps may have completed;'
              ' fix the reported error and rerun the same user. No automatic account/data deletion.', file=sys.stderr)
        raise
    if args.preflight:
        print('Preflight passed. No accounts or scheduler records were changed.')
    elif args.apply_os:
        print('OS enrollment complete. Slurm enrollment was intentionally skipped.')
    else:
        profile = json.loads((ROOT / 'vars/competition-cluster.json').read_text())
        print(f"\nLogin: ssh {name}@{profile['controller']['address']}")
        print('Submit jobs from your private home; use --account=guests and an allowed partition.')
        print('Compute SSH requires a Slurm allocation. No sudo or team project access was granted.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('username', nargs='?')
    parser.add_argument('--public-key', type=Path)
    parser.add_argument('--full-name', help='Optional passwd name/description')
    parser.add_argument('--uid', type=int, help='Reviewed UID/GID candidate, otherwise selected automatically')
    parser.add_argument('--limits-json', type=Path, help='Noninteractive finite limits; all fields required')
    parser.add_argument('--inventory', type=Path, help='Default: inventories/cn5000 (NUC jump transport)')
    parser.add_argument('--no-ask-become-pass', action='store_true', help='Use already working noninteractive sudo')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--write', action='store_true', help='Save the public registry only; contact no hosts')
    modes.add_argument('--apply', action='store_true', help='Enroll the selected OS user and finite Slurm limits')
    modes.add_argument('--apply-os', action='store_true', help='Enroll only OS accounts; do not invoke Slurm')
    modes.add_argument('--preflight', action='store_true', help='Save candidate and run read-only remote checks')
    args = parser.parse_args()
    name = args.username or input('Username: ').strip()
    if not NAME.fullmatch(name) or name in ('root', 'gatech'):
        raise ValueError('Invalid additional username')
    registry = ROOT / 'accounts/competition'
    registry.mkdir(parents=True, exist_ok=True)
    lockdir = ROOT / 'local/user-enrollment'; lockdir.mkdir(parents=True, exist_ok=True)
    # Hold the lock through deployment so another local run cannot rewrite this policy mid-flight.
    with (lockdir / 'registry.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        users = load_users()
        existing = next((u for u in users if u['name'] == name), None)
        if existing and existing['kind'] != 'guest':
            raise ValueError('This is an existing team identity; edit its reviewed policy instead')
        keyfile = args.public_key or Path(input('SSH PUBLIC-key filepath (.pub): ').strip())
        keyfile = keyfile.expanduser().resolve()
        if not keyfile.is_file() or keyfile.stat().st_size > 16384:
            raise ValueError('Choose a public-key file smaller than 16 KiB')
        comment = args.full_name
        if comment is None:
            prior_comment = existing.get('comment', '') if existing else ''
            comment = prior_comment
            if sys.stdin.isatty():
                comment = input(f'Full name or description [{prior_comment}]: ').strip() or prior_comment
        limits = json.loads(args.limits_json.expanduser().read_text()) if args.limits_json else prompt_limits(existing.get('limits', {}) if existing else {})
        uid = existing['uid'] if existing else (args.uid if args.uid is not None else choose_id(users))
        if existing and args.uid is not None and args.uid != uid:
            raise ValueError('Refusing to renumber an existing user or shared files')
        gid = existing['gid'] if existing else uid
        if any(u['name'] != name and ({uid, gid} & {u['uid'], u['gid']}) for u in users):
            raise ValueError('Requested UID/GID conflicts with another registered user')
        user = {'name': name, 'uid': uid, 'gid': gid, 'kind': 'guest',
                'pubkey': keyfile.read_text().strip(), 'software_groups': [], 'limits': limits}
        if comment:
            user['comment'] = comment
        fingerprint = validate_user(user)
        print('\n' + dump_policy({'enrolled_' + name: user}))
        print('Key fingerprint:', fingerprint)
        print('Private home:', '/shared/home/' + name, '(0700, backed by NUC NFS storage)')
        print('Targets: NUC and all three compute nodes. No sudo, team project or shared software grants.')
        print('Identity is a local reservation; all hosts are checked before provisioning.')
        if existing:
            print('Existing registry entry: rerun updates this user only and preserves its UID/GID.')
        if not any((args.write, args.apply, args.apply_os, args.preflight)):
            if not sys.stdin.isatty():
                print('Preview only; nothing saved or deployed.'); return
            print('\n1: Create/update user and Slurm limits\n2: Create/update OS account only\n3: Save registry only\n4: Save and run read-only preflight\n0: Cancel')
            action = input('Action [0]: ').strip() or '0'
            if action == '0':
                print('Cancelled; nothing saved or deployed.'); return
            if action not in ('1', '2', '3', '4'):
                raise ValueError('Unknown action; nothing saved or deployed')
            args.apply, args.apply_os, args.write, args.preflight = (action == x for x in ('1', '2', '3', '4'))
        target = registry / (name + '.yml')
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', dir=registry, delete=False) as f:
                temporary = Path(f.name)
                f.write(dump_policy({'enrolled_' + name: user}))
            temporary.chmod(0o644); temporary.replace(target)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)
        print('Saved:', target)
        if args.write:
            print('No hosts contacted. Rerun with --apply or --preflight when ready.')
        else:
            deploy(args, name, existing)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, StopIteration, subprocess.CalledProcessError, EOFError, KeyboardInterrupt) as error:
        print('Enrollment stopped:', error, file=sys.stderr)
        sys.exit(1)
