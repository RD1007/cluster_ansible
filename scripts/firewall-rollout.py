#!/usr/bin/env python3
"""Apply tested UFW candidates one at a time; verify real paths before committing."""
import argparse
import ipaddress
import json
from pathlib import Path
import shlex
import socket
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
TOPOLOGY=json.loads((ROOT/'vars/competition-cluster.json').read_text())
HOSTS={v['name']:v for v in [TOPOLOGY['controller'],*TOPOLOGY['nodes']]}
ORDER=sorted((n['name'] for n in TOPOLOGY['nodes']), key=lambda name:(name=='cxl05',name))+[TOPOLOGY['controller']['name']]


def run(argv,timeout=120,**kwargs):
    r=subprocess.run(argv,text=True,capture_output=True,timeout=timeout,**kwargs)
    if r.returncode:raise RuntimeError(shlex.join(argv[:4])+': '+r.stdout[-2500:]+r.stderr[-2500:])
    return r.stdout


def remote(host,argv,stdin=None,timeout=60):
    record=HOSTS[host]
    if host==TOPOLOGY['controller']['name']:
        command=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','-o','ControlMaster=no','-o','ControlPath=none',
                 '-o','HostKeyAlias='+record['host_key_alias'],'gatech@'+record['address']]
    else:
        command=['python3',str(ROOT/'scripts/ssh-via-nuc.py'),'-o','BatchMode=yes','-o','ConnectTimeout=5',
                 '-o','ControlMaster=no','-o','ControlPath=none','-o','HostKeyAlias='+host,'gatech@'+record['address']]
    return run(command+[shlex.join(['sudo.ws','-n',*argv])],input=stdin,timeout=timeout)


def ansible(playbook,extra):
    print('Ansible:',playbook,extra.get('firewall_target',''),flush=True)
    output=run(['ansible-playbook','-i',str(ROOT/'inventories/cn5000'),str(ROOT/'playbooks'/playbook),
                '--extra-vars',json.dumps(extra)],timeout=240,cwd=ROOT)
    print(output[-1800:],flush=True)


def tcp(host,allowed):
    address=HOSTS[host]['address']
    try:
        with socket.create_connection((address,22),timeout=1.2) as connection:
            source=connection.getsockname()[0]
            if not ipaddress.ip_address(source) in ipaddress.ip_network('10.0.0.0/16'):
                raise RuntimeError('Operator is not using the private network')
            if source in [v['address'] for v in HOSTS.values()]:
                raise RuntimeError('Negative private-boundary test requires an untrusted team laptop, not a compute/NUC source')
        if not allowed:raise RuntimeError('Direct laptop SSH still reaches '+host)
    except TimeoutError:
        if allowed:raise


NETWORK_CHECK=r'''
import json,socket,struct,urllib.request,subprocess,pathlib
result={}
for transport in ('udp','tcp'):
 for name in (__LOCAL_NAME__,'archive.ubuntu.com'):
  identifier=29345
  q=struct.pack('!HHHHHH',identifier,256,1,0,0,0)+b''.join(bytes([len(v)])+v.encode() for v in name.split('.'))+b'\0'+struct.pack('!HH',1,1)
  s=socket.socket(socket.AF_INET,socket.SOCK_STREAM if transport=='tcp' else socket.SOCK_DGRAM);s.settimeout(4)
  if transport=='tcp':
   s.connect(('10.0.0.1',53));s.sendall(struct.pack('!H',len(q))+q);size=s.recv(2);assert len(size)==2
   length=struct.unpack('!H',size)[0];answer=b''
   while len(answer)<length:
    piece=s.recv(length-len(answer));assert piece;answer+=piece
  else:s.sendto(q,('10.0.0.1',53));answer=s.recvfrom(4096)[0]
  ident,flags,questions,answers,_,_=struct.unpack('!HHHHHH',answer[:12]);assert ident==identifier and not flags&15 and answers>0
  if name==__LOCAL_NAME__:assert socket.inet_aton(__LOCAL_ADDRESS__) in answer
  s.close()
result['dns']=True
import http.client,ssl,urllib.parse
for url in ('http://archive.ubuntu.com/ubuntu/dists/resolute/Release','https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2604/x86_64/InRelease'):
 parsed=urllib.parse.urlsplit(url);port=443 if parsed.scheme=='https' else 80;passed=False;last=''
 addresses=list(dict.fromkeys(v[4][0] for v in socket.getaddrinfo(parsed.hostname,port,socket.AF_INET,socket.SOCK_STREAM)))
 for address in addresses[:3]:
  try:
   wire=socket.create_connection((address,port),timeout=3)
   if parsed.scheme=='https':wire=ssl.create_default_context().wrap_socket(wire,server_hostname=parsed.hostname)
   connection=http.client.HTTPConnection(parsed.hostname,port,timeout=3);connection.sock=wire
   connection.request('HEAD',parsed.path,headers={'Host':parsed.hostname,'Connection':'close'})
   response=connection.getresponse();assert response.status==200,response.status
   connection.close();passed=True;break
  except Exception as error:last=str(error)
 assert passed,(url,last)
result['internet']=True
for path in ('/shared/home','/projects','/utilities'):
 r=subprocess.run(['findmnt','-rn','-M',path,'-o','TARGET'],stdout=subprocess.DEVNULL);assert r.returncode==0,path
result['storage']=True
print(json.dumps(result))
'''.replace('__LOCAL_NAME__',repr(TOPOLOGY['nodes'][0]['name'])).replace('__LOCAL_ADDRESS__',repr(TOPOLOGY['nodes'][0]['address']))
STORAGE_JOB=r'''import os,tempfile,socket
for root in (os.path.expanduser('~'),'/projects/phoenix'):
 fd,path=tempfile.mkstemp(prefix='.firewall-check-',dir=root)
 try:
  os.write(fd,b'firewall-storage-check');os.lseek(fd,0,0);assert os.read(fd,64)==b'firewall-storage-check'
 finally:os.close(fd);os.unlink(path)
print('FIREWALL_STORAGE_OK '+socket.gethostname())'''


