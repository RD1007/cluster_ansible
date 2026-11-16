#!/usr/bin/env python3
"""Gated initial UFW activation and explicit verified commit. No Slurm changes."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import time
import uuid

import current
import recovery

BASE=Path('/var/lib/phoenix-firewall')
BACKUPS=Path('/var/backups/phoenix-firewall')
REQUIRED_CHECKS=('fresh_admin_ssh','private_boundary','dns','storage','internet',
                 'monitoring','slurm_smoke','mpi_smoke')


def require(condition,message):
    if not condition:raise ValueError(message)


def run(*args,**kwargs):
    return subprocess.run(args,check=True,text=True,capture_output=True,timeout=30,**kwargs)


def atomic(path,text,mode=0o600):
    temporary=path.with_name(path.name+'.'+uuid.uuid4().hex)
    try:
        with temporary.open('x') as f:
            f.write(text);f.flush();os.fsync(f.fileno())
        temporary.chmod(mode);temporary.replace(path)
    finally:temporary.unlink(missing_ok=True)


def rules_hash():
    parts=[]
    for tool in ('iptables-save','ip6tables-save'):
        parts += [re.sub(r'\[\d+:\d+\]','[0:0]',s) for s in run(tool).stdout.splitlines() if not s.startswith('#')]
    return hashlib.sha256('\n'.join(parts).encode()).hexdigest()


def file_hash():
    h=hashlib.sha256()
    for path in sorted(Path('/etc/ufw').rglob('*')):
        if path.is_file():h.update(str(path).encode()+path.read_bytes())
    h.update(Path('/etc/default/ufw').read_bytes())
    return h.hexdigest()


def validate_candidate(candidate, lifecycle_test=False):
    topology,settings=current.load_inputs()
    policy=candidate['policy']
    require(policy==current.build(topology,settings,policy['host']),'Candidate policy differs from current catalogs')
    require(candidate.get('source_sha256')==current.source_manifest(),'Candidate was not tested with this exact code/catalog bundle')
    require(set(candidate['files'])==set(current.FILES),'Unexpected or missing UFW files')
    require(re.search(r'^ENABLED=no$',candidate['files']['ufw.conf'],re.M),'Staged candidate must remain boot-inactive')
    tests=candidate['tests']
    for key in ('nat_preserved','libvirt_preserved'):require(tests.get(key) is True,'Missing test: '+key)
    for key in ('enable_reload_disable','rollback_logic','partial_failure_forwarding_restore','timer_units_syntax','boot_restore'):
        require(tests.get(key)=='passed','Missing test: '+key)
    require(tests.get('transition_lifecycle')=='passed' or (lifecycle_test and tests.get('transition_lifecycle')=='isolated-test-in-progress'),'Missing transition lifecycle test')
    require(tests.get('systemd_timer_execution')=='passed in pinned isolated namespaces','Missing independent timer test')
    require(tests.get('production_activation') is False,'Expected isolated preparation receipt')
    require(len(tests.get('packet_cases',[]))>=30,'Incomplete packet matrix')
    require(set(candidate['baseline'])=={'fingerprint','rules_fingerprint','forwarding','boot_enabled'},'Missing baseline')
    return policy


def isolated_context():
    p=Path('/sandbox-context.json')
    context=json.loads(p.read_text())
    for name in ('net','mnt'):
        require(os.stat('/proc/self/ns/'+name).st_ino!=os.stat('/proc/1/ns/'+name).st_ino,'Sandbox cannot use production namespaces')
    require(not Path('/run/systemd/private').exists(),'Host systemd bus exposed inside sandbox')
    return context


def arm(identifier,sandbox):
    if sandbox:
        context=isolated_context();context['token']=uuid.uuid4().hex
        context['snapshot']=identifier;context['delay_seconds']=context.get('test_timer_seconds',8)
        Path('/timer-token').write_text(context['token'])
        atomic(Path('/timer-request.json'),json.dumps(context))
        deadline=time.monotonic()+10
        while not Path('/timer-armed-'+context['token']).exists():
            require(time.monotonic()<deadline,'Independent sandbox timer was not armed')
            time.sleep(.05)
        return time.monotonic()+context['delay_seconds']
    timer='phoenix-firewall-rollback@'+identifier+'.timer'
    run('systemctl','daemon-reload')
    deadline=time.monotonic()+900
    run('systemctl','enable','--now',timer)
    require(run('systemctl','is-active',timer).stdout.strip()=='active','Rollback timer is not active')
    require(run('systemctl','is-enabled',timer).stdout.strip()=='enabled','Rollback timer does not survive reboot')
    return deadline


def active_status(identifier):
    require(re.fullmatch(r'[0-9a-f]{32}',identifier) is not None,'Invalid snapshot ID')
    directory=BACKUPS/identifier
    state=json.loads((directory/'attempt.json').read_text())
    require(not (directory/'ROLLED_BACK').exists(),'Attempt already rolled back; do not commit it')
    require(state['boot_id']==Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'Host rebooted during rollout')
    require(run('ufw','status').stdout.startswith('Status: active'),'UFW is not active')
    require(run('systemctl','is-enabled','ufw').stdout.strip()=='enabled','UFW boot policy not enabled')
    require(file_hash()==state['applied_file_hash'] and rules_hash()==state['applied_rules_hash'],'Applied policy drifted')
    return state,directory


def activate(candidate_path,maintenance,console,sandbox=False):
    require(maintenance and console,'Maintenance-window and console confirmation are required')
    candidate=json.loads(candidate_path.read_text())
    policy=validate_candidate(candidate, lifecycle_test=sandbox)
    require(candidate_path.resolve().parent==BASE and candidate_path.stat().st_uid==0 and not candidate_path.stat().st_mode & 0o022,
            'Activation requires a root-owned staged candidate under /var/lib/phoenix-firewall')
    host=isolated_context()['host'] if sandbox else socket.gethostname().split('.')[0]
    require(host==policy['host'],'Candidate belongs to another host')
    import collect_current
    actual=collect_current.collect(policy)
    for key,value in candidate['baseline'].items():require(actual[key]==value,'Live baseline changed: '+key)
    for p in BACKUPS.glob('*/state.json'):
        require((p.parent/'COMMITTED').exists() or (p.parent/'ROLLED_BACK').exists(),'An uncommitted attempt already exists')
    BASE.mkdir(mode=0o700,parents=True,exist_ok=True)
    identifier=uuid.uuid4().hex;directory=BACKUPS/identifier
    recovery.capture(directory,policy['is_nuc'],policy['private_network'],policy['uplink_interface'])
    try:
        deadline=arm(identifier,sandbox)
        for name,text in candidate['files'].items():atomic(Path('/etc/ufw')/name,text,0o640)
        atomic(Path('/etc/default/ufw'),candidate['defaults'],0o644)
        run('systemctl','--no-reload','enable','ufw')
        run('ufw','--force','enable')
        require(run('ufw','status').stdout.startswith('Status: active'),'UFW activation failed')
        state={'id':identifier,'host':host,'candidate_digest':current.digest(candidate),
               'profile_digest':current.digest(current.load_inputs()),'deadline_monotonic':deadline,
               'boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
               'applied_file_hash':file_hash(),'applied_rules_hash':rules_hash(),'committed':False,
               'source_sha256':current.source_manifest()}
        atomic(directory/'attempt.json',json.dumps(state));atomic(BASE/'current.json',json.dumps(state))
        return state
    except BaseException:
        recovery.rollback(directory)
        raise


def commit(identifier,sandbox=False):
    directory=BACKUPS/identifier
    with (directory/'recovery.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        state,directory=active_status(identifier)
        require(not (directory/'COMMITTED').exists(),'Already committed')
        require(time.monotonic()<state['deadline_monotonic']-2,'Too close to rollback deadline; do not race recovery')
        if sandbox:isolated_context()
        else:
            require(run('systemctl','is-active','phoenix-firewall-rollback@'+identifier+'.timer').stdout.strip()=='active','Recovery timer is no longer armed')
        receipt=json.loads((directory/'acceptance.json').read_text())
        require(receipt.get('id')==identifier and receipt.get('candidate_digest')==state['candidate_digest'],'Acceptance receipt belongs to another attempt')
        require(time.time()-receipt.get('checked_at',0)<300,'Acceptance receipt is stale')
        require(all(receipt.get('checks',{}).get(k) is True for k in REQUIRED_CHECKS),'Required acceptance checks have not passed')
        atomic(directory/'COMMITTED','Verified firewall rollout\n')
        state['committed']=True;atomic(BASE/'current.json',json.dumps(state))
    if not sandbox:run('systemctl','disable','--now','phoenix-firewall-rollback@'+identifier+'.timer')
    return state


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=('validate','status','activate','commit'))
    p.add_argument('--candidate',type=Path,default=BASE/'candidate.json')
    p.add_argument('--id');p.add_argument('--maintenance-confirmed',action='store_true')
    p.add_argument('--console-confirmed',action='store_true');p.add_argument('--sandbox',action='store_true')
    a=p.parse_args()
    if a.action=='validate':
        print(json.dumps({'policy':validate_candidate(json.loads(a.candidate.read_text())), 'bundle_sources':current.bundle_sources()}));return
    require(os.geteuid()==0,'Root is required')
    if a.sandbox:isolated_context()
    if a.action=='status':
        import preflight
        print(json.dumps(preflight.status()));return
    Path('/run/lock').mkdir(exist_ok=True)
    with Path('/run/lock/phoenix-firewall-transition.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if a.action=='activate':result=activate(a.candidate,a.maintenance_confirmed,a.console_confirmed,a.sandbox)
        else:
            require(a.id and re.fullmatch(r'[0-9a-f]{32}',a.id),'A valid attempt ID is required')
            result=commit(a.id,a.sandbox)
        print(json.dumps(result))


if __name__=='__main__':main()
