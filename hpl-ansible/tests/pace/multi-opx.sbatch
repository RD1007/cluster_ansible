#!/bin/bash
#SBATCH -J hpl-test-multi-opx
#SBATCH -A gts-coc-coda20
#SBATCH -q embers                 # free but preemptible
#SBATCH -p cpu-small
#SBATCH -N 2
#SBATCH --ntasks-per-node=8
#SBATCH --ntasks-per-socket=4     # hardware/pace-small.yml: 2 sockets x 4 cores
#SBATCH --cpus-per-task=1
#SBATCH --mem=24G
#SBATCH -t 00:45:00
#SBATCH -o %x-%j.out
#
# The cluster's Omni-Path network setting (hpl_multi_net: opx) on 2 PACE cpu-small
# nodes. PACE has no Omni-Path: a host copy of the CPU image's own libfabric (1.17,
# the only one on PACE with an RDMA provider) stands in for the host's libfabric,
# and its verbs provider (InfiniBand RDMA, not TCP) for opx. PACE's libfabric 1.22
# has only tcp/udp/sockets. Checks the preflight test, the libfabric bind into the
# image and Open MPI's cm/ofi path, end to end; multi-node sweep only.
# Submit from the repo root:   sbatch tests/pace/multi-opx.sbatch
set -eo pipefail
cd "$SLURM_SUBMIT_DIR"
. tests/pace/common.sh

HPL_TEST_INVENTORY=$(job_inventory)
export HPL_TEST_INVENTORY
cat "$HPL_TEST_INVENTORY"
multi_prereqs
rc=0
# the opx preset end to end, verbs standing in for opx (PACE has no Omni-Path)
FAB=$HPL_TEST_ROOT/libfabric-cpu-image/libfabric.so.1
mkdir -p "$(dirname "$FAB")"
apptainer exec "$HPL_TEST_ROOT/build/hpl-cpu-portable.sif" cat /usr/lib/x86_64-linux-gnu/libfabric.so.1 > "$FAB"
run_playbooks tests/pace/multi-cpu.yml prep.yml tune.yml multinode.yml -e hpl_multi_net=opx -e "{\"hpl_host_libfabric\": {\"cpu\": \"$FAB\", \"gpu\": \"$FAB\"}}" \
    -e '{"hpl_run_env": {"FI_PROVIDER": "verbs", "OMPI_MCA_mtl_ofi_provider_include": "verbs"}}' \
    -e '{"hpl_multi_stages": [{"mode": "cpu", "stage": "sweep"}]}' \
    -e results_dir="$PWD/results/pace-multi-opx" || rc=$?
save_workdirs "/tmp/hpl-$USER-$SLURM_JOB_ID"   # hpl_workdir in the vars file
exit $rc
