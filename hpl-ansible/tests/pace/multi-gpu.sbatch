#!/bin/bash
#SBATCH -J hpl-test-multi-gpu
#SBATCH -A gts-coc-coda20
#SBATCH -q embers                 # free but preemptible
#SBATCH -p gpu-rtxpro-blackwell
#SBATCH -N 2
#SBATCH --gres=gpu:rtx_pro_6000_blackwell:2
#SBATCH --ntasks-per-node=2       # one MPI rank per GPU
#SBATCH --cpus-per-task=8         # hardware/pace-rtxpro-2gpu.yml: 16 cores per node
#SBATCH --mem=128G
#SBATCH -t 01:15:00
#SBATCH -o %x-%j.out
#
# multinode.yml on 2 shared RTX PRO 6000 nodes, 2 GPUs each: single-node preflight
# and Ozaki-II sweep on each, then the multi-node sweep and final via
# srun --mpi=pmix -> rank.sh -> apptainer exec --nv. Ansible reaches every node over
# SSH, as from a head node. Submit from the repo root:   sbatch tests/pace/multi-gpu.sbatch
set -eo pipefail
cd "$SLURM_SUBMIT_DIR"
. tests/pace/common.sh

HPL_TEST_INVENTORY=$(job_inventory)
export HPL_TEST_INVENTORY
cat "$HPL_TEST_INVENTORY"
multi_prereqs
# does a step see the job's GPUs without asking? (decides --gpus-per-node in srun args)
srun -N2 --ntasks-per-node=1 bash -c 'echo "$(hostname -s) plain step: $(nvidia-smi -L 2>&1 | wc -l) GPUs"' || true
srun -N2 --ntasks-per-node=1 --gpus-per-node=2 bash -c 'echo "$(hostname -s) --gpus-per-node=2: $(nvidia-smi -L | wc -l) GPUs, CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-unset}"'
# power limits the cluster plan depends on (300 W cap); read-only, no sudo here
srun -N2 --ntasks-per-node=1 --gpus-per-node=2 nvidia-smi --query-gpu=index,name,power.limit,power.min_limit,power.max_limit,power.default_limit --format=csv
# how hpl.sh finds its local rank, and what network stacks the image brings
apptainer exec "$HPL_TEST_ROOT/build/hpc-benchmarks.sif" bash -c 'grep -nE "LOCAL_RANK|LOCALID|local_rank|lrank" /workspace/hpl.sh | head -20; ls /opt/amazon /opt/hpcx 2>/dev/null; ls /opt/amazon/*/lib* 2>/dev/null | head; command -v fi_info && fi_info -l 2>/dev/null | head -30' || true
rc=0
run_playbooks tests/pace/multi-gpu.yml prep.yml tune.yml multinode.yml || rc=$?
# Then the cluster's setting, hpl_multi_net: opx (NCCL's OFI plugin, host libfabric
# bound in), multi-node sweep only. PACE has no libfabric 2.x with an RDMA provider
# (the GPU image's 2.1 has efa/tcp/udp/shm, PACE's 1.22 tcp/udp/sockets), so verbs is
# asked for and isn't there: this checks the preflight test and the bind, and that
# the preset stops with an error instead of falling back to sockets. Expect it to fail.
FAB=$HPL_TEST_ROOT/libfabric-gpu-image/libfabric.so.1
mkdir -p "$(dirname "$FAB")"
apptainer exec "$HPL_TEST_ROOT/build/hpc-benchmarks.sif" cat /opt/amazon/efa/lib/libfabric.so.1 > "$FAB"
run_playbooks tests/pace/multi-gpu.yml multinode.yml -e hpl_multi_net=opx -e "{\"hpl_host_libfabric\": {\"cpu\": \"$FAB\", \"gpu\": \"$FAB\"}}" \
    -e '{"hpl_run_env": {"FI_PROVIDER": "verbs"}}' \
    -e '{"hpl_multi_stages": [{"mode": "gpu", "stage": "sweep"}]}' \
    -e "hpl_multi_workdir=/tmp/hpl-$USER-$SLURM_JOB_ID/multi-opx" \
    -e hpl_srun_args="--mpi=pmix --gpus-per-node=2 --time=6" \
    -e results_dir="$PWD/results/pace-multi-opx-gpu" || rc=$?
save_workdirs "/tmp/hpl-$USER-$SLURM_JOB_ID"   # hpl_workdir in the vars file
exit $rc
