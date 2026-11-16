#!/bin/bash
# Build the NCCL OFI plugin (aws-ofi-nccl) for the CN5000/OPX fabric into /apps and
# write its nccl-opx modulefile. Mirrors roles/cn5000_host/tasks/nccl.yml, which can't
# do this on the NUC-served /apps: that export is root_squash, so root on a compute
# node can't write it, and the role's play targets the storage host (the NUC), which
# has no CUDA or OPX to build against.
#
# Run once on a compute node as a phoenix member (sudo -u sshi77 works without a Slurm
# job); /apps is shared, so every node sees the result:
#   sudo -u sshi77 bash scripts/hpl-mxp/build-nccl-opx.sh
#
# Done this way on 2026-11-16 (cxl05). /apps/modulefiles is root-only on the NUC, so
# the modulefile goes to MODULE_DIR (default ~/modulefiles) unless it is writable:
#   module use ~/modulefiles; module load nccl-opx/1.22.0
# The /apps owner should copy it to /apps/modulefiles/nccl-opx/1.22.0.lua.
set -euo pipefail

V=${V:-1.22.0}
SHA=${SHA:-c791bd33b73c089bd37e314c8e7c551a5247e3feee53f077e0835daf730db09a}  # = cn5000_host_plugin_sha256
PREFIX=${PREFIX:-/apps/aws-ofi-nccl/$V-opx-12.4.1.0.2}                       # = cn5000_host_plugin_prefix
MPI=${MPI:-/apps/openmpi/5.0.8}
CUDA=${CUDA:-/usr/local/cuda-13.3}
MODULE_DIR=${MODULE_DIR:-$([[ -w /apps/modulefiles ]] && echo /apps/modulefiles || echo "$HOME/modulefiles")}
B=${BUILD_DIR:-/tmp/$(id -un)-nccl-opx}

mkdir -p "$B"; cd "$B"
[[ -f aws-ofi-nccl-$V.tar.gz ]] || curl -fsSL -o "aws-ofi-nccl-$V.tar.gz" \
    "https://github.com/aws/aws-ofi-nccl/releases/download/v$V/aws-ofi-nccl-$V.tar.gz"
echo "$SHA  aws-ofi-nccl-$V.tar.gz" | sha256sum -c -
[[ -x aws-ofi-nccl-$V/configure ]] || tar xzf "aws-ofi-nccl-$V.tar.gz"
cd "aws-ofi-nccl-$V"

export PATH=$MPI/bin:$PATH
export LD_LIBRARY_PATH=$MPI/lib:$CUDA/lib64:/usr/lib/x86_64-linux-gnu:/usr/lib
# The driver ships only libnvidia-ml.so.1; link against cuda-nvml-dev's stub
export LDFLAGS="$(pkg-config --libs-only-L "nvidia-ml-${CUDA##*cuda-}")"
# No --with-libfabric=/usr: it adds -isystem /usr/include, which breaks GCC's #include_next
[[ -f Makefile ]] || ./configure --prefix="$PREFIX" --with-cuda="$CUDA" --with-mpi="$MPI" \
    --disable-platform-aws --disable-tests > configure.log 2>&1 || { tail -n 30 configure.log; exit 1; }
make -j16 > build.log 2>&1 || { tail -n 30 build.log; exit 1; }
make install > install.log 2>&1 || { tail -n 30 install.log; exit 1; }

# Same settings as the module roles/cn5000_host/tasks/nccl.yml publishes
# (FI_HMEM_CUDA_USE_GDRCOPY = vars/opa-runtime.json nccl_gdrcopy, true -> 1)
mkdir -p "$MODULE_DIR/nccl-opx"
cat > "$MODULE_DIR/nccl-opx/$V.lua" <<LUA
help([[CN5000 guide section 4 NCCL over OPX. Load after your team's MPI and CUDA modules.]])
prepend_path("LD_LIBRARY_PATH", "$PREFIX/lib")
setenv("NCCL_NET_PLUGIN", "$PREFIX/lib/libnccl-net-ofi.so")
setenv("FI_PROVIDER", "opx")
setenv("FI_HMEM_CUDA_USE_GDRCOPY", "1")
-- Performance Tuning Guide 5.1, section 10: BTS (hfi1 use_bulksvc=Y) and dma-buf for GPUs
setenv("FI_OPX_HFISVC", "1")
setenv("FI_HMEM_CUDA_USE_DMABUF", "1")
-- Same guide, section 10.5.2: avoids hangs with the plugin on GPUs without NVLink
setenv("NCCL_CUMEM_ENABLE", "0")
LUA
chmod 0644 "$MODULE_DIR/nccl-opx/$V.lua"

ls -la "$PREFIX/lib/libnccl-net-ofi.so"
ldd "$PREFIX/lib/libnccl-net-ofi.so" | grep -E "fabric|cuda|nvidia-ml|not found"
echo "built: $PREFIX; module: $MODULE_DIR/nccl-opx/$V.lua"
rm -rf "$B"
