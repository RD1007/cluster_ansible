#!/bin/bash
# Build as an unprivileged user in a new, disposable workspace on Ubuntu 26.04.
# Requires matching development packages; see docs/21-cxl-monitoring-and-opa.md.
# No hardware tests, module loading or privileged installation are performed.
set -euo pipefail
if [[ $# != 1 ]]; then
    echo "usage: $0 NEW_WORKSPACE" >&2
    exit 2
fi
workspace=$(realpath -m "$1")
mkdir "$workspace"
cd "$workspace"
curl -fL --retry 2 -o ndctl-v81.tar.gz https://github.com/pmem/ndctl/archive/refs/tags/v81.tar.gz
echo 'e40784687ac2d0c176748c9ffb8bde541a12301b6fedb607a9a70c8fd1f94929  ndctl-v81.tar.gz' | sha256sum -c -
tar -xzf ndctl-v81.tar.gz
export CC=/usr/bin/gcc
unset LD_LIBRARY_PATH LIBRARY_PATH CPATH
meson setup build ndctl-81 --prefix=/opt/cxl-monitor/81-tracefs --libdir=lib \
    --includedir=/usr/include -Drootprefix=/opt/cxl-monitor/81-tracefs \
    -Drootlibdir=/opt/cxl-monitor/81-tracefs/lib \
    -Dsysconfdir=/opt/cxl-monitor/81-tracefs/etc \
    -Dlocalstatedir=/opt/cxl-monitor/81-tracefs/var \
    -Dlibtracefs=enabled -Dkeyutils=enabled -Dsystemd=disabled \
    -Ddocs=disabled -Dasciidoctor=disabled -Dtest=disabled -Ddestructive=disabled -Dpoison=disabled
ninja -C build -j2
DESTDIR="$workspace/stage" meson install -C build --no-rebuild
cp ndctl-81/COPYING stage/opt/cxl-monitor/81-tracefs/
cp -a ndctl-81/LICENSES stage/opt/cxl-monitor/81-tracefs/
LD_LIBRARY_PATH="$workspace/stage/opt/cxl-monitor/81-tracefs/lib" \
    stage/opt/cxl-monitor/81-tracefs/bin/cxl --version
meson configure build > build-options.txt
tar -C stage/opt/cxl-monitor -czf cxl-monitor-81-tracefs-ubuntu26-amd64.tar.gz 81-tracefs
sha256sum cxl-monitor-81-tracefs-ubuntu26-amd64.tar.gz
