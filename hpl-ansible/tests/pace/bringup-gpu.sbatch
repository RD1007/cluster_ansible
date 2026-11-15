#!/bin/bash
#SBATCH -J hpl-test-bringup-gpu
#SBATCH -A gts-coc-coda20
#SBATCH -q embers                 # free but preemptible
#SBATCH -p gpu-rtxpro-blackwell
#SBATCH -N 2
#SBATCH --gres=gpu:rtx_pro_6000_blackwell:2
#SBATCH --ntasks-per-node=2       # one MPI rank per GPU
#SBATCH --cpus-per-task=8         # hardware/pace-rtxpro-2gpu.yml: 16 cores per node
#SBATCH --mem=128G
#SBATCH -t 00:45:00
#SBATCH -o %x-%j.out
#
# bringup.yml on 2 shared RTX PRO 6000 nodes, 2 GPUs each (InfiniBand, hpl_multi_net: ucx):
# per-node checks, MPI in both images across the nodes, the NIC map, and a tiny
# GPU HPL across the nodes. Ansible reaches every node over SSH, as from a head node.
# Submit from the repo root:   sbatch tests/pace/bringup-gpu.sbatch
set -eo pipefail
cd "$SLURM_SUBMIT_DIR"
. tests/pace/common.sh

HPL_TEST_INVENTORY=$(job_inventory)
export HPL_TEST_INVENTORY
cat "$HPL_TEST_INVENTORY"
rc=0
run_playbooks tests/pace/multi-gpu.yml prep.yml bringup.yml -e results_dir="$PWD/results/pace-bringup-gpu" || rc=$?
save_workdirs "/tmp/hpl-$USER-$SLURM_JOB_ID"   # hpl_workdir in the vars file
exit $rc
