#!/bin/bash
#SBATCH -J hpl-test-bringup-cpu
#SBATCH -A gts-coc-coda20
#SBATCH -q embers                 # free but preemptible
#SBATCH -p cpu-small
#SBATCH -N 3
#SBATCH --ntasks-per-node=8
#SBATCH --ntasks-per-socket=4     # hardware/pace-small.yml: 2 sockets x 4 cores
#SBATCH --cpus-per-task=1
#SBATCH --mem=24G
#SBATCH -t 00:45:00
#SBATCH -o %x-%j.out
#
# bringup.yml on 3 shared cpu-small nodes (CPU only, InfiniBand, hpl_multi_net: ucx):
# per-node checks, MPI between every pair of nodes and NIC, the NIC map, and a tiny
# CPU HPL across the nodes. Ansible reaches every node over SSH, as from a head node.
# Submit from the repo root:   sbatch tests/pace/bringup-cpu.sbatch
set -eo pipefail
cd "$SLURM_SUBMIT_DIR"
. tests/pace/common.sh

HPL_TEST_INVENTORY=$(job_inventory)
export HPL_TEST_INVENTORY
cat "$HPL_TEST_INVENTORY"
rc=0
run_playbooks tests/pace/multi-cpu.yml prep.yml bringup.yml -e results_dir="$PWD/results/pace-bringup-cpu" || rc=$?
save_workdirs "/tmp/hpl-$USER-$SLURM_JOB_ID"   # hpl_workdir in the vars file
exit $rc
