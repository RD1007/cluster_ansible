#!/usr/bin/env python3
"""Build private local sandboxes and optionally publish a finished shared SIF."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import PurePosixPath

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


def container_temp_binds(work):
    """Keep the enclosing build private while allowing mapped container users in tmp."""
    private_directory(work, os.getuid())
    arguments = []
    for name, destination in [('container-tmp', '/tmp'), ('container-var-tmp', '/var/tmp')]:
        path = work / name
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            pass
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
            raise ValueError(f'Unsafe container temporary directory: {path}')
        path.chmod(0o1777)
        arguments += ['--bind', f'{path}:{destination}']
    return arguments


def parse_binds(specifications):
    bindings = []
    for specification in specifications:
        for value in specification.split(','):
            fields = value.split(':')
            if len(fields) > 3 or not fields[0]:
                raise ValueError('Use --bind SOURCE[:/DESTINATION[:ro|rw]].')
            source = Path(fields[0]).expanduser().resolve(strict=True)
            if not (source.is_dir() or source.is_file()) or not os.access(source, os.R_OK):
                raise ValueError(f'Bind source is not a readable file or directory: {source}')
            destination = fields[1] if len(fields) > 1 else str(source)
            path = PurePosixPath(destination)
            if not path.is_absolute() or '..' in path.parts or path == PurePosixPath('/'):
                raise ValueError('The container bind destination must be an absolute path without .. components.')
            # The helper owns temporary storage; do not mask it or kernel mounts.
            if any(path == PurePosixPath(v) or PurePosixPath(v) in path.parents
                   for v in ['/tmp', '/var/tmp', '/proc', '/sys', '/dev']):
                raise ValueError(f'Reserved bind destination: {destination}; use /work, /data, /mnt or /opt instead.')
            mode = fields[2] if len(fields) > 2 else 'rw'
            if mode not in ['ro', 'rw']:
                raise ValueError('The bind mode must be ro or rw.')
            if any(item[1] == str(path) for item in bindings):
                raise ValueError(f'Duplicate bind destination: {path}')
            bindings.append((source, str(path), mode))
    return bindings


def prepare_mountpoints(sandbox, bindings):
    for source, destination, _ in bindings:
        target = sandbox / destination.lstrip('/')
        resolved = target.resolve()
        if not resolved.is_relative_to(sandbox):
            raise ValueError(f'Bind destination escapes the sandbox through a symlink: {destination}')
        if source.is_dir():
            resolved.mkdir(mode=0o755, parents=True, exist_ok=True)
            if not resolved.is_dir():
                raise ValueError(f'Directory bind requires a directory destination: {destination}')
        else:
            resolved.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            try:
                with resolved.open('xb'):
                    pass
            except FileExistsError:
                if not resolved.is_file():
                    raise ValueError(f'File bind requires a file destination: {destination}')


def bind_arguments(bindings):
    return [part for source, destination, mode in bindings
            for part in ['--bind', f'{source}:{destination}:{mode}']]


def definition_with_mountpoints(definition, work, bindings):
    """Prepare mounts before %post, when --writable prevents automatic creation."""
    if not bindings:
        return definition
    lines = definition.read_text().splitlines(keepends=True)
    if sum(bool(re.match(r'^\s*Bootstrap\s*:', line, re.I)) for line in lines) != 1:
        raise ValueError('For multi-stage definitions, create mount points explicitly or build first and add binds with --shell.')
    setup = [i for i, line in enumerate(lines) if re.match(r'^%setup(?:\s|$)', line)]
    if len(setup) > 1:
        raise ValueError('Multiple %setup sections require explicit mount-point preparation.')
    code = (
        'import json,runpy,sys; from pathlib import Path; '
        'root=Path(sys.argv[1]).resolve(strict=True); '
        'work=Path(sys.argv[2]).resolve(strict=True); '
        'assert root != work and root.is_relative_to(work), "Unexpected build root"; '
        f'm=runpy.run_path({str(Path(__file__).resolve())!r}); '
        'm["prepare_mountpoints"](root, [(Path(s),d,o) for s,d,o in json.loads(sys.argv[3])])'
    )
    encoded = json.dumps([(str(source), target, mode) for source, target, mode in bindings])
    snippet = ('    ' + shlex.join([sys.executable, '-c', code])
               + ' "$APPTAINER_ROOTFS" ' + shlex.join([str(work), encoded]) + ' || exit 1\n')
    if setup:
        index = setup[0]
        if lines[index].strip() not in ['%setup', '%setup -c /bin/sh', '%setup -c /bin/bash']:
            raise ValueError('Custom non-shell %setup interpreters require explicit mount-point preparation.')
        lines.insert(index + 1, snippet)
    else:
        index = next((i for i, line in enumerate(lines) if line.startswith('%')), len(lines))
        lines[index:index] = ['\n%setup\n', snippet, '\n']
    prepared = work / 'bind-ready.def'
    prepared.write_text(''.join(lines))
    prepared.chmod(0o600)
    return prepared


def shell(sandbox, paths, env, bindings=(), prepare_only=False):
    sandbox = Path(sandbox).resolve(strict=True)
    if sandbox.parent.parent != paths['builds'] or not sandbox.is_dir():
        raise ValueError('Use the local sandbox path printed by this helper.')
    binds = container_temp_binds(sandbox.parent)
    prepare_mountpoints(sandbox, bindings)
    command = ['apptainer', 'shell', '--fakeroot', '--writable', *binds,
               *bind_arguments(bindings), str(sandbox)]
    if prepare_only:
        print(shlex.join(command))
    else:
        subprocess.run(command, env=env, check=True)


def build(definition, output, sandbox_only, paths, env, bindings=()):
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
    definition = definition_with_mountpoints(definition, work, bindings)
    sandbox = work / 'sandbox'
    temporary = work / 'tmp'
    temporary.mkdir(mode=0o700)
    env = dict(env, APPTAINER_TMPDIR=str(temporary))
    binds = container_temp_binds(work)
    print(f'Local sandbox: {sandbox}', flush=True)
    print('Build directories are retained; remove them when no longer needed.', flush=True)
    # Keep the caller's cwd: relative %files sources must resolve as before.
    subprocess.run(['apptainer', 'build', '--fakeroot', *binds, *bind_arguments(bindings), '--sandbox', str(sandbox),
                    str(definition)], env=env, check=True)
    if destination is not None:
        # Construct a single SIF on local disk, then copy as the real user to NFS.
        image = work / 'image.sif'
        subprocess.run(['apptainer', 'build', '--fakeroot', *binds, str(image), str(sandbox)],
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
    else:
        print(f'Open sandbox: apptainer-build-local --shell {shlex.quote(str(sandbox))}', flush=True)
    return sandbox


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--print-env', action='store_true', help='Print shell exports for local temp/cache.')
    parser.add_argument('--sandbox-only', action='store_true', help='Keep a local writable sandbox without publishing a SIF.')
    parser.add_argument('--shell', metavar='SANDBOX', help='Open a local fakeroot sandbox with package-manager-safe temporary directories.')
    parser.add_argument('--prepare-bind', metavar='SANDBOX', help='Create local sandbox mount points and print a native Apptainer shell command.')
    parser.add_argument('-B', '--bind', action='append', default=[], metavar='SOURCE[:DEST[:ro|rw]]',
                        help='Additional bind mounts; repeat for multiple directories or files.')
    parser.add_argument('definition', nargs='?')
    parser.add_argument('output', nargs='?')
    args = parser.parse_args()
    try:
        paths, env = environment(json.loads(Path(CONFIG).read_text()))
        bindings = parse_binds(args.bind)
        if args.shell or args.prepare_bind:
            if args.definition or args.output or args.sandbox_only or args.print_env:
                parser.error('--shell/--prepare-bind takes a sandbox path and optional --bind arguments')
            if args.shell and args.prepare_bind:
                parser.error('Choose --shell or --prepare-bind')
            shell(args.shell or args.prepare_bind, paths, env, bindings,
                  prepare_only=bool(args.prepare_bind))
            return 0
        if args.print_env:
            for key in ['APPTAINER_TMPDIR', 'APPTAINER_CACHEDIR']:
                print(f'export {key}={shlex.quote(env[key])}')
            return 0
        if not args.definition:
            parser.error('a definition file is required')
        build(args.definition, args.output, args.sandbox_only, paths, env, bindings)
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'apptainer-build-local: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
