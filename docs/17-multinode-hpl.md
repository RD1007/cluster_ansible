# 17 — Multi-node HPL (AMD Zen HPL over Omni-Path)

Scale-out CPU HPL across the cxl EPYC 9655 (Zen 5) nodes using AMD's prebuilt
**AMD Zen HPL** binary (statically linked AOCL-BLIS) under the host OpenMPI 5.0.8
+ CUDA-free `opx` fabric stack from [16 — MPI over the Omni-Path fabric](16-mpi-fabric.md).

## Result

| Run | N | Config | TFLOPS | Scaling |
|-----|---|--------|--------|---------|
| Single node (AMD binary) | 200k | 1 node, 2×96 | 13.20 | 1.00× |
| 2-node, untuned (BCAST=2) | 400k | 2×2 | 18.05 | 1.37× |
| 2-node sweep best | 200k | 2×2, BCAST=7 | 24.14 | — |
| **2-node, tuned** | **400 128** | **2×2, BCAST=7, DEPTH=1** | **26.15** | **1.98× = 99%** |

`WRC17R2C4o  400128  384  2  2  1633.06s  2.6152e+04 ... PASSED` (residual 3.2e-3).
26.15 TFLOPS is 81.9 % of 2-node nameplate Rpeak — the same efficiency as single
node, so the fabric added essentially no loss.

## Node selection

Only **cxl05 + cxl07** are used: both expose 192 cores to Slurm. **cxl09 is
excluded** — it is the ctld/login/NFS head and presents only 64 cores, so a
3-node grid would be ragged and bottlenecked by the small node. HPL wants a
uniform, roughly square grid; scale `-N` only across homogeneous 192-core nodes.

## Why BCAST=7 (the whole ballgame)

The untuned default (BCAST=2, 2-ring) scaled to only 68 %, with a tell-tale
per-step oscillation (≈13.5k / 26.5k GFLOPS alternating): half the steps stalled
waiting on the panel broadcast crossing the fabric.

With **row-major** process mapping and 1 rank/socket, each process *row* of the
2×2 grid lands within a single node (ranks 0,1 → cxl05; ranks 2,3 → cxl07).
HPL's panel broadcast runs **along the row**, so `BCAST=7` (AMD's Hybrid
ShMem/Ibcast, designed for ranks sharing a node) keeps it in shared memory;
only the column-wise row-swaps cross `opx`. That removed the stall and took
scaling from 68 % → 99 %.

Other findings (sweep, N=199680):
- `BCAST`: **7 (24.1k)** > 6 Ibcast (22.0k) > 4 long (21.3k) > 2 default (~18k).
- **1 rank/socket × 96 threads** beats 2 ranks/socket × 48 threads (21.6k) —
  AMD's threaded BLIS is more efficient full-width than more, smaller ranks.
- `DEPTH=1` beats `DEPTH=2` (20.7k). A 4×2 grid is pathologically slow (the P=4
  dimension spans both nodes); keep the grid square.
- Keep the single-node winners: NB=384, PFACT=Crout, NBMIN=4, NDIV=2,
  RFACT=Right, SWAP=2, and `numactl --localalloc` so ranks never touch the CXL
  tiers (CXL only dilutes DDR bandwidth).

## Reproduce

The AMD binary is **not in git** (vendor EULA). Stage it on shared storage so
every node sees the same `xhpl`:

```bash
# on a cxl node, into NFS-shared home or /projects
cd /shared/home/$USER
curl -fsSLO https://download.amd.com/developer/eula/amd-zen-hpl-2024_10_08.tar.gz
tar xzf amd-zen-hpl-2024_10_08.tar.gz
mv amd-zen-hpl-2024_10_08 amd-hpl            # xhpl sha256 cd460c53...dd81491
```

Then, from the `hpl-ansible` dir, run the tuned launcher and/or the sweep
(both take `AMD_HPL_DIR`, default `$HOME/amd-hpl`):

```bash
AMD_HPL_DIR=/shared/home/$USER/amd-hpl sbatch tests/cxl/amd-hpl-multinode.sbatch        # tuned max-N run
AMD_HPL_DIR=/shared/home/$USER/amd-hpl sbatch tests/cxl/amd-hpl-multinode-sweep.sbatch  # re-tune BCAST/grid/depth
```

`amd-hpl-multinode.sbatch` derives a near-square grid and a ~80 %-DDR `N` from
`$SLURM_NNODES` (2 nodes → 2×2, N≈400k); pass an explicit `N` as `$1` to override.
It loads `openmpi/5.0.8 libfabric-cpu`, writes `HPL.dat` with the tuned
parameters, and launches 1 rank/socket × 96 threads via `mpirun` (which launches
inter-node cleanly inside the Slurm allocation — no `srun --mpi=pmix` needed,
though that path also works per doc 16).

## Relationship to the single-node autotuner

The container-based autotuner (`tests/cxl/cpu.sbatch`, `tools/hplgen.py`) builds
and tunes a *netlib* HPL for a single node (best 12.69 TFLOPS). The AMD binary is
faster (13.20 single / 26.15 two-node) and is the competition path now that it is
permitted; the autotuner remains the reference/fallback and for DGEMM/BLAS
comparison.

## Submission run

`scripts/submissions/cert-hpl.run` runs this configuration (N=400128) and writes
the committee's `cert-{N}-hpl.*` files; see [docs/30](30-benchmark-submissions.md).
