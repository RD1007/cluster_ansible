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
# NVIDIA's sample FP16 run (hpl-mxp-linux-x86_64/sample-slurm), minus its UCX devices,
# with the panel broadcast back on NVIDIA's documented defaults: only the first 1% of
# steps over MPI, the rest over NCCL (nccl-opx carries NCCL over the CN5000 fabric)
NODES=${SLURM_JOB_NUM_NODES:-1}
# Panel broadcast: MPI on one node (validated); NCCL across nodes, because Open MPI's
# MPI_Bcast of GPU buffers over OPX is ~60x slower than on one node (2026-11-16: 0.78
# vs 49 GFLOPS) while NCCL and MPI point-to-point are fine. MPI_PANEL_BCAST=0|1 overrides.
MPI_PANEL_BCAST=${MPI_PANEL_BCAST:-$((NODES > 1 ? 0 : 1))}
MXP_EXTRA=${MXP_EXTRA:---preset-gemm-kernel 0 --u-panel-chunk-nbs 16 --use-mpi-panel-broadcast $MPI_PANEL_BCAST --call-dgemv-with-multiple-threads 0 --Anq-device 0 --prioritize-trsm 0 --prioritize-factorization 1 --fill-device 1}
SLOPPY=2                                   # FP16; FP8 (1) isn't allowed by the rules
DRY_RUN=${DRY_RUN:-0}

die() { echo "ERROR: $*" >&2; exit 1; }
[[ $MXP_EXTRA != *--sloppy-type* ]] || die "set the precision here, not in MXP_EXTRA (FP16 only)"

GPN=${SLURM_NTASKS_PER_NODE:-4}
RANKS=$((NODES * GPN))
OUT=${SLURM_SUBMIT_DIR:-$PWD}/results/hpl-mxp-${SLURM_JOB_ID:-dryrun}
REPO=$(git -C "${SLURM_SUBMIT_DIR:-$PWD}" rev-parse --show-toplevel 2>/dev/null || echo "${SLURM_SUBMIT_DIR:-$PWD}")

if [[ $DRY_RUN != 1 ]]; then
    [[ -r $MXP_PREFIX/env.sh ]] || die "no $MXP_PREFIX/env.sh: run scripts/hpl-mxp/install.sh"
    # shellcheck disable=SC1091
    source "$MXP_PREFIX/env.sh"
    # The openmpi module sets the CN5000 OPX transport (FI_PROVIDER=opx, pml cm,
    # mtl ofi, and the GDRCopy switch); without it the CUDA opx provider can abort
    # in the first GPU-buffer MPI_Bcast. nccl-opx adds the NCCL OFI plugin and the
    # GPU fabric settings (FI_OPX_HFISVC, dma-buf, GDRCopy, NCCL_CUMEM_ENABLE=0).
    set +u                                 # Lmod's shell functions read unset variables
    if ! command -v module >/dev/null 2>&1; then
        for f in /etc/profile.d/lmod.sh /usr/share/lmod/lmod/init/bash; do
            # shellcheck disable=SC1090
            [[ -r $f ]] && source "$f" && break
        done
    fi
    # shellcheck disable=SC1091
    [[ -r /etc/profile.d/z00-scc26-modulepath.sh ]] && source /etc/profile.d/z00-scc26-modulepath.sh
    module load openmpi/5.0.8 || die "module load openmpi/5.0.8 failed"
    module load nccl-opx 2>/dev/null || echo "== no nccl-opx module: NCCL will not use the CN5000 fabric (multi-node will be slow or fail)"
    set -u
    # mpirun/PRRTE with external PMIx points the ranks' MCA component path at the
    # PMIx plugin dir, so Open MPI's accelerator/cuda DSO never loads: GPU buffers
    # then reach OPX unregistered and it memcpy's device pointers (SIGSEGV in
    # fi_opx_hfi1_do_dput). Point the ranks back at Open MPI's own components.
    MPI_ROOT=$(dirname "$(dirname "$(command -v mpirun)")")
    export OMPI_MCA_mca_base_component_path=${OMPI_MCA_mca_base_component_path:-$MPI_ROOT/lib/openmpi}
    # The NCCL bundled with HPC-Benchmarks 26.02.04 (2.29.2+cuda13.1) has no sm_120
    # code or PTX, so on RTX PRO 6000 every NCCL launch fails ("named symbol not
    # found"), the panel broadcasts never happen and the residual check fails.
    # hpc-benchmarks-gpu-env.sh honours NCCL_PATH: use the system NCCL (sm_120).
    export NCCL_PATH=${NCCL_PATH:-/usr/lib/x86_64-linux-gnu}
    # OPX/CUDA IPC needs more descriptors than the default soft limit (1024)
    ulimit -n "$(ulimit -Hn)"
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

