#!/usr/bin/env python3
"""Read-only workload and deployment status; never drain nodes or cancel work."""
import json
import os
from pathlib import Path
import socket
import subprocess


def command(*args):
    r=subprocess.run(args,text=True,capture_output=True,timeout=15)
    return {'rc':r.returncode,'stdout':r.stdout.strip(),'stderr':r.stderr.strip()}


def status():
    import current
    topology,_=current.load_inputs()
    host=socket.gethostname().split('.')[0]
    prefix='/utilities/slurm/'+topology['slurm']['version']+'/bin/'
    processes=[]
    selected={'srun','mpirun','prterun','prted','orted','xhpl','apptainer','python','python3',
              'make','ninja','cmake','gcc','g++','cc1','cc1plus','gfortran','nvcc'}
    for line in command('ps','-eo','uid=,pid=,comm=')['stdout'].splitlines():
        fields=line.split()
        if len(fields)!=3:continue
        uid,pid,comm=int(fields[0]),int(fields[1]),fields[2]
        if pid!=os.getpid() and 1000<=uid<60000 and comm in selected:
            processes.append({'uid':uid,'pid':pid,'command':comm})
    pending=[]
    backups=Path('/var/backups/phoenix-firewall')
    for p in backups.glob('*/state.json'):
        if not (p.parent/'COMMITTED').exists() and not (p.parent/'ROLLED_BACK').exists():
            pending.append(p.parent.name)
    active=Path('/var/lib/phoenix-firewall/current.json')
    result={'host':host,'ufw':command('ufw','status'),'boot':command('systemctl','is-enabled','ufw'),
            'workload_processes':processes,'pending':pending,
            'current':json.loads(active.read_text()) if active.exists() else None}
    if host==topology['controller']['name']:
        result['jobs']=command(prefix+'squeue','-a','-h','-o','%i %u %T %N %j')
        result['controller']=command(prefix+'scontrol','ping')
    else:
        result['gpu_processes']=command('nvidia-smi','--query-compute-apps=pid,process_name','--format=csv,noheader')
    return result


if __name__=='__main__':print(json.dumps(status()))
