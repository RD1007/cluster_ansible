#!/usr/bin/env python3
"""Inspect or detach a recognized retired share; retain old data and live handles."""
import argparse
import datetime
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess


def mount_record(target):
    result = subprocess.run(['findmnt', '-J', '-M', target], text=True, capture_output=True, timeout=5)
    if result.returncode == 1:
        return None
    if result.returncode:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)['filesystems'][0]


def classify(record, profile, server):
    if not record:
        return 'unmounted'
    legacy = {'/shared/home': '/srv/cxl/home', '/projects': '/srv/cxl/projects',
              '/utilities': '/srv/cxl/utilities'}[profile['mount_path']]
    source = record['source']
    fstype = record['fstype']
    if fstype in ('nfs', 'nfs4'):
        if source in ('cxl09:' + legacy, '10.0.0.9:' + legacy):
            return 'retired'
        if not server and source == profile['address'] + ':' + profile['export_path']:
            return 'current'
    if server and fstype not in ('nfs', 'nfs4'):
        target = Path(profile['mount_path'])
        backing = Path(profile['export_path'])
        if backing.exists() and os.path.samefile(target, backing):
            return 'current'
    # Returning cxl09 can detach its old local bind; never remove its backing data.
    if not server and fstype not in ('nfs', 'nfs4') and source.endswith('[' + legacy + ']'):
        return 'retired'
    raise ValueError('Unrecognized home mount; refusing to replace: ' + repr(record))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['inspect', 'detach'])
    parser.add_argument('profile_json')
    parser.add_argument('users_json')
    args = parser.parse_args()
    profile = json.loads(args.profile_json)
    users = json.loads(args.users_json)
    server = os.uname().nodename.split('.')[0] == profile['server']
    for user in users:
        entry = pwd.getpwnam(user['name'])
        assert (entry.pw_uid, entry.pw_gid, entry.pw_dir) == (
            user['uid'], user['gid'], profile['mount_path'] + '/' + user['name']), 'Identity mismatch'
    known = {user['name'] for user in users}
    assert not [u.pw_name for u in pwd.getpwall()
                if u.pw_dir.startswith(profile['mount_path'] + '/') and u.pw_name not in known], 'Uncatalogued home users'
    if server:
        backing = Path(profile['export_path'])
        assert backing.resolve() == backing, 'Home backing path must not follow a symlink'
        if backing.exists():
            assert backing.is_dir(), 'Home backing path is not a directory'
            for user in users:
                home = backing / user['name']
                assert not home.is_symlink(), 'Refusing a symlink home'
                if home.exists():
                    entry = home.stat()
                    assert home.is_dir() and (entry.st_uid, entry.st_gid) == (user['uid'], user['gid']), 'Existing home ownership mismatch'
    record = mount_record(profile['mount_path'])
    state = classify(record, profile, server)
    backup = None
    if args.mode == 'detach' and state == 'retired':
        backup = Path('/var/backups/phoenix-homes' if profile['mount_path'] == '/shared/home' else '/var/backups/phoenix-shared-storage') / datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        backup.mkdir(parents=True, mode=0o700)
        os.chmod(backup.parent, 0o700)
        shutil.copy2('/etc/fstab', backup / 'fstab')
        (backup / 'old-mount.json').write_text(json.dumps(record, indent=2) + '\n')
        # A regular unmount can hang indefinitely on dead hard NFS. Lazy detach
        # preserves existing references; old sessions must reconnect afterwards.
        subprocess.run(['umount', '--lazy', '--', profile['mount_path']], check=True, timeout=10)
        assert mount_record(profile['mount_path']) is None, 'Old mount still visible'
    print(json.dumps({'state': state, 'changed': backup is not None,
                      'backup': str(backup) if backup else None}))


if __name__ == '__main__':
    main()
