#!/usr/bin/env python3
"""Stage checksum-pinned upstream exporter binaries on the Ansible controller."""
import argparse
import hashlib
from pathlib import Path
import tarfile
import urllib.request

ASSETS = {
    'gpu': ('https://github.com/utkuozdemir/nvidia_gpu_exporter/releases/download/v1.17.0/nvidia_gpu_exporter-nvml_1.17.0_linux_x86_64.tar.gz',
            'c83c8b7dbadacb1e38f1b24a6efee3a11c2503aa268c223421b30029f9d47024'),

}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    args = parser.parse_args()
    out = args.directory.resolve()
    out.mkdir(parents=True, exist_ok=True)
    for kind, (url, expected) in ASSETS.items():
        path = out / url.rsplit('/', 1)[-1]
        if not path.exists():
            with urllib.request.urlopen(url, timeout=60) as source:
                data = source.read()
            if hashlib.sha256(data).hexdigest() != expected:
                raise RuntimeError('Downloaded artifact checksum differs: ' + kind)
            path.write_bytes(data)
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise RuntimeError('Cached artifact checksum differs: ' + kind)
        if kind == 'gpu':
            with tarfile.open(path, 'r:gz') as tar:
                for entry in tar:
                    if entry.isfile() and Path(entry.name).name in {'nvidia_gpu_exporter', 'LICENSE'}:
                        dest = out / ('nvidia_gpu_exporter' if Path(entry.name).name == 'nvidia_gpu_exporter' else 'GPU-LICENSE')
                        data = tar.extractfile(entry).read()
                        if not dest.exists() or dest.read_bytes() != data:
                            dest.write_bytes(data)
    for name in ('nvidia_gpu_exporter',):
        path = out / name
        data = path.read_bytes()
        if data[:6] != b'\x7fELF\x02\x01' or int.from_bytes(data[18:20], 'little') != 62:
            raise RuntimeError('Expected a Linux amd64 ELF binary: ' + name)
        path.chmod(0o755)
        print(name, hashlib.sha256(data).hexdigest())


if __name__ == '__main__':
    main()
