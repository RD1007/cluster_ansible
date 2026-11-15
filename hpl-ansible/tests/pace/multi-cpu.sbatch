#!/bin/bash
#SBATCH -J hpl-test-multi-cpu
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
# multinode.yml on 2 shared cpu-small nodes: single-node cpu sweep on each, then the
# multi-node cpu sweep and final via srun --mpi=pmix -> rank.sh -> apptainer exec.
# Ansible reaches every node over SSH, as from a head node.
# Submit from the repo root:   sbatch tests/pace/multi-cpu.sbatch
set -eo pipefail
cd "$SLURM_SUBMIT_DIR"
. tests/pace/common.sh

HPL_TEST_INVENTORY=$(job_inventory)
export HPL_TEST_INVENTORY
cat "$HPL_TEST_INVENTORY"
multi_prereqs
rc=0
run_playbooks tests/pace/multi-cpu.yml prep.yml tune.yml multinode.yml || rc=$?
save_workdirs "/tmp/hpl-$USER-$SLURM_JOB_ID"   # hpl_workdir in the vars file
exit $rc
