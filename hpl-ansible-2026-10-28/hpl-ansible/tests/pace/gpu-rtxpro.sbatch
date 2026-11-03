#!/bin/bash
#SBATCH -J hpl-test-gpu-rtxpro
#SBATCH -A gts-coc-coda20
#SBATCH -q embers                 # free but preemptible (8 h max); inferno = charged priority
#SBATCH -p gpu-rtxpro-blackwell
#SBATCH -N 1
#SBATCH --gres=gpu:rtx_pro_6000_blackwell:4
#SBATCH --ntasks-per-node=4       # one MPI rank per GPU
#SBATCH --cpus-per-task=8
#SBATCH --mem=256G
#SBATCH -t 02:00:00
#SBATCH -o %x-%j.out
#
# GPU pipeline on 4 PACE RTX PRO 6000 Blackwell GPUs: pull the NVIDIA image, then
# preflight (does NVIDIA HPL run on sm_120?), emulation sweep, final.
# Submit from the repo root:   sbatch tests/pace/gpu-rtxpro.sbatch
set -eo pipefail
cd "$SLURM_SUBMIT_DIR"
. tests/pace/common.sh

nvidia-smi --query-gpu=index,name,memory.total,power.limit --format=csv
run_playbooks tests/pace/gpu-rtxpro.yml build.yml
# where the image keeps hpl.sh; set tuning.gpu.hpl_script if it is not /workspace/hpl.sh
apptainer exec "$HPL_TEST_ROOT/build/hpc-benchmarks.sif" ls /workspace || true
run_playbooks tests/pace/gpu-rtxpro.yml prep.yml tune.yml
