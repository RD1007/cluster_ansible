#!/usr/bin/env python3
"""Publish only staged, checksummed toolchain files; refuse conflicting live installations."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sys
import tempfile


def verify(tree, manifest):
    assert tree.is_dir() and not tree.is_symlink()
    found=set()
    for path in tree.rglob('*'):
        if path.is_dir() and not path.is_symlink():continue
        rel=str(path.relative_to(tree));found.add(rel)
        expected=manifest[rel]
        if 'link' in expected:
            assert path.is_symlink() and os.readlink(path)==expected['link']
            assert path.resolve().is_relative_to(tree.resolve()), 'Symlink leaves the component'
        else:
            assert path.is_file() and not path.is_symlink()
            assert hashlib.sha256(path.read_bytes()).hexdigest()==expected['sha256'], 'Artifact checksum differs: '+rel
    assert found==set(manifest), 'Incomplete component'


def main():
    stage=Path(sys.argv[1]);expected=json.loads(sys.argv[2])
    assert stage.resolve()==stage and stage.is_relative_to('/srv/phoenix/projects/phoenix/.software-builds')
    ready=json.loads((stage/'READY.json').read_text());profile=ready['profile']
    assert profile['mpi_version']==expected['mpi_version'] and profile['mpi_sha256']==expected['mpi_sha256']
    assert profile['gcc_version']==expected['gcc_version']
    assert profile['mpi_prefix']=='/apps/openmpi/'+expected['mpi_version']
    assert profile['fabric_prefix']=='/apps/libfabric-nocuda'
    manifests=json.loads((stage/'manifest.json').read_text())
    published=[]
    for prefix in [profile['fabric_prefix'],profile['mpi_prefix']]:
        source=stage/'dest'/prefix.lstrip('/')
        manifest=manifests[prefix]
        verify(source,manifest)
        target=Path('/srv/phoenix/projects/apps')/prefix.removeprefix('/apps/')
        if target.exists():
            verify(target,manifest)
            published.append({'target':str(target),'changed':False})
            continue
        target.parent.mkdir(parents=True,exist_ok=True)
        temp=Path(tempfile.mkdtemp(prefix='.verified-toolchain-',dir=target.parent))
        shutil.copytree(source,temp,symlinks=True,dirs_exist_ok=True)
        verify(temp,manifest)
        for p in [temp,*temp.rglob('*')]:
            if not p.is_symlink():
                os.chown(p,0,20000)
                p.chmod(0o755 if p.is_dir() or p.stat().st_mode & 0o111 else 0o644)
        temp.rename(target)
        published.append({'target':str(target),'changed':True})
    receipt=Path('/opt/phoenix-storage/toolchain-publication.json')
    if not receipt.exists() or any(p['changed'] for p in published):
        receipt.write_text(json.dumps({'build':ready,'artifacts':published},indent=2)+'\n')
    print(json.dumps({'changed':any(p['changed'] for p in published),'published':published}))


if __name__=='__main__':main()
