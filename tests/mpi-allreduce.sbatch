#!/bin/bash
#SBATCH -J mpi-allreduce
#SBATCH -A phoenix
#SBATCH -q normal
#SBATCH -p compute
#SBATCH -N 2
#SBATCH --ntasks-per-node=2       # 4 ranks across 2 nodes -> exercises INTER-node collectives
#SBATCH --gres=gpu:2              # 1 GPU per rank: the CUDA opx provider needs a visible GPU
#SBATCH --exclusive
#SBATCH -t 00:10:00
#SBATCH -o mpi-allreduce-%j.out
#
# MPI correctness validation (GPU path): four-rank MPI_Allreduce across nodes
# under srun + PMIx over the Cornelis opx provider. Proves ranks federate into
# one communicator AND that a collective returns the correct result -- the check
# the team previously ran only ad hoc on the non-isolated ubuntu-lab node
# (docs/12), never under cxl's per-job tmp namespaces.
#
# Depends on the roles/opa fabric fixes (hfi1 version, hfi1_N device names,
# memlock) AND on a GPU being allocated: the vendor CUDA libfabric forces FI_HMEM
# and aborts without a visible GPU. For a GPU-free run use mpi-allreduce-cpu.sbatch.
#
# Sets NO PMIX_MCA_* override on purpose: it relies on the cluster default
# gds=hash from roles/slurm_isolation. A PMIX_ERR_FILE_OPEN_FAILURE here means
# that role change has not been applied to these nodes.
#   sbatch tests/mpi-allreduce.sbatch
set -eo pipefail
cd "$SLURM_SUBMIT_DIR"

if ! command -v module >/dev/null 2>&1; then
    for f in /etc/profile.d/lmod.sh /etc/profile.d/z00_lmod.sh /usr/share/lmod/lmod/init/bash; do
        [ -r "$f" ] && . "$f" && break
    done
fi
# Batch job shells are non-login, so the login profile that puts the shared
# modulefiles dir on MODULEPATH has not run. Source the managed snippet.
[ -r /etc/profile.d/z00-scc26-modulepath.sh ] && . /etc/profile.d/z00-scc26-modulepath.sh
module load openmpi/5.0.8
command -v mpicc >/dev/null || { echo "no mpicc after module load" >&2; exit 1; }

echo "== nodes =="; scontrol show hostnames "$SLURM_JOB_NODELIST"

src=$(mktemp --suffix=.c); bin=$(mktemp)
cat > "$src" <<'EOF'
#include <mpi.h>
#include <unistd.h>
#include <stdio.h>
int main(int argc, char **argv) {
  MPI_Init(&argc, &argv);
  int rank, size; char host[256];
  MPI_Comm_rank(MPI_COMM_WORLD, &rank);
  MPI_Comm_size(MPI_COMM_WORLD, &size);
  gethostname(host, sizeof host);

  /* Each rank contributes its rank; the SUM must equal size*(size-1)/2. */
  long contrib = rank, sum = 0;
  MPI_Allreduce(&contrib, &sum, 1, MPI_LONG, MPI_SUM, MPI_COMM_WORLD);
  long expected = (long)size * (size - 1) / 2;
  int ok = (sum == expected);

  printf("rank %d of %d on %s: allreduce sum=%ld expected=%ld %s\n",
         rank, size, host, sum, expected, ok ? "ok" : "MISMATCH");
  fflush(stdout);

  /* Every rank must agree the result is correct. */
  int all_ok = 0;
  MPI_Allreduce(&ok, &all_ok, 1, MPI_INT, MPI_LAND, MPI_COMM_WORLD);
  MPI_Finalize();
  if (rank == 0)
    printf("RESULT: %s (%d ranks)\n", (all_ok && size >= 2) ? "PASS" : "FAIL", size);
  return (all_ok && size >= 2) ? 0 : 1;
}
EOF
mpicc -O2 "$src" -o "$bin"
chmod 755 "$bin"

# Shared home makes the binary visible everywhere; sbcast + --preserve keeps it
# working even on node-local-only filesystems (and carries the executable bit).
runbin="/tmp/mpi-allreduce.${SLURM_JOB_ID}"
export runbin
sbcast --preserve --force "$bin" "$runbin"

echo "== srun + PMIx, MPI_Allreduce across ${SLURM_NTASKS} ranks =="
rc=0
srun --mpi=pmix -l "$runbin" || rc=$?

srun -N "$SLURM_NNODES" --ntasks-per-node=1 rm -f "$runbin"   # drop node-local copies
rm -f "$src" "$bin"
exit "$rc"
