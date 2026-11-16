#!/bin/bash
#SBATCH -J hpl-test-multi-hetero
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
# multinode.yml with hpl_multi_cpu_hetero on 3 cpu-small nodes, like the cluster: two
# alike and one with fewer cores (the last node claims half its cores,
# hardware/pace-small-half.yml). Single-node cpu sweep on each with the ccd layout
# (2 threads per rank, so rank pinning covers more than one core), then the
# multi-node cpu sweep and final with uneven ranks per node (HPL_RANK_MAP), placed by
# srun --distribution=arbitrary and pinned by rank.sh.
# Submit from the repo root:   sbatch tests/pace/multi-hetero.sbatch
set -eo pipefail
cd "$SLURM_SUBMIT_DIR"
. tests/pace/common.sh

HPL_TEST_INVENTORY=$(job_inventory pace-small-half pace-small)
export HPL_TEST_INVENTORY
cat "$HPL_TEST_INVENTORY"
# multi-cpu.yml's vars, minus hw_profile: as an extra var it would override the
# inventory's per-node profiles
VARS=$HPL_TEST_ROOT/multi-hetero-$SLURM_JOB_ID.yml
grep -v '^hw_profile:' tests/pace/multi-cpu.yml > "$VARS"
rc=0
run_playbooks "$VARS" prep.yml tune.yml multinode.yml -e hpl_multi_cpu_hetero=true \
    -e '{"hpl_tuning_overrides": {"cpu": {"layouts": ["ccd"]}}}' \
    -e results_dir="$PWD/results/pace-multi-hetero" || rc=$?
save_workdirs "/tmp/hpl-$USER-$SLURM_JOB_ID"   # hpl_workdir in the vars file
exit $rc
