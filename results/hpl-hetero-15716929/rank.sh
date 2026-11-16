#!/bin/bash
# One HPL rank. This node's ranks and threads come from HPL_RANK_MAP, this rank's
# cores from its place on the node (SLURM_LOCALID).
set -euo pipefail
cd "$HPL_RUN_DIR"
me=${SLURMD_NODENAME:-$(hostname -s)}
N="" T=""
for e in ${HPL_RANK_MAP//,/ }; do
    if [[ ${e%%=*} == "$me" ]]; then v=${e#*=}; N=${v%%:*}; T=${v##*:}; fi
done
if [[ -z $T ]]; then echo "rank.sh: $me is not in HPL_RANK_MAP=$HPL_RANK_MAP" >&2; exit 1; fi
CPUS=$(python3 /storage/home/hcoda1/9/sshi77/cluster_ansible/hpl-ansible/tools/hplgen.py rank-cpus --threads "$T" --index "$SLURM_LOCALID" --ranks "$N")
if [[ ${HPL_VERBOSE:-0} == 1 ]]; then echo "rank $SLURM_PROCID on $me: cores $CPUS" >&2; fi
export OMP_NUM_THREADS=$T BLIS_NUM_THREADS=$T OPENBLAS_NUM_THREADS=$T
export OMP_PROC_BIND=close OMP_PLACES=cores
if command -v numactl >/dev/null; then
    DDR=$(python3 /storage/home/hcoda1/9/sshi77/cluster_ansible/hpl-ansible/tools/hplgen.py ddr-nodes)       # NUMA nodes with CPUs: DDR, not CXL
    exec numactl --physcpubind="$CPUS" ${DDR:+--membind="$DDR"} /storage/home/hcoda1/9/sshi77/scratch/hpl-hetero/hpl-2.3-openblas-ompi4/bin/xhpl
fi
exec taskset -c "$CPUS" /storage/home/hcoda1/9/sshi77/scratch/hpl-hetero/hpl-2.3-openblas-ompi4/bin/xhpl
