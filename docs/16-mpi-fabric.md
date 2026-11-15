# 16 — MPI over the Omni-Path fabric (GPU vs CPU libfabric)

The cxl nodes carry Cornelis Omni-Path HFIs driven by the `hfi1` kernel module
and the `opx` libfabric provider. OpenMPI (`/apps/openmpi/5.0.8`) runs over it
via `pml=cm` → `mtl=ofi` → `FI_PROVIDER=opx`. This note covers how to run jobs
on it and how the two libfabric builds are selected.

## The two libfabric builds

OpenMPI links `libfabric.so.1` by soname, so the provider can be swapped at run
time purely through `LD_LIBRARY_PATH` — no OpenMPI rebuild needed.

| Build | Path | Selected by | Use for |
|-------|------|-------------|---------|
| Vendor **CUDA** libfabric | system default (ldconfig) | `module load openmpi/5.0.8` | GPU jobs |
| **CPU-only** libfabric (`--without-cuda`) | `/apps/libfabric-nocuda` | also `module load libfabric-cpu` | CPU-only jobs |

The vendor CUDA `opx` provider forces `FI_HMEM` and **aborts at init unless a GPU
is visible** (`cudaHostAlloc` → `cudaErrorNoDevice`). The `--without-cuda` build
has no HMEM path, so it runs with no GPU allocated. Both are built/managed by
`roles/libfabric_cpu` (CPU build, head node) and the vendor stack (CUDA build).

## GPU jobs (default)

Load only `openmpi` and **allocate a GPU**:

```bash
#SBATCH --gres=gpu:<N>        # required — the CUDA opx provider needs a visible GPU
module load openmpi/5.0.8
srun --mpi=pmix ./your_app
```

The `openmpi` module already exports `FI_PROVIDER=opx`, `OMPI_MCA_pml=cm`,
`OMPI_MCA_mtl=ofi`, and `FI_HMEM_CUDA_USE_GDRCOPY=0` (GDRCopy/gdrdrv is not yet
verified; without this the CUDA provider aborts with "GDRCopy cannot be used").

## CPU-only jobs

Load `libfabric-cpu` **after** `openmpi`, and request **no GPU**:

```bash
# no --gres=gpu line
module load openmpi/5.0.8 libfabric-cpu
srun --mpi=pmix ./your_app
```

`libfabric-cpu` prepends `/apps/libfabric-nocuda/lib` to `LD_LIBRARY_PATH` so
`libfabric.so.1` resolves to the CUDA-free `opx` build.

## Rules of thumb

- **Order matters**: `libfabric-cpu` must load *after* `openmpi` so its lib dir
  wins on `LD_LIBRARY_PATH`.
- **Never load `libfabric-cpu` for GPU jobs** — you lose CUDA/HMEM awareness.
- Batch job shells are non-login; the reference templates source
  `/etc/profile.d/z00-scc26-modulepath.sh` to get the shared modulefiles on
  `MODULEPATH`. Copy that pattern in your own scripts.
- Working references: `tests/mpi-allreduce.sbatch` (GPU) and
  `tests/mpi-allreduce-cpu.sbatch` (CPU). Both pass across cxl05/07/09.

## Confirming which build is active

```bash
echo "$LD_LIBRARY_PATH" | tr : '\n' | grep libfabric   # CPU jobs show /apps/libfabric-nocuda/lib first
fi_info -l | grep opx                                   # opx present either way
```

## What makes `opx` work (roles/opa fabric fixes)

Applied by `make opa` (`roles/opa/tasks/fabric_fixes.yml`), serialized with a
per-node reboot. Each node should show all four after a deploy:

1. **Driver version** — the opxs DKMS package ships `MVERSION=0scm`, which the
   `opx` HMEM gate reads as `< 10.14` and refuses. Patched to `10.14`, rebuilt.
   Verify: `cat /sys/module/hfi1/version` → `10.14`.
2. **Device names** — the stock rdma-core udev rule renames HFIs to PCI names
   (`opap49s0`); `opx` hardcodes the kernel names. A udev `NAME_KERNEL` rule
   keeps them. Verify: `ls /sys/class/infiniband` → `hfi1_0 hfi1_1`.
3. **Locked memory** — `opx` mmaps an ~8 MB eager-receive buffer at init and
   fails under the default memlock cap. Set unlimited. Verify: `ulimit -l`.
4. **PMIx** — cluster-default `gds=hash` (`roles/slurm_isolation`) so ranks
   federate under `srun --mpi=pmix`.

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `unknown module openmpi/5.0.8` in a job | non-login shell, no `MODULEPATH` | source `/etc/profile.d/z00-scc26-modulepath.sh` |
| opx aborts with `cudaError 100` / no device | CUDA libfabric with no GPU | add `--gres=gpu:N`, or use `libfabric-cpu` |
| `GDRCopy cannot be used` | gdrdrv not verified | ensure `FI_HMEM_CUDA_USE_GDRCOPY=0` (set by `openmpi` module) |
| memlock / `EAGAIN` at init | memlock cap too low | re-run `make opa`; check `ulimit -l` |
| node `down` after a fabric-fix reboot | Slurm flags unexpected reboots | `scontrol update nodename=<n> state=resume` |
