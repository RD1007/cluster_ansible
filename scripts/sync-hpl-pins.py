#!/usr/bin/env python3
"""Check or synchronize recipe defaults while keeping every HPL surface standalone."""
import argparse
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def recipe_updates():
    catalog = json.loads((ROOT / 'vars/hpl-software.json').read_text())
    runtime = json.loads((ROOT / 'vars/opa-runtime.json').read_text())
    cpu, native = catalog['cpu'], catalog['native_nvidia']
    cpu_fields = {'HPL_VERSION': cpu['version'], 'HPL_SHA256': cpu['sha256'],
                  'BLIS_TAG': cpu['blis_tag'], 'BLIS_COMMIT': cpu['blis_commit']}
    return {
        'hpl-ansible/group_vars/all.yml': {
            r'^blis_tag:.*$': 'blis_tag: ' + cpu['blis_tag'],
            r'^blis_commit:.*$': 'blis_commit: ' + cpu['blis_commit'] + '   # what blis_tag must point at',
            r'^hpl_version:.*$': 'hpl_version: ' + json.dumps(cpu['version']),
            r'^hpl_sha256:.*$': 'hpl_sha256: ' + cpu['sha256'],
            r'^gpu_image:.*$': 'gpu_image: ' + catalog['container']['ref'],
            r'^      FI_HMEM_CUDA_USE_GDRCOPY:.*$': '      FI_HMEM_CUDA_USE_GDRCOPY: ' + str(int(runtime['hpl_gdrcopy'])),
        },
        'hpl-ansible/containers/hpl-cpu.def': {
            '^    ' + key + r'=.*$': '    ' + key + '=' + value for key, value in cpu_fields.items()
        },
        'scripts/hpl-hetero/install.sh': {
            '^' + key + r'=.*$': key + '=' + value for key, value in cpu_fields.items()
        },
        'scripts/hpl-mxp/install.sh': {
            r'^VERSION=.*$': 'VERSION=${VERSION:-' + native['version'] + '}',
            r'^SHA256=.*$': 'SHA256=${SHA256:-' + native['sha256'] + '}',
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='Update generated defaults; otherwise check only')
    args = parser.parse_args()
    for name, replacements in recipe_updates().items():
        path = ROOT / name
        old = new = path.read_text()
        for pattern, replacement in replacements.items():
            assert len(re.findall(pattern, new, re.M)) == 1, 'Review changed recipe shape: ' + name
            new = re.sub(pattern, lambda match: replacement, new, count=1, flags=re.M)
        if args.write:
            if new != old:
                path.write_text(new)
        else:
            assert new == old, 'Synchronize artifact defaults with scripts/sync-hpl-pins.py --write: ' + name
    print('All HPL recipe defaults match their catalog; standalone invocation is preserved.')


if __name__ == '__main__':
    main()
