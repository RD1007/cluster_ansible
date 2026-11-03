#!/bin/bash
#SBATCH -J hpl-cxl-cpu
#SBATCH -A phoenix                 # slurm_cluster_account (inventories/cxl)
#SBATCH -p compute                 # slurm_partition_name
#SBATCH -q normal                  # 'high' also exists if you need priority
#SBATCH -N 1
#SBATCH --exclusive
#SBATCH --ntasks-per-node=192      # 192 cores; OpenMPI takes its slot count from Slurm
#SBATCH --mem=0
#SBATCH -t 06:00:00
#SBATCH -o %x-%j.out
#
# CPU pipeline on an SCC26 cxl EPYC 9655 (Zen 5) node: build the znver5 image
# (AOCL-BLIS + OpenBLAS + AOCC), DGEMM bench, HPL sweep -> fine -> final.
# Reproduces the tuned single-node result (~12.7 TFLOPS, blis-aocc / 48x4 / NB=384)
# through automation. Submit from the hpl-ansible dir:
#   sbatch tests/cxl/cpu.sbatch
set -eo pipefail
cd "$SLURM_SUBMIT_DIR"
. tests/cxl/common.sh

run_playbooks tests/cxl/cpu.yml build.yml prep.yml bench.yml tune.yml
