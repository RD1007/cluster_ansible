#!/bin/bash
#SBATCH -J hpl-mxp
#SBATCH -N 1
#SBATCH --exclusive
#SBATCH --gpus-per-node=4
#SBATCH --ntasks-per-node=4       # one MPI rank per GPU
#SBATCH -t 01:00:00
#SBATCH -o hpl-mxp-%j.out
#
# HPL-MxP on the cluster's GPUs with NVIDIA's bare-metal build (scripts/hpl-mxp/
# install.sh first). Sweeps NB x process grid at one N, FP16 only, and writes
# each case's log plus a summary to results/hpl-mxp-<job>/ under the submit dir.
#
#   sbatch scripts/hpl-mxp/hpl-mxp.sbatch                      # 1 node, 4 GPUs
#   sbatch -N 3 scripts/hpl-mxp/hpl-mxp.sbatch                 # all 12 GPUs
#   NS=200000 NBS="2048 4096" GRIDS="2x2" sbatch scripts/hpl-mxp/hpl-mxp.sbatch
#   DRY_RUN=1 bash scripts/hpl-mxp/hpl-mxp.sbatch              # print the plan only
#
# Rules (https://hpl-mxp.org/rules.md): the lowest allowed precision is 16-bit
# floating point (since the June 2025 list), so --sloppy-type 1 (FP8) is refused.
# A run is valid only if the backward error is <= 16 and the iterative refinement
# (GMRES) takes <= 50 iterations; check both in each log.
#
# Settings (environment variables):
#   MXP_PREFIX  install dir (default /apps/nvidia-hpc-benchmarks/26.02.04)
#   NS          N values (default: largest that fits, see below)
#   NBS         NB values (default "2048 4096")
#   GRIDS       PxQ grids (default: every PxQ with P*Q = ranks and P <= Q)
#   GPU_FRAC    share of GPU memory for the FP16 matrix (default 0.80)
#   HOST_FRAC   share of DDR for the FP64 matrix (default 0.80)
#   MXP_EXTRA   extra hpl-mxp.sh options (default: NVIDIA's sample FP16 settings)
#   GPU_DRIVER  driver every node must run (default 610.57.04; "" = don't check)
set -euo pipefail

MXP_PREFIX=${MXP_PREFIX:-/apps/nvidia-hpc-benchmarks/26.02.04}
NBS=${NBS:-2048 4096}
GPU_FRAC=${GPU_FRAC:-0.80}
HOST_FRAC=${HOST_FRAC:-0.80}
GPU_DRIVER=${GPU_DRIVER-610.57.04}
# NVIDIA's sample FP16 run (hpl-mxp-linux-x86_64/sample-slurm), minus its UCX devices
MXP_EXTRA=${MXP_EXTRA:---preset-gemm-kernel 0 --u-panel-chunk-nbs 16 --use-mpi-panel-broadcast 50 --call-dgemv-with-multiple-threads 0 --Anq-device 0 --mpi-use-mpi 1 --prioritize-trsm 0 --prioritize-factorization 1}
SLOPPY=2                                   # FP16; FP8 (1) isn't allowed by the rules
DRY_RUN=${DRY_RUN:-0}

die() { echo "ERROR: $*" >&2; exit 1; }
[[ $MXP_EXTRA != *--sloppy-type* ]] || die "set the precision here, not in MXP_EXTRA (FP16 only)"

NODES=${SLURM_JOB_NUM_NODES:-1}
GPN=${SLURM_NTASKS_PER_NODE:-4}
RANKS=$((NODES * GPN))
OUT=${SLURM_SUBMIT_DIR:-$PWD}/results/hpl-mxp-${SLURM_JOB_ID:-dryrun}
REPO=$(git -C "${SLURM_SUBMIT_DIR:-$PWD}" rev-parse --show-toplevel 2>/dev/null || echo "${SLURM_SUBMIT_DIR:-$PWD}")

if [[ $DRY_RUN != 1 ]]; then
    [[ -r $MXP_PREFIX/env.sh ]] || die "no $MXP_PREFIX/env.sh: run scripts/hpl-mxp/install.sh"
    # shellcheck disable=SC1091
    source "$MXP_PREFIX/env.sh"
fi
HPC_BENCH_ROOT=${HPC_BENCH_ROOT:-$MXP_PREFIX/cuda13}

# --- per-node checks: driver, power cap, temperatures (every node) ----------------
if [[ $DRY_RUN != 1 ]]; then
    echo "== nodes: $(scontrol show hostnames "$SLURM_JOB_NODELIST" | tr '\n' ' ')"
    # runs on each node; srun passes GPU_DRIVER through the environment
    export GPU_DRIVER
    # shellcheck disable=SC2016
    srun -N "$NODES" --ntasks-per-node=1 --overlap bash -c '
        echo "$(hostname -s): $(nvidia-smi --query-gpu=index,driver_version,power.limit,temperature.gpu --format=csv,noheader | tr "\n" ";")"
        if [[ -n $GPU_DRIVER ]] && nvidia-smi --query-gpu=driver_version --format=csv,noheader | grep -qvx "$GPU_DRIVER"; then
            echo "$(hostname -s): driver is not $GPU_DRIVER" >&2; exit 1
        fi' || die "driver check failed (GPU_DRIVER=$GPU_DRIVER)"
