#!/usr/bin/env bash
# Install NVIDIA's bare-metal HPC-Benchmarks (HPL-MxP, HPL, HPCG, STREAM) for the
# host Open MPI, no container. Run once, on a node with internet that can write
# PREFIX (default under /apps, which every node mounts):
#
#   scripts/hpl-mxp/install.sh
#   TARBALL=/path/to/archive.tar.xz scripts/hpl-mxp/install.sh   # reuse a download
#
# Writes PREFIX/env.sh, which hpl-mxp.sbatch sources: the host Open MPI
# (libmpi.so.40) and the CUDA toolkit's libraries (cuBLAS, cuSOLVER, cudart,
# nvJitLink), which the tarball doesn't ship. NCCL, NVSHMEM and OpenMP come from
# the tarball. Then checks that every library xhpl_mxp and xhpl need resolves.
set -euo pipefail
# Artifact defaults are synchronized by scripts/sync-hpl-pins.py.

VERSION=${VERSION:-26.02.04}
# sha256 of the 26.02.04 download (2026-11-16); NVIDIA's redistrib_26.02.json lists only 26.02.02
SHA256=${SHA256:-3b87e7ca8dbb882812b81403d6fce1acac5333bb763cd1bede7a5c4b9c9c3aa4}
URL=${URL:-https://developer.download.nvidia.com/compute/nvidia-hpc-benchmarks/redist/nvidia_hpc_benchmarks_openmpi/linux-x86_64/nvidia_hpc_benchmarks_openmpi-linux-x86_64-$VERSION-archive.tar.xz}
PREFIX=${PREFIX:-/apps/nvidia-hpc-benchmarks/$VERSION}
CUDA_BUILD=${CUDA_BUILD:-cuda13}            # cuda12 or cuda13: must match the host CUDA toolkit
# Host software (roles/gcc_openmpi and roles/nvidia_cuda on the cluster)
MPI_PREFIX=${MPI_PREFIX:-/apps/openmpi/5.0.8}
GCC_PREFIX=${GCC_PREFIX:-/apps/gcc-13.4.0}  # compiler Open MPI was built with (runtime libs)
CUDA_HOME=${CUDA_HOME:-/usr/local/cuda}

die() { echo "ERROR: $*" >&2; exit 1; }

[[ -x $MPI_PREFIX/bin/mpirun ]] || die "no Open MPI at MPI_PREFIX=$MPI_PREFIX"
[[ -d $CUDA_HOME/lib64 ]] || die "no CUDA toolkit at CUDA_HOME=$CUDA_HOME"

# --- download + verify ----------------------------------------------------------
if [[ -z ${TARBALL:-} ]]; then
    TARBALL=${TMPDIR:-/tmp}/$(basename "$URL")
    if [[ ! -f $TARBALL ]]; then
        echo "downloading $URL"
        curl -fL --retry 3 -o "$TARBALL.part" "$URL"
        mv "$TARBALL.part" "$TARBALL"
    fi
fi
echo "$SHA256  $TARBALL" | sha256sum -c - || die "checksum mismatch: $TARBALL"

# --- unpack -----------------------------------------------------------------------
ROOT=$PREFIX/$CUDA_BUILD
if [[ -x $ROOT/hpl-mxp.sh ]]; then
    echo "already unpacked in $PREFIX"
else
    mkdir -p "$PREFIX"
    echo "unpacking into $PREFIX (~1 GB)"
    tar -xJf "$TARBALL" -C "$PREFIX" --strip-components=1
fi
[[ -x $ROOT/hpl-mxp.sh ]] || die "$ROOT/hpl-mxp.sh missing after unpacking"

# --- env.sh -----------------------------------------------------------------------
cat > "$PREFIX/env.sh" <<EOF
# Written by scripts/hpl-mxp/install.sh. Source before running \$HPC_BENCH_ROOT/*.sh.
export HPC_BENCH_ROOT=$ROOT
export PATH=$MPI_PREFIX/bin\${PATH:+:\$PATH}
export LD_LIBRARY_PATH=$MPI_PREFIX/lib:$GCC_PREFIX/lib64:$CUDA_HOME/lib64\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}
EOF
echo "wrote $PREFIX/env.sh"

# --- check libraries ------------------------------------------------------------
# shellcheck disable=SC1091
source "$PREFIX/env.sh"
# shellcheck disable=SC1091
source "$ROOT/hpc-benchmarks-gpu-env.sh"     # NCCL, NVSHMEM, OpenMP from the tarball
fail=0
# libcuda and libnvidia-ml come with the driver: only expected where there are GPUs
driver_libs='libcuda\.so|libnvidia-ml\.so'
command -v nvidia-smi >/dev/null && driver_libs='^$'
for bin in "$ROOT/hpl-mxp-linux-x86_64/xhpl_mxp" "$ROOT/hpl-linux-x86_64/xhpl"; do
    missing=$(ldd "$bin" | grep 'not found' | grep -Ev "$driver_libs" || true)
    if [[ -n $missing ]]; then
        echo "FAIL $(basename "$bin"): missing libraries:"
        echo "$missing"
        fail=1
    else
        echo "ok   $(basename "$bin"):"
        ldd "$bin" | grep -E 'libmpi|libcublas\.|libcusolver|libcudart|libnccl|libcuda\.' | sed 's/^/       /'
    fi
done

# The driver must support the build's CUDA (13.x for cuda13)
if command -v nvidia-smi >/dev/null; then
    # older drivers print "CUDA Version: 12.8", 610+ prints "CUDA UMD Version: 13.3"
    drv_cuda=$(nvidia-smi | grep -oE 'CUDA (UMD )?Version: *[0-9.]+' | grep -oE '[0-9.]+$' || true)
    echo "driver $(nvidia-smi --query-gpu=driver_version --format=csv,noheader | sort -u | tr '\n' ' ')supports CUDA ${drv_cuda:-?}"
    if [[ $CUDA_BUILD == cuda13 && ${drv_cuda%%.*} -lt 13 ]]; then
        echo "FAIL the driver's CUDA ${drv_cuda} < 13: use CUDA_BUILD=cuda12 or a newer driver"
        fail=1
    fi
else
    echo "no nvidia-smi here: driver not checked (hpl-mxp.sbatch checks it on the GPU node)"
fi

[[ $fail -eq 0 ]] || die "install check failed"
echo "installed: $ROOT   (hpl-mxp.sbatch: MXP_PREFIX=$PREFIX)"
