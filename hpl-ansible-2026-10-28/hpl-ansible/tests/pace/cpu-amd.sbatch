#!/bin/bash
#SBATCH -J hpl-test-cpu-amd
#SBATCH -A gts-coc-coda20
#SBATCH -q embers                 # free but preemptible (8 h max); inferno is rejected on these nodes
#SBATCH -C amd                    # PACE routes by feature; -p cpu-amd alone lands on cpu-small
#SBATCH -N 1
#SBATCH --exclusive
#SBATCH --ntasks-per-node=128     # OpenMPI takes its slot count from Slurm
#SBATCH --mem=0
#SBATCH -t 04:00:00
#SBATCH -o %x-%j.out
#
# CPU pipeline on a PACE EPYC 9534 (Zen 4) node: image build (AOCL-BLIS +
# OpenBLAS), backup compile, DGEMM bench, HPL sweep -> fine -> final.
# Submit from the repo root:   sbatch tests/pace/cpu-amd.sbatch
set -eo pipefail
cd "$SLURM_SUBMIT_DIR"
. tests/pace/common.sh

run_playbooks tests/pace/cpu-amd.yml build.yml prep.yml compile.yml bench.yml tune.yml
