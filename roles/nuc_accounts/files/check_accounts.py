#!/usr/bin/env python3
"""Read account readiness as the existing numeric identities; do not alter NFS data."""
import argparse
import grp
import json
import os
from pathlib import Path
import pwd
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('mode', choices=['before', 'after'])
parser.add_argument('users_json')
parser.add_argument('home_profile_json')
parser.add_argument('storage_profile_json')
parser.add_argument('--sudo-users-json', default='[]')
args = parser.parse_args()
users = json.loads(args.users_json)
home_profile = json.loads(args.home_profile_json)
storage_profile = json.loads(args.storage_profile_json)
approved_sudo = set(json.loads(args.sudo_users_json))
assert os.uname().nodename.split('.')[0] == 'brainard-6'
assert len({u['uid'] for u in users}) == len(users)
assert len({u['gid'] for u in users}) == len(users)
for u in users:
    assert not u.get('admin', False), 'Personal NUC accounts must not be admins'
    for entry in pwd.getpwall():
        if entry.pw_uid == u['uid'] or entry.pw_name == u['name']:
            assert entry.pw_name == u['name'] and entry.pw_uid == u['uid'], 'User identity conflict'
            assert entry.pw_gid == u['gid'], 'Primary group conflict'
            assert entry.pw_dir == '/shared/home/' + u['name'], 'Existing home differs; do not migrate it'
    for entry in grp.getgrall():
        if entry.gr_gid == u['gid'] or entry.gr_name == u['name']:
            assert entry.gr_name == u['name'] and entry.gr_gid == u['gid'], 'Group identity conflict'
for entry in grp.getgrall():
    if entry.gr_gid == 20000 or entry.gr_name == 'phoenix':
        assert entry.gr_name == 'phoenix' and entry.gr_gid == 20000, 'Project group identity conflict'
subprocess.run(['findmnt', '-rn', '-M', home_profile['mount_path']], check=True, capture_output=True, timeout=5)
assert os.path.samefile(home_profile['mount_path'], home_profile['export_path']), 'NUC home bind points at the wrong backing directory'
project_profile = next(s for s in storage_profile['shares'] if s['name'] == 'projects')
subprocess.run(['findmnt', '-rn', '-M', project_profile['mount_path']], check=True, capture_output=True, timeout=5)
assert os.path.samefile(project_profile['mount_path'], project_profile['export_path']), 'Wrong project backing path'
probe = r'''
import json,os,pathlib,stat,sys
u=json.loads(sys.argv[1]); others=json.loads(sys.argv[2])
h=pathlib.Path('/shared/home')/u['name'];key=h/'.ssh/authorized_keys'
assert h.is_dir() and h.stat().st_uid==u['uid'], 'Home missing or incorrectly owned'
assert stat.S_IMODE(h.stat().st_mode)==0o700, 'Home must remain private'
assert os.access(h,os.R_OK|os.W_OK|os.X_OK), 'Home access failed'
assert key.is_file() and key.stat().st_uid==u['uid'] and os.access(key,os.R_OK), 'SSH key file unavailable'
expected=u['pubkey'].split()[1]
assert any(expected in line.split() for line in key.read_text().splitlines() if not line.lstrip().startswith('#')), 'Expected laptop key missing'
assert os.access('/projects/phoenix',os.R_OK|os.W_OK|os.X_OK), 'Project access failed'
for name in others:
 if name!=u['name']:
  assert not os.access('/shared/home/'+name,os.R_OK|os.X_OK), 'Another personal home is accessible'
print(json.dumps({'user':u['name'],'home_private':True,'shared_project_access':True,'ssh_key_present':True}))
'''
results = []
for u in users:
    if args.mode == 'after':
        entry = pwd.getpwnam(u['name'])
        groups = os.getgrouplist(u['name'], entry.pw_gid)
        assert 20000 in groups, 'Missing phoenix membership'
        assert 27 not in groups, 'Unexpected sudo group membership'
        assert entry.pw_shell == '/bin/bash'
        sudo = subprocess.run(['/usr/bin/sudo.ws', '-l', '-U', u['name']], capture_output=True, text=True, timeout=10, env=dict(os.environ, LC_ALL='C'))
        denied = 'User ' + u['name'] + ' is not allowed to run sudo on '
        if u['name'] in approved_sudo:
            root_probe = subprocess.run(['runuser', '-u', u['name'], '--', '/usr/bin/sudo.ws', '-n', 'id', '-u'],
                                        capture_output=True, text=True, timeout=10)
            assert root_probe.returncode == 0 and root_probe.stdout.strip() == '0', 'Approved sudo access failed'
        else:
            assert sudo.returncode in (0, 1) and denied in sudo.stdout, 'Unexpected or unverified sudo access'
    else:
        groups = [20000]
    result = subprocess.run(['setpriv', '--reuid=' + str(u['uid']), '--regid=' + str(u['gid']),
                             '--groups=' + ','.join(map(str, groups)), 'python3', '-c', probe,
                             json.dumps(u), json.dumps([x['name'] for x in users])],
                            capture_output=True, text=True, timeout=10)
    if result.returncode:
        raise SystemExit(u['name'] + ': ' + result.stderr[-1000:])
    results.append(json.loads(result.stdout))
print(json.dumps({'mode': args.mode, 'checks': results}))