# --- GPU/CPU/memory affinity ---------------------------------------------------------
# Each rank on its GPU's NUMA node, so the host-side FP64 matrix stays in DDR, not CXL.
# Core numbers differ between node types (cxl05/07: EPYC 9655, 24 cores per NUMA node;
# cxl09: EPYC 9355, 8), so unless AFF is given, every rank works it out on its own node.
HPLGEN=$REPO/hpl-ansible/tools/hplgen.py
AFF_GIVEN=${AFF:+1}
AFF=${AFF:-$(python3 "$HPLGEN" gpu-affinity --ngpus "$GPN" 2>/dev/null || true)}
[[ -n $AFF || $DRY_RUN == 1 ]] || die "couldn't work out GPU affinity; set AFF=\"--gpu-affinity 0:1:2:3 ...\""
[[ -n $AFF ]] || AFF="--gpu-affinity $(seq -s: 0 $((GPN - 1)))"
# Every rank also raises its own open-file limit: OPX's DMA-buf exports and CUDA
# IPC use descriptors, and ranks started on another node (by its prted) get the
# default soft limit of 1024 whatever this script sets — cross-node GPU MPI with
# 2+ ranks per node hung on cuMemGetHandleForAddressRange failing with
# CUDA_ERROR_OPERATING_SYSTEM until the limit was raised inside each rank.
if [[ -n $AFF_GIVEN ]]; then
    # shellcheck disable=SC2206
    AFF_ARGS=($AFF)
    # shellcheck disable=SC2016
    RANK_WRAP=(bash -c 'ulimit -n "$(ulimit -Hn)"; exec "$@"' rank-wrap)
else
    AFF_ARGS=()
    # shellcheck disable=SC2016
    RANK_WRAP=(bash -c 'ulimit -n "$(ulimit -Hn)"; exec "$2" $(python3 "$1" gpu-affinity --ngpus '"$GPN"') "${@:3}"' rank-wrap "$HPLGEN")
fi

# --- problem size -----------------------------------------------------------------
# HPL-MxP keeps the FP16 copy of A on the GPUs (2 bytes per element) and the FP64 A
# in host memory (8 bytes, --Anq-device 0). N is the largest that fits both.
if [[ -z ${NS:-} ]]; then
    GPU_MIB=${GPU_MIB:-$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | sort -n | head -1)}
    # hpl-mxp.sh membinds each rank to its --mem-affinity NUMA node, so with NPS4 a
    # rank only gets one ~94 GiB node: size by the smallest of those, times GPN.
    # Without mem affinity: all DDR (NUMA nodes with CPUs; CXL nodes have none).
    # "if", not "&&": a CPU-less last node would otherwise fail the loop under pipefail.
    MEMS=$(sed -n 's/.*--mem-affinity \([0-9:]*\).*/\1/p' <<<"$AFF")
    if [[ -n $MEMS ]]; then
        DDR_KIB=${DDR_KIB:-$(for m in ${MEMS//:/ }; do
            awk '/MemTotal/ {print $4}' "/sys/devices/system/node/node$m/meminfo"; done |
            sort -n | head -1 | awk -v g="$GPN" '{print $1 * g}')}
    else
        DDR_KIB=${DDR_KIB:-$(for n in /sys/devices/system/node/node[0-9]*; do
            if [[ -n $(tr -d '\n' < "$n/cpulist") ]]; then awk '/MemTotal/ {print $4}' "$n/meminfo"; fi; done | awk '{s+=$1} END {print s}')}
    fi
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
    echo "== N=$NS: fits ${GPU_FRAC} of ${GPU_MIB} MiB per GPU (FP16) and ${HOST_FRAC} of $((DDR_KIB / 1048576)) GiB DDR per node (FP64${MEMS:+, ranks bound to NUMA nodes ${MEMS}})"
fi

if [[ -z ${GRIDS:-} ]]; then
    GRIDS=$(for ((p = 1; p * p <= RANKS; p++)); do ((RANKS % p == 0)) && echo "${p}x$((RANKS / p))"; done | tr '\n' ' ')
fi

echo "== $NODES node(s) x $GPN GPUs = $RANKS ranks; N: $NS; NB: $NBS; grids: $GRIDS; FP16 (--sloppy-type $SLOPPY)"
echo "== affinity: $AFF$([[ -z $AFF_GIVEN ]] && echo " (this node; each node works out its own)")"
mkdir -p "$OUT"

# --- runs -------------------------------------------------------------------------
summary=$OUT/summary.txt
: > "$summary"
for n in $NS; do for nb in $NBS; do for g in $GRIDS; do
    p=${g%x*}; q=${g#*x}
    ((p * q == RANKS)) || { echo "skip grid $g: $((p * q)) != $RANKS ranks"; continue; }
    name="n${n}-nb${nb}-${p}x${q}"
    # MXP_EXTRA is an option list: split on purpose
    # shellcheck disable=SC2206
    cmd=(srun --mpi=pmix --cpu-bind=none --mem-bind=none -N "$NODES" --ntasks-per-node="$GPN"
         "${RANK_WRAP[@]}" "$HPC_BENCH_ROOT/hpl-mxp.sh" ${AFF_ARGS[@]+"${AFF_ARGS[@]}"}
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