fi

# --- GPU/CPU/memory affinity (same on every node) ----------------------------------
# Each rank on its GPU's NUMA node, so the host-side FP64 matrix stays in DDR, not CXL.
AFF=${AFF:-$(python3 "$REPO/hpl-ansible/tools/hplgen.py" gpu-affinity --ngpus "$GPN" 2>/dev/null || true)}
[[ -n $AFF || $DRY_RUN == 1 ]] || die "couldn't work out GPU affinity; set AFF=\"--gpu-affinity 0:1:2:3 ...\""
[[ -n $AFF ]] || AFF="--gpu-affinity $(seq -s: 0 $((GPN - 1)))"

# --- problem size -----------------------------------------------------------------
# HPL-MxP keeps the FP16 copy of A on the GPUs (2 bytes per element) and the FP64 A
# in host memory (8 bytes, --Anq-device 0). N is the largest that fits both.
if [[ -z ${NS:-} ]]; then
    GPU_MIB=${GPU_MIB:-$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | sort -n | head -1)}
    # DDR = memory on NUMA nodes with CPUs (CXL nodes have none)
    DDR_KIB=${DDR_KIB:-$(for n in /sys/devices/system/node/node[0-9]*; do
        [[ -n $(tr -d '\n' < "$n/cpulist") ]] && awk '/MemTotal/ {print $4}' "$n/meminfo"; done | awk '{s+=$1} END {print s}')}
    [[ -n $GPU_MIB && -n $DDR_KIB ]] || die "can't size N (no nvidia-smi?); set NS"
    NB_MAX=$(tr ' ' '\n' <<<"$NBS" | sort -n | tail -1)
    NS=$(python3 - "$GPU_MIB" "$DDR_KIB" "$RANKS" "$NODES" "$GPU_FRAC" "$HOST_FRAC" "$NB_MAX" <<'EOF'
import math, sys
gpu_mib, ddr_kib, ranks, nodes, gf, hf, nb = (float(x) for x in sys.argv[1:])
n_gpu = math.sqrt(gf * ranks * gpu_mib * 2**20 / 2)     # FP16 on the GPUs
n_host = math.sqrt(hf * nodes * ddr_kib * 2**10 / 8)    # FP64 in DDR
n = min(n_gpu, n_host)
print(int(n // nb * nb))
EOF
)
    echo "== N=$NS: fits ${GPU_FRAC} of ${GPU_MIB} MiB per GPU (FP16) and ${HOST_FRAC} of $((DDR_KIB / 1048576)) GiB DDR per node (FP64)"
fi

if [[ -z ${GRIDS:-} ]]; then
    GRIDS=$(for ((p = 1; p * p <= RANKS; p++)); do ((RANKS % p == 0)) && echo "${p}x$((RANKS / p))"; done | tr '\n' ' ')
fi

echo "== $NODES node(s) x $GPN GPUs = $RANKS ranks; N: $NS; NB: $NBS; grids: $GRIDS; FP16 (--sloppy-type $SLOPPY)"
echo "== affinity: $AFF"
mkdir -p "$OUT"

# --- runs -------------------------------------------------------------------------
summary=$OUT/summary.txt
: > "$summary"
for n in $NS; do for nb in $NBS; do for g in $GRIDS; do
    p=${g%x*}; q=${g#*x}
    ((p * q == RANKS)) || { echo "skip grid $g: $((p * q)) != $RANKS ranks"; continue; }
    name="n${n}-nb${nb}-${p}x${q}"
    # AFF and MXP_EXTRA are option lists: split on purpose
    # shellcheck disable=SC2206
    cmd=(srun --mpi=pmix --cpu-bind=none --mem-bind=none -N "$NODES" --ntasks-per-node="$GPN"
         "$HPC_BENCH_ROOT/hpl-mxp.sh" $AFF
         --n "$n" --nb "$nb" --nprow "$p" --npcol "$q" --nporder row --sloppy-type "$SLOPPY" $MXP_EXTRA)
    echo "== $name: ${cmd[*]}"
    [[ $DRY_RUN == 1 ]] && continue
    rc=0
    "${cmd[@]}" > "$OUT/$name.log" 2>&1 || rc=$?
    # NVIDIA's output format isn't pinned down here: keep the lines that report
    # the rate, the residual check and the refinement iterations
    {
        echo "### $name (rc=$rc)"
        grep -iE 'flops|residual|backward|iteration|passed|failed|time' "$OUT/$name.log" | tail -12
    } | tee -a "$summary"
done; done; done
echo "== logs and summary: $OUT"
