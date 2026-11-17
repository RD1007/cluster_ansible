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
#SBATCH -t 02:00:00                  # full-DDR N on 1.48 TiB nodes is ~75 min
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
#
# Without Slurm (nodes are `inval` today), run it with bash from one of the nodes;
# mpirun then starts the ranks over ssh on HOSTS (default cxl05,cxl07):
#   AMD_HPL_DIR=/projects/apps/amd-hpl bash tests/cxl/amd-hpl-multinode.sbatch [N]
#
# Default N: MEM_FRAC (0.80) of the DDR (NUMA nodes with CPUs; CXL never counts) of the
# node with the least, measured at run time on every node.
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
MPI_PREFIX=$(dirname "$(dirname "$(command -v mpirun)")")
# PRRTE/external PMIx rewrites Open MPI's component path (CLAUDE.md): pin it
if [ -z "${OMPI_MCA_mca_base_component_path:-}" ] && [ -d "$MPI_PREFIX/lib/openmpi" ]; then
    export OMPI_MCA_mca_base_component_path=$MPI_PREFIX/lib/openmpi
fi

# Inside Slurm, mpirun uses the allocation. Otherwise ranks go to HOSTS over ssh, which
# passes no environment: forward the module's MPI/fabric settings explicitly.
# pam_slurm_adopt exports only SLURM_JOB_ID into an ssh session; a real job step has the nodelist
if [ -n "${SLURM_JOB_NODELIST:-}" ]; then
    NNODES=$SLURM_NNODES
    HOST_LIST=$(scontrol show hostnames "$SLURM_JOB_NODELIST")
    LAUNCH=()
else
    HOSTS=${HOSTS:-cxl05,cxl07}
    NNODES=$(tr ',' '\n' <<< "$HOSTS" | grep -c .)
    HOST_LIST=$(tr ',' '\n' <<< "$HOSTS")
    LAUNCH=(--prefix "$MPI_PREFIX" -x PATH -x LD_LIBRARY_PATH)
    for v in $(compgen -e | grep -E '^(OMPI_MCA_|FI_)'); do LAUNCH+=(-x "$v"); done
fi
hosts_arg() {  # $1 = ranks per node -> mpirun -H list (nothing under Slurm)
    [ -n "${SLURM_JOB_NODELIST:-}" ] || printf -- '-H %s' "$(sed "s/,/:$1,/g; s/\$/:$1/" <<< "$HOSTS")"
}

NR=$((NNODES * 2))                   # 1 rank per socket, 2 sockets/node

# near-square process grid P<=Q (4 ranks -> 2x2, 6 -> 2x3, 8 -> 2x4)
P=1
for ((f = 1; f * f <= NR; f++)); do (( NR % f == 0 )) && P=$f; done
Q=$((NR / P))

# default N ~ MEM_FRAC of aggregate DDR, sized by the node with the least DDR (every rank
# holds the same share), rounded to NB*lcm(P,Q)
MEM_FRAC=${MEM_FRAC:-0.80}
if [ -n "${1:-}" ]; then
    N=$1
else
    # shellcheck disable=SC2046  # hosts_arg is an option list
    DDR_GIB=$(mpirun "${LAUNCH[@]}" $(hosts_arg 1) -np "$NNODES" --map-by ppr:1:node bash -c '
        for n in /sys/devices/system/node/node[0-9]*; do
            [ -n "$(cat "$n/cpulist")" ] && awk "/MemTotal/ {print \$4}" "$n/meminfo"
        done | awk "{s += \$1} END {printf \"%d\n\", s / 1048576}"' | sort -n | head -1)
    [ "${DDR_GIB:-0}" -gt 0 ] || { echo "could not read DDR size on the nodes" >&2; exit 1; }
    LCM=$(awk -v p="$P" -v q="$Q" 'function g(a,b){return b?g(b,a%b):a} BEGIN{print p/g(p,q)*q}')
    STEP=$((NB * LCM))
    N=$(awk -v n="$NNODES" -v d="$DDR_GIB" -v f="$MEM_FRAC" -v s="$STEP" \
        'BEGIN{b=n*d*f*2^30/8; printf "%d", int(sqrt(b)/s)*s}')
    echo "== N=$N from ${DDR_GIB} GiB DDR (smallest node) x ${NNODES} x ${MEM_FRAC} =="
fi

echo "== nodes =="; echo "$HOST_LIST"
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
# shellcheck disable=SC2046  # hosts_arg is an option list
mpirun "${LAUNCH[@]}" $(hosts_arg 2) -np "${NR}" --map-by socket:PE=96 --bind-to core \
    -x OMP_NUM_THREADS=96 -x OMP_PROC_BIND=close -x OMP_PLACES=cores \
    ./dmap.sh ./xhpl -p
