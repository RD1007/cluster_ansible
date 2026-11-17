#!/usr/bin/env python3
"""Read existing team identities and NFS access without altering user files or sessions."""
import argparse
import grp
import json
import os
from pathlib import Path
import pwd
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--require-nonsudo', action='store_true')
parser.add_argument('--approved-sudo-users', default='[]')
parser.add_argument('--slurm-prefix', required=True)
parser.add_argument('--slurm-version', required=True)
args = parser.parse_args()
approved_sudo = set(json.loads(args.approved_sudo_users))
users = json.load(__import__('sys').stdin)
host = os.uname().nodename.split('.')[0]
assert host in ['brainard-6', 'cxl05', 'cxl07', 'cxl09']
probe = r'''
import json,os,pathlib,stat,sys
user=json.loads(sys.argv[1]);names=json.loads(sys.argv[2])
home=pathlib.Path('/shared/home')/user['name']
assert home.stat().st_uid==user['uid'] and stat.S_IMODE(home.stat().st_mode)==0o700
assert os.access(home,os.R_OK|os.W_OK|os.X_OK)
keys=(home/'.ssh/authorized_keys').read_text()
assert any(user['pubkey'].split()[1] in line.split() for line in keys.splitlines() if not line.lstrip().startswith('#'))
assert os.access('/projects/phoenix',os.R_OK|os.W_OK|os.X_OK)
for name in names:
 if name!=user['name']:assert not os.access('/shared/home/'+name,os.R_OK|os.X_OK)
print(json.dumps({'home_private':True,'project_access':True,'laptop_key_present':True}))
'''
results = []
for user in users:
    entry = pwd.getpwnam(user['name'])
    assert (entry.pw_uid, entry.pw_gid) == (user['uid'], user['gid']), user['name']
    assert entry.pw_dir == '/shared/home/' + user['name'] and entry.pw_shell == '/bin/bash'
    groups = os.getgrouplist(user['name'], entry.pw_gid)
    assert grp.getgrnam('phoenix').gr_gid in groups
    sudo = subprocess.run(['sudo.ws', '-n', '-l', '-U', user['name']],
                          capture_output=True, text=True, timeout=10, env=dict(os.environ, LC_ALL='C'))
    nonsudo = ('User ' + user['name'] + ' is not allowed to run sudo on ') in sudo.stdout
    if user['name'] in approved_sudo:
        root_probe = subprocess.run(['runuser', '-u', user['name'], '--', 'sudo.ws', '-n', 'id', '-u'],
                                    capture_output=True, text=True, timeout=10)
        assert root_probe.returncode == 0 and root_probe.stdout.strip() == '0', user['name'] + ': approved sudo failed'
    elif args.require_nonsudo:
        assert grp.getgrnam('sudo').gr_gid not in groups, user['name'] + ' remains in sudo group'
        assert nonsudo, user['name'] + ' retains an effective sudo grant'
    result = subprocess.run(['setpriv', '--reuid=' + str(entry.pw_uid), '--regid=' + str(entry.pw_gid),
                             '--init-groups', 'python3', '-c', probe, json.dumps(user),
                             json.dumps([u['name'] for u in users])], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, user['name'] + ': ' + result.stderr[-1000:]
    shell = subprocess.run(['runuser', '-u', user['name'], '--', 'bash', '-lc',
                            'command -v srun; srun --version'], capture_output=True, text=True, timeout=15)
    assert shell.returncode == 0 and shell.stdout.splitlines() == [
        args.slurm_prefix + '/bin/srun', 'slurm ' + args.slurm_version], user['name'] + ': unexpected Slurm login path'
    results.append(dict(user=user['name'], no_sudo=nonsudo, source_login_path=True, **json.loads(result.stdout)))
print(json.dumps({'host': host, 'users': results, 'sessions_terminated': False}))
