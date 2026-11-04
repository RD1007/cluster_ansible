#!/bin/bash
#SBATCH -J amd-hpl-mn
#SBATCH -A phoenix                   # slurm_cluster_account (inventories/cxl)
#SBATCH -p compute
#SBATCH -q normal
#SBATCH -N 2                         # cxl05 + cxl07 (the two homogeneous 192-core nodes)
#SBATCH --ntasks-per-node=2          # 1 rank/socket (AMD Zen HPL recommendation)
#SBATCH --cpus-per-task=96
#SBATCH --exclusive
#SBATCH --mem=0
#SBATCH -t 01:00:00
#SBATCH -o %x-%j.out
#
# Multi-node AMD Zen HPL across the SCC26 cxl EPYC 9655 (Zen 5) nodes over the
# Cornelis Omni-Path (opx) fabric. Uses the AMD-provided prebuilt xhpl (statically
# linked AOCL-BLIS) run under the host OpenMPI 5.0.8 + CUDA-free opx stack.
#
# Validated 2-node tuned result (cxl05+cxl07): N=400128, 2x2, BCAST=7, DEPTH=1
#   -> 26,152 GFLOPS PASSED  (1.98x single node = 99% scaling; 81.9% of Rpeak)
#
# NOTE: cxl09 is intentionally excluded -- it exposes only 64 cores to Slurm (it is the
# ctld/login/NFS head), so a 3-node grid would be ragged and bottlenecked. Scale -N and the
# node set only across homogeneous 192-core nodes.
#
# The AMD binary is NOT in git (vendor EULA). Stage it on shared storage first; see
# docs/17-multinode-hpl.md. Point AMD_HPL_DIR at it (must be on a shared/NFS path so every
# node sees the same xhpl).
#   AMD_HPL_DIR=/shared/home/$USER/amd-hpl sbatch tests/cxl/amd-hpl-multinode.sbatch [N]
set -eo pipefail

AMD_HPL_DIR=${AMD_HPL_DIR:-$HOME/amd-hpl}
[ -x "$AMD_HPL_DIR/xhpl" ] || { echo "AMD xhpl not found at $AMD_HPL_DIR/xhpl (see docs/17-multinode-hpl.md)" >&2; exit 1; }
cd "$AMD_HPL_DIR"

NB=${NB:-384}

# --- fabric: host OpenMPI 5.0.8 + CUDA-free opx (no GPU needed) ---
if ! command -v module >/dev/null 2>&1; then
    for f in /etc/profile.d/lmod.sh /etc/profile.d/z00_lmod.sh /usr/share/lmod/lmod/init/bash; do
        [ -r "$f" ] && . "$f" && break
    done
fi
[ -r /etc/profile.d/z00-scc26-modulepath.sh ] && . /etc/profile.d/z00-scc26-modulepath.sh
module load openmpi/5.0.8 libfabric-cpu
command -v mpirun >/dev/null || { echo "no mpirun after module load" >&2; exit 1; }

NR=$((SLURM_NNODES * 2))             # 1 rank per socket, 2 sockets/node

# near-square process grid P<=Q (4 ranks -> 2x2, 6 -> 2x3, 8 -> 2x4)
P=1
for ((f = 1; f * f <= NR; f++)); do (( NR % f == 0 )) && P=$f; done
Q=$((NR / P))

# default N ~ 80% of aggregate DDR (755 GiB/node), rounded to NB*lcm(P,Q)
if [ -n "${1:-}" ]; then
    N=$1
else
    LCM=$(awk -v p="$P" -v q="$Q" 'function g(a,b){return b?g(b,a%b):a} BEGIN{print p/g(p,q)*q}')
    STEP=$((NB * LCM))
    N=$(awk -v n="$SLURM_NNODES" -v s="$STEP" 'BEGIN{b=n*755*0.80*2^30/8; printf "%d", int(sqrt(b)/s)*s}')
fi

echo "== nodes =="; scontrol show hostnames "$SLURM_JOB_NODELIST"
echo "== libfabric =="; echo "$LD_LIBRARY_PATH" | tr : '\n' | grep -m1 libfabric || true
fi_info -l 2>/dev/null | grep -E '^opx' || true

# --- HPL.dat: single-node winners + inter-node BCAST=7 (hybrid ShMem/Ibcast) ---
#   NB  PMAP=0  PFACT=Crout(1)  NBMIN=4  NDIV=2  RFACT=Right(2)  BCAST=7  DEPTH=1  SWAP=2
cat > HPL.dat <<DAT
HPLinpack benchmark input file
AMD Zen HPL ${SLURM_NNODES}-node tuned
HPL.out
6
1
${N}
1
${NB}
0
1
${P}
${Q}
16.0
1
1
1
4
1
2
1
2
1
7
1
1
2
64
0
0
1
8
DAT

# DDR-only policy: localalloc keeps each socket-bound rank on its local DDR NUMA
# node and never touches the CPU-less CXL tiers (they only dilute bandwidth).
cat > dmap.sh <<'EOF'
#!/bin/bash
exec numactl --localalloc "$@"
EOF
chmod +x dmap.sh

echo "== launch: ${NR} ranks (1/socket, 96 threads) N=${N} NB=${NB} grid ${P}x${Q} BCAST=7 DEPTH=1 =="
mpirun -np "${NR}" --map-by socket:PE=96 --bind-to core \
    -x OMP_NUM_THREADS=96 -x OMP_PROC_BIND=close -x OMP_PLACES=cores \
    ./dmap.sh ./xhpl -p
