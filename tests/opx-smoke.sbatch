#!/bin/bash
#SBATCH -J opx-smoke
#SBATCH -A phoenix
#SBATCH -q normal
#SBATCH -p compute
#SBATCH -N 2
#SBATCH --ntasks-per-node=1       # 1 rank/node => measures inter-node OPX bandwidth
#SBATCH --exclusive
#SBATCH -t 00:10:00
#SBATCH -o opx-smoke-%j.out
#
# CPU-only smoke test: confirm srun + PMIx + OPX moves data between two nodes at
# ~line rate (100 Gb OPA => ~11-12 GB/s) BEFORE wiring the fabric into HPL or any
# real benchmark. No container, no GPU: isolates fabric + OpenMPI + PMIx + OPX.
#   INV=cxl: sbatch tests/opx-smoke.sbatch
#
# Pin to specific nodes (e.g. keep off the controller cxl09) with:
#   sbatch --nodelist=cxl05,cxl07 tests/opx-smoke.sbatch
set -eo pipefail
cd "$SLURM_SUBMIT_DIR"

# Lmod may not be a shell function in a batch shell; source it if missing.
if ! command -v module >/dev/null 2>&1; then
    for f in /etc/profile.d/lmod.sh /etc/profile.d/z00_lmod.sh \
             /usr/share/lmod/lmod/init/bash; do
        [ -r "$f" ] && . "$f" && break
    done
fi

# openmpi/5.0.8 sets FI_PROVIDER=opx, OMPI_MCA_pml=cm, OMPI_MCA_mtl=ofi (also
# pulls gcc/13.4.0 + cuda/13.3). This is the same module real jobs will load, so
# the test exercises the production transport path rather than forcing env here.
module load openmpi/5.0.8
command -v mpicc >/dev/null || { echo "no mpicc after module load" >&2; exit 1; }

echo "== nodes =="; scontrol show hostnames "$SLURM_JOB_NODELIST"
echo "== transport env =="
echo "FI_PROVIDER=${FI_PROVIDER:-unset} OMPI_MCA_pml=${OMPI_MCA_pml:-unset} OMPI_MCA_mtl=${OMPI_MCA_mtl:-unset}"
echo "== opx provider (host) =="; fi_info -p opx | sed -n '1,6p' || true

src=$(mktemp --suffix=.c); bin=$(mktemp)
cat > "$src" <<'EOF'
#include <mpi.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
int main(int argc, char **argv) {
  MPI_Init(&argc, &argv);
  int r, n; MPI_Comm_rank(MPI_COMM_WORLD, &r); MPI_Comm_size(MPI_COMM_WORLD, &n);
  if (n < 2) { if (!r) fprintf(stderr, "need >= 2 ranks\n"); MPI_Finalize(); return 1; }
  size_t bytes = (size_t)1 << 24;         /* 16 MiB messages */
  int iters = 50;
  char *buf = malloc(bytes); memset(buf, 1, bytes);
  char name[MPI_MAX_PROCESSOR_NAME]; int nl; MPI_Get_processor_name(name, &nl);
  printf("rank %d on %s\n", r, name); fflush(stdout);
  MPI_Barrier(MPI_COMM_WORLD);
  double t = MPI_Wtime();
  for (int i = 0; i < iters; i++) {
    if (r == 0) {
      MPI_Send(buf, bytes, MPI_BYTE, 1, 0, MPI_COMM_WORLD);
      MPI_Recv(buf, bytes, MPI_BYTE, 1, 0, MPI_COMM_WORLD, MPI_STATUS_IGNORE);
    } else if (r == 1) {
      MPI_Recv(buf, bytes, MPI_BYTE, 0, 0, MPI_COMM_WORLD, MPI_STATUS_IGNORE);
      MPI_Send(buf, bytes, MPI_BYTE, 0, 0, MPI_COMM_WORLD);
    }
  }
  t = MPI_Wtime() - t;
  if (r == 0) {
    double gb = 2.0 * bytes * iters / 1e9;   /* round trip = 2x bytes per iter */
    printf("msg=%zuMiB iters=%d  %.2f GB/s  (%.1f Gb/s)\n",
           bytes >> 20, iters, gb / t, 8.0 * gb / t);
  }
  free(buf); MPI_Finalize(); return 0;
}
EOF
mpicc -O2 "$src" -o "$bin"
chmod 755 "$bin"

# No shared home/NFS: the binary built here exists only on this node. sbcast
# pushes it to node-local storage on every allocated node so srun can exec it.
# --preserve keeps the executable bit (without it the copy can land non-exec).
# (The OpenMPI 5.0.8 runtime libs must already be installed at the same path on
# each node -- per docs/14 the software stage was applied to all three.)
runbin="/tmp/opx-smoke.${SLURM_JOB_ID}"
export runbin
sbcast --preserve --force "$bin" "$runbin"

# Relies on the cluster default gds=hash (roles/slurm_isolation): the per-job
# /tmp + /dev/shm namespaces break PMIx's shmem2 store, so hash is set for every
# job. A PMIX_ERR_FILE_OPEN_FAILURE here means that role change isn't applied yet.

# Launch sanity (no MPI): confirms srun can place a task on every node and shows
# per-node $HOME presence and that the broadcast binary is executable there.
echo "== launch sanity (no MPI) =="
srun -l -N "$SLURM_NNODES" --ntasks-per-node=1 bash -c \
  'echo "$(hostname): home=$([ -d "$HOME" ] && echo y || echo NO) tmp=$([ -w /tmp ] && echo y || echo NO) bin=$([ -x "$runbin" ] && echo exec || echo NOEXEC)"'

echo "== srun + PMIx + OPX, 2 nodes =="
srun --mpi=pmix -l -N 2 --ntasks-per-node=1 "$runbin"

srun -N "$SLURM_NNODES" --ntasks-per-node=1 rm -f "$runbin"   # drop node-local copies
rm -f "$src" "$bin"
echo "Good: ~11-12 GB/s = OPX is working. Bad: ~1-2 GB/s = fell back to TCP/shm (wrong provider)."