def job_checks():
    nuc=TOPOLOGY['controller']['name'];prefix='/utilities/slurm/'+TOPOLOGY['slurm']['version']+'/bin/'
    common=[prefix+'srun','--immediate=10','--account=phoenix','--partition=compute','--nodes=3',
            '--ntasks=3','--ntasks-per-node=1','--cpus-per-task=1','--mem=2G','--time=00:02:00']
    storage=remote(nuc,['runuser','-u','rdillon9','--',*common,'python3','-c',STORAGE_JOB],timeout=100)
    for node in TOPOLOGY['nodes']:
        if 'FIREWALL_STORAGE_OK '+node['name'] not in storage:raise RuntimeError('Missing storage/job result: '+node['name'])
    mpi=remote(nuc,['runuser','-u','rdillon9','--',*common,'--mpi=pmix','/opt/phoenix-firewall/mpi-smoke'],timeout=100)
    for node in TOPOLOGY['nodes']:
        if 'FIREWALL_MPI_OK '+node['name'] not in mpi:raise RuntimeError('Missing MPI result: '+node['name'])
    return {'storage_output':storage,'mpi_output':mpi}


def verify(host):
    checks={}
    # This is a new SSH connection through the real NUC, not an existing channel.
    output=remote(host,['hostname']).strip()
    if output.split('.')[0]!=host:raise RuntimeError('Fresh administrator SSH reached the wrong host')
    checks['fresh_admin_ssh']=True
    tcp(host,allowed=host==TOPOLOGY['controller']['name']);checks['private_boundary']=True
    for node in ([host] if host!=TOPOLOGY['controller']['name'] else HOSTS):
        values=json.loads(remote(node,['python3','-c',NETWORK_CHECK],timeout=35))
        if not all(values.values()):raise RuntimeError('Network/storage verification failed: '+node)
    checks.update(dns=True,internet=True,storage=True)
    validator=(ROOT/'roles/nuc_monitoring/files/booth/validate.py').read_text()
    report=json.loads(remote(TOPOLOGY['controller']['name'],['python3','-c',validator],timeout=30))
    checks['monitoring']=report['healthy_targets']==10
    jobs=job_checks();checks.update(slurm_smoke=True,mpi_smoke=True)
    return checks,{'monitoring':report,'jobs':jobs}


COMMIT=r'''
import sys,json,re,pathlib,subprocess,os
r=json.load(sys.stdin);assert re.fullmatch('[0-9a-f]{32}',r['id'])
p=pathlib.Path('/var/backups/phoenix-firewall')/r['id']/'acceptance.json'
with p.open('w') as f:json.dump(r,f);f.flush();os.fsync(f.fileno())
p.chmod(0o600)
subprocess.run(['python3','/opt/phoenix-firewall/transition.py','commit','--id',r['id']],check=True)
'''


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--review-dir',type=Path,required=True);p.add_argument('--apply',action='store_true')
    p.add_argument('--allow-busy',action='store_true',help='Explicit operator authorization to proceed around existing work')
    p.add_argument('--skip-stage',action='store_true')
    a=p.parse_args();directory=a.review_dir.resolve()
    if not a.apply:
        print('Preview only. Order:',', '.join(ORDER));return
    if not a.skip_stage:ansible('cluster_firewall_stage.yml',{'firewall_review_dir':str(directory)})
    for host in ORDER:
        before=json.loads(remote(host,['python3','/opt/phoenix-firewall/preflight.py']))
        if before.get('current') and before['current'].get('committed') and before['ufw']['stdout'].startswith('Status: active'):
            print(host+': already committed; preserving it',flush=True);continue
        tcp(host,True)
        print(host+': starting protected activation',flush=True)
        state=None
        try:
            ansible('cluster_firewall_activate.yml',{'firewall_activate':True,'firewall_maintenance_confirmed':True,
                    'firewall_console_confirmed':True,'firewall_target':host,'firewall_allow_busy':a.allow_busy})
            state=json.loads(remote(host,['python3','-c',"from pathlib import Path;print(Path('/var/lib/phoenix-firewall/current.json').read_text())"]))
            checks,evidence=verify(host)
            receipt={'id':state['id'],'candidate_digest':state['candidate_digest'],'checked_at':time.time(),'checks':checks}
            remote(host,['python3','-c',COMMIT],stdin=json.dumps(receipt),timeout=30)
            (directory/(host+'-live-acceptance.json')).write_text(json.dumps({'receipt':receipt,'evidence':evidence},indent=2))
            print(host+': VERIFIED AND COMMITTED',flush=True)
        except BaseException:
            if state:
                try:
                    remote(host,['python3','/var/backups/phoenix-firewall/'+state['id']+'/recovery.py','rollback',
                                 '/var/backups/phoenix-firewall/'+state['id']],timeout=45)
                    print(host+': restored prior inactive firewall',flush=True)
                except Exception:print(host+': independent rollback remains armed; use the confirmed console if needed',flush=True)
            raise
    print('All four hosts verified and committed. No reboot performed.',flush=True)


if __name__=='__main__':
    try:main()
    except Exception as error:print('ROLLOUT STOPPED:',error,file=sys.stderr);sys.exit(1)
