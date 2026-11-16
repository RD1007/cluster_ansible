#!/bin/bash
# One MPI rank of bringup.yml's network tests (tools/bringup_net.py starts it with srun):
#   bringup-rank.sh [--nv] <image> <program> [command...]   default command: <program>
# Same environment handling as the rank.sh that hplgen.py writes for multi-node HPL:
# this node's NIC from HPL_NIC_MAP, the same cross-container defaults, and the same
# variables forwarded into a clean container. --nv (GPU image) starts the container
# like a GPU HPL rank: GPUs and the host's NVIDIA driver libraries inside, and the
# job's CUDA_VISIBLE_DEVICES forwarded.
set -euo pipefail
NV=()
if [[ ${1:-} == --nv ]]; then NV=(--nv); shift; fi
SIF=$1 PROG=$2
shift 2
if [[ -n ${HPL_NIC_MAP:-} && -n ${HPL_NIC_VAR:-} ]]; then
    for e in ${HPL_NIC_MAP//,/ }; do
        if [[ ${e%%=*} == "${SLURMD_NODENAME:-$(hostname -s)}" ]]; then export "$HPL_NIC_VAR=${e#*=}"; fi
    done
fi
export PMIX_MCA_gds=${PMIX_MCA_gds-hash}
export UCX_POSIX_USE_PROC_LINK=${UCX_POSIX_USE_PROC_LINK-n}
export OMPI_MCA_btl_vader_single_copy_mechanism=${OMPI_MCA_btl_vader_single_copy_mechanism-none}
for v in $(compgen -e); do
    case $v in
        PMIX_*|PMI_*|SLURM_*|OMPI_*|PRTE_*|UCX_*|FI_*|PSM3_*|HFI_*|NCCL_*|NVSHMEM_*|CUDA_*)
            export "APPTAINERENV_$v=${!v}" ;;
    esac
done
if [[ $# -eq 0 ]]; then set -- "$PROG"; fi
# shellcheck disable=SC2086
exec apptainer exec ${NV[@]+"${NV[@]}"} --cleanenv ${HPL_APPTAINER_ARGS-} --bind "$(dirname "$PROG")" "$SIF" "$@"
