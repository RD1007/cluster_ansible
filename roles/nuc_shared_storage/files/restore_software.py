#!/usr/bin/env python3
"""Publish an exact verified Slurm recovery copy without rebuilding or activation."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile


def verify(root, manifest):
    assert root.is_dir() and not root.is_symlink(), 'Recovery root is not a real directory'
    seen = set()
    for path in root.rglob('*'):
        if path.is_dir() and not path.is_symlink():
            continue
        relative = str(path.relative_to(root))
        seen.add(relative)
        expected = manifest[relative]
        if 'link' in expected:
            assert path.is_symlink() and os.readlink(path) == expected['link'], 'Recovery symlink mismatch: ' + relative
        else:
            assert not path.is_symlink() and path.is_file(), 'Recovery file type mismatch'
            assert hashlib.sha256(path.read_bytes()).hexdigest() == expected['sha256'], 'Recovery checksum mismatch: ' + relative
    assert seen == set(manifest), 'Incomplete Slurm recovery tree'


def main():
    source, target, manifest_file = map(Path, sys.argv[1:])
    manifest = json.loads(manifest_file.read_text())
    verify(source, manifest)
    if target.exists():
        verify(target, manifest)
        print(json.dumps({'changed': False, 'target': str(target), 'files': len(manifest)}))
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    ready = Path(tempfile.mkdtemp(prefix='.slurm-recovery-', dir=target.parent))
    shutil.copytree(source, ready, dirs_exist_ok=True, symlinks=True)
    verify(ready, manifest)
    for path in [ready, *ready.rglob('*')]:
        if not path.is_symlink():
            path.chmod(0o755 if path.is_dir() or path.stat().st_mode & 0o111 else 0o644)
    ready.rename(target)
    print(json.dumps({'changed': True, 'target': str(target), 'files': len(manifest)}))


if __name__ == '__main__':
    main()
