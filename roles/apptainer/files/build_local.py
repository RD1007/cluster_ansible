#!/usr/bin/env python3
"""Build private local sandboxes and optionally publish a finished shared SIF."""
import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile

CONFIG = '/etc/apptainer/local-build.json'


def private_directory(path, uid):
    try:
        path.mkdir(mode=0o700)
    except FileExistsError:
        pass
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != uid:
        raise ValueError(f'Unsafe scratch directory: {path}')
    if stat.S_IMODE(info.st_mode) != 0o700:
        raise ValueError(f'Scratch directory must have mode 0700: {path}')
    return path


def environment(config):
    uid = os.getuid()
    if uid == 0:
        raise ValueError('Run as your personal account, without sudo.')
    root = Path(config['scratch_root'])
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0:
        raise ValueError('The scratch root must be an administrator-owned directory.')
    if stat.S_IMODE(info.st_mode) != 0o1777:
        raise ValueError('The scratch root must have mode 1777.')
    fstype = subprocess.check_output(
        ['findmnt', '-rn', '-T', str(root), '-o', 'FSTYPE'], text=True).strip()
    if fstype not in config['local_filesystems']:
        raise ValueError(f'Build scratch must be on a supported local disk, found {fstype}.')
    user = private_directory(root / f'uid-{uid}', uid)
    paths = {name: private_directory(user / name, uid) for name in ['tmp', 'cache', 'builds']}
    env = os.environ.copy()
    env.update(APPTAINER_TMPDIR=str(paths['tmp']), APPTAINER_CACHEDIR=str(paths['cache']))
    return paths, env


def build(definition, output, sandbox_only, paths, env):
    definition = Path(definition).resolve(strict=True)
    if not definition.is_file():
        raise ValueError('The definition must be a readable file.')
    destination = None
    if not sandbox_only:
        if not output:
            raise ValueError('Supply an output SIF path, or use --sandbox-only.')
        destination = Path(os.path.abspath(output))
        if os.path.lexists(destination):
            raise ValueError(f'Refusing to overwrite {destination}')
        if not destination.parent.is_dir():
            raise ValueError('The output directory must already exist.')
    elif output:
        raise ValueError('--sandbox-only does not take an output path.')
    work = Path(tempfile.mkdtemp(prefix='build-', dir=paths['builds']))
    sandbox = work / 'sandbox'
    temporary = work / 'tmp'
    temporary.mkdir(mode=0o700)
    env = dict(env, APPTAINER_TMPDIR=str(temporary))
    print(f'Local sandbox: {sandbox}', flush=True)
    print('Build directories are retained; remove them when no longer needed.', flush=True)
    # Keep the caller's cwd: relative %files sources must resolve as before.
    subprocess.run(['apptainer', 'build', '--fakeroot', '--sandbox', str(sandbox),
                    str(definition)], env=env, check=True)
    if destination is not None:
        # Construct a single SIF on local disk, then copy as the real user to NFS.
        image = work / 'image.sif'
        subprocess.run(['apptainer', 'build', '--fakeroot', str(image), str(sandbox)],
                       env=env, check=True)
        stage = Path(tempfile.mkdtemp(prefix='.apptainer-publish-', dir=destination.parent))
        try:
            staged_image = stage / 'image.sif'
            with image.open('rb') as source, staged_image.open('xb') as target:
                os.chmod(staged_image, 0o600)
                shutil.copyfileobj(source, target)
                target.flush()
                os.fsync(target.fileno())
            # Atomic publication with no overwrite, including a concurrent creator.
            os.link(staged_image, destination)
        finally:
            shutil.rmtree(stage)
        image.unlink()
        print(f'Published SIF: {destination}', flush=True)
    return sandbox


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--print-env', action='store_true', help='Print shell exports for local temp/cache.')
    parser.add_argument('--sandbox-only', action='store_true', help='Keep a local writable sandbox without publishing a SIF.')
    parser.add_argument('definition', nargs='?')
    parser.add_argument('output', nargs='?')
    args = parser.parse_args()
    try:
        paths, env = environment(json.loads(Path(CONFIG).read_text()))
        if args.print_env:
            for key in ['APPTAINER_TMPDIR', 'APPTAINER_CACHEDIR']:
                print(f'export {key}={shlex.quote(env[key])}')
            return 0
        if not args.definition:
            parser.error('a definition file is required')
        build(args.definition, args.output, args.sandbox_only, paths, env)
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'apptainer-build-local: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
