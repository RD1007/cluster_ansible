#!/usr/bin/env python3
"""Build qualified CPU libfabric and CUDA/OFI OpenMPI as an ordinary Slurm user."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request


def main():
    profile_path = Path(sys.argv[1])
    profile = json.loads(profile_path.read_text())
    root = profile_path.parent
    assert os.geteuid() != 0, 'Builds must run as the allocated ordinary user'
    assert os.environ.get('SLURM_JOB_ID'), 'A scheduler allocation is required'
    cores = min(int(os.environ.get('SLURM_CPUS_PER_TASK', '4')), 8)
    env = dict(os.environ)
    gcc = profile['gcc_prefix'] + '/bin/'
    env.update(CC=gcc+'gcc', CXX=gcc+'g++', FC=gcc+'gfortran',
               PATH=gcc + ':' + profile['slurm_prefix']+'/bin:/usr/local/cuda-13.3/bin:/usr/sbin:/usr/bin:/sbin:/bin')
    env['CPPFLAGS'] = '-I' + profile['slurm_prefix'] + '/include'
    env['LDFLAGS'] = profile['ldflags'] + ' -L' + profile['slurm_prefix'] + '/lib'
    log = root/'build.log'

    def run(args, cwd, extra=None):
        with log.open('a') as stream:
            stream.write('\n$ '+shlex.join(args)+'\n'); stream.flush()
            subprocess.run(args, cwd=cwd, env=dict(env, **(extra or {})), stdout=stream,
                           stderr=subprocess.STDOUT, check=True)

    def status(phase):
        (root/'status.json').write_text(json.dumps({'phase':phase,'job':os.environ['SLURM_JOB_ID'],
                                                   'utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())})+'\n')
        print(phase, flush=True)

    status('preflight')
    for name in ['gcc','g++','gfortran']:
        assert subprocess.check_output([gcc+name,'-dumpfullversion'],text=True).strip()==profile['gcc_version']
    local = Path('/var/tmp') / ('phoenix-toolchain-' + os.environ['SLURM_JOB_ID'])
    local.mkdir(mode=0o700)
    dest = root/'dest'; dest.mkdir()
    source = Path(profile['fabric_source'])
    fabric = local/'libfabric'
    shutil.copytree(source, fabric, ignore=shutil.ignore_patterns('Makefile','config.status','config.log',
                    'config.cache','config.h','libtool','stamp-h1','.deps','.libs','*.o','*.lo','*.la','autom4te.cache'))
    status('configuring-cpu-libfabric')
    run(['./configure','--prefix='+profile['fabric_prefix'],*profile['fabric_configure_args']],fabric)
    status('building-cpu-libfabric')
    run(['make','-j'+str(cores)],fabric)
    run(['make','install','DESTDIR='+str(dest)],fabric)
    cpu = dest/profile['fabric_prefix'].lstrip('/')
    output = subprocess.check_output([str(cpu/'bin/fi_info'),'-l'],text=True,
                                    env=dict(env,LD_LIBRARY_PATH=str(cpu/'lib')),timeout=15)
    assert any(line.strip().startswith('opx:') for line in output.splitlines()), 'OPX missing from CPU build'
    (root/'cpu-provider-list.txt').write_text(output)
    status('downloading-openmpi')
    archive = local/'openmpi.tar.bz2'
    with urllib.request.urlopen(profile['mpi_url'],timeout=90) as incoming, archive.open('wb') as out:
        shutil.copyfileobj(incoming,out)
    assert hashlib.sha256(archive.read_bytes()).hexdigest()==profile['mpi_sha256'], 'OpenMPI source checksum mismatch'
    with tarfile.open(archive) as tar:
        tar.extractall(local,filter='data')
    mpi = local/('openmpi-'+profile['mpi_version'])
    status('configuring-cuda-ofi-openmpi')
    run(['./configure','--prefix='+profile['mpi_prefix'],'--with-slurm','--with-pmix=external',
         *profile['mpi_transport_args']],mpi)
    status('building-openmpi')
    run(['make','-j'+str(cores)],mpi)
    run(['make','install','DESTDIR='+str(dest)],mpi)
    ready = dest/profile['mpi_prefix'].lstrip('/')
    test_env = dict(env,OPAL_PREFIX=str(ready),LD_LIBRARY_PATH=str(ready/'lib')+':/usr/lib/x86_64-linux-gnu/pmix2/lib')
    text = subprocess.check_output([str(ready/'bin/ompi_info'),'--parsable','--all'],text=True,env=test_env,timeout=30)
    assert 'mca:mtl:ofi:version:' in text, 'OFI component missing'
    assert 'mca:accelerator:cuda:version:' in text, 'CUDA accelerator component missing'
    (root/'openmpi-components.txt').write_text('\n'.join(line for line in text.splitlines()
        if line.startswith(('mca:mtl:ofi:version:','mca:accelerator:cuda:version:','config:cli:')))+'\n')
    manifest = {}
    for prefix in [profile['fabric_prefix'], profile['mpi_prefix']]:
        tree = dest/prefix.lstrip('/')
        manifest[prefix] = {}
        for p in tree.rglob('*'):
            if p.is_symlink(): manifest[prefix][str(p.relative_to(tree))]={'link':os.readlink(p)}
            elif p.is_file():manifest[prefix][str(p.relative_to(tree))]={'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
    (root/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (root/'READY.json').write_text(json.dumps({'profile':profile,'job':os.environ['SLURM_JOB_ID'],
        'compiler':profile['gcc_version'],'fabric_configure_sha256':hashlib.sha256((source/'configure').read_bytes()).hexdigest()},indent=2)+'\n')
    status('ready-for-verified-publication')


if __name__=='__main__':
    main()
