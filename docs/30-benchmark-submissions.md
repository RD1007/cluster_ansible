# 30 — HPL and HPL-MxP submission files

How to produce the benchmark files the committee asks for
(`scripts/submissions/instructions.md`) with the scripts in `scripts/submissions/`.

> **Status (2026-11-16): written and syntax-checked (`bash -n`) only, not yet run
> on the cluster.** The first run is also the test. Read its output and check the
> files against the "Checks" section before handing anything in.

## What gets submitted

`{N}` is the submission number, the first argument of every script.

| Benchmark | File | Contents | Written by |
|---|---|---|---|
| HPL | `cert-{N}-hpl.rslts` | HPL stdout + stderr | `cert-hpl.run` |
| | `cert-{N}-hpl.input` | the `HPL.dat` used | `cert-hpl.run` |
| | `cert-{N}-hpl.run` | the script that ran | `cert-hpl.run` (copies itself) |
| | `cert-{N}-hpl.tstamps` | start and end time, `TZ=America/Chicago` | `cert-hpl.run` |
| | `cert-{N}-configuration.txt` | the 17 system questions | `collect-config.sh` |
| HPL-MxP | `cert-{N}-hplmxp.rslts` | `hpl-mxp.sh` stdout + stderr | `cert-hplmxp.run` |
| | `cert-{N}-hplmxp.input` | the `hpl-mxp.sh` arguments | `cert-hplmxp.run` |
| | `cert-{N}-hplmxp.run` | the script that ran | `cert-hplmxp.run` (copies itself) |
| | `cert-{N}-hplmxp.tstamps` | start and end time | `cert-hplmxp.run` |

Each `.run` file is the script exactly as it ran, with comment lines at the end
recording the resolved values (hosts, N, NB, grid, binary path, launch node, date).
For HPL-MxP it also includes the per-rank wrapper `mxp-rank.sh`. The committee can
read the whole launch from that one file.

## Configurations

These are the best validated results in this repo. The scripts' defaults are set
to them:

| | HPL | HPL-MxP |
|---|---|---|
| Nodes | cxl05 + cxl07 | cxl07 |
| Binary | AMD Zen HPL 2024_10_08 (HPL 2.3, static AOCL-BLIS) | NVIDIA HPC-Benchmarks 26.02.04 `hpl-mxp.sh` (bare metal) |
| MPI | Open MPI 5.0.8, libfabric OPX (CUDA-free `libfabric-cpu`) | Open MPI 5.0.8 + `nccl-opx`, system NCCL 2.31.2 |
| Ranks | 4 (1 per socket × 96 OpenMP threads), `numactl --localalloc` | 4 (1 per GPU), bound to the GPU's NUMA node |
| Problem | N=400128 NB=384, P×Q = 2×2 | N=284672 NB=2048, 2×2, FP16 (`--sloppy-type 2`) |
| Tuning | PFACT Crout, NBMIN 4, NDIV 2, RFACT Right, BCAST 7, DEPTH 1, SWAP mix | NVIDIA sample FP16 flags + `--fill-device 1` (`MXP_EXTRA`) |
| Expected | 26.15 TFLOPS, ~27 min | 563 TFLOPS at 450 W (542 without `--fill-device`); 500 W not measured yet |
| Source | [docs/17](17-multinode-hpl.md) | `CLAUDE.md` "HPL-MxP", `scripts/hpl-mxp/hpl-mxp.sbatch` |

Why these:
- **HPL uses CPUs only.** SCC26 follows the Top500 rules. Those rules exclude FP64
  emulation (Ozaki), and native FP64 on the RTX PRO 6000s is ~5.5 TF per node
  ([docs/18](18-hpl-ansible.md)), far below the CPUs.
- **HPL leaves out cxl09.** The AMD binary needs identical nodes, and cxl09's
  EPYC 9355 has 64 cores to the others' 192. The three-node route is
  `scripts/hpl-hetero/`, which hasn't been run on these nodes.
- **HPL runs at N≈400k, not full memory.** Full memory would take ~75 min for an
  expected 1–3% gain, about the size of run-to-run noise. This was a team decision.
- **HPL-MxP runs on one node for now.** Two nodes (cxl05 + cxl07) haven't been
  tested yet. The earlier cross-node hang wasn't DMA-buf: remote ranks had a
  1024 open-file limit (each rank now raises its own), and cxl09's second NIC
  (`hfi1_1`, firmware 12.0.3) is faulty, so cxl09 stays out until it's replaced.
  Keep `FI_HMEM_CUDA_USE_DMABUF=1`: with `FI_OPX_HFISVC=1` it is required, and
  with it off GPU transfers are silently corrupted.
- **FP16 is the lowest precision allowed.** The HPL-MxP rules don't accept FP8,
  and the script refuses `--sloppy-type` in `MXP_EXTRA`.

## Running

Run on a compute node. The scripts launch with `mpirun` over ssh to `HOSTS`. They
also work inside a Slurm allocation that holds those nodes (`salloc -N 2 -w
cxl05,cxl07 --exclusive`), since `mpirun -H` stays within it. Work in a
directory **every node sees at the same path**: your home (`/shared/home/<user>`,
served by the NUC) or `/projects` (served by cxl09).

```bash
REPO=~/cluster_ansible                     # a checkout of this repo
mkdir -p ~/submissions/run-1 && cd ~/submissions/run-1

# HPL on cxl05 + cxl07 (launch from cxl05 or cxl07), ~27 min
bash $REPO/scripts/submissions/cert-hpl.run 1
CLUSTER_NAME="Team Phoenix" PEAK_WATTS=<from the PDU> \
    bash $REPO/scripts/submissions/collect-config.sh 1

# HPL-MxP on cxl07 (launch from cxl07)
bash $REPO/scripts/submissions/cert-hplmxp.run 1
```

For a new attempt, use a new number. The scripts refuse to overwrite an existing
`cert-{N}-*.rslts`.

### Before a run

- **Nodes idle.** `uptime` and
  `nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv` on
  every node in `HOSTS`. `cert-hplmxp.run` refuses GPUs that are in use; for CPU
  load you have to check yourself. Don't start over someone else's job.
- **GPU power limit at 500 W** (`nvidia-smi --query-gpu=index,power.limit --format=csv`).
- **Binaries in place:**
  - AMD `xhpl` at `/projects/apps/amd-hpl/xhpl` (vendor EULA, not in git; see
    [docs/17](17-multinode-hpl.md) for the download). Or set `AMD_HPL_DIR`, for
    example `~/amd-hpl` while cxl09/`/projects` is down.
  - HPC-Benchmarks under `/apps/nvidia-hpc-benchmarks/26.02.04`
    (`scripts/hpl-mxp/install.sh`). `/apps` (→ `/projects/apps`) is now served by
    the NUC and is `root:phoenix 2770` with root_squash: install and run as a
    `phoenix` member (`sshi77`), inside a Slurm job (`salloc -w cxl07`) so
    `pam_slurm_adopt` lets you onto the node.
  - `cert-hplmxp.run` reads `hpl-ansible/tools/hplgen.py` from the repo checkout it
    is run from, or from `HPLGEN`. It pipes that file to each node over ssh to work
    out that node's `--gpu-affinity/--cpu-affinity/--mem-affinity`.
- **PDU** ready to watch. `PEAK_WATTS` is the highest wall power (nodes **and**
  switch) during the HPL run, and nothing on the nodes can measure it. The limit is
  10,000 W.

## What the scripts do

`cert-hpl.run` follows the committee's example and adds a few steps:
1. Works out the grid from `HOSTS` (2 ranks per node; squarest P ≤ Q) and checks
   that N is a multiple of NB and that `xhpl` exists.
2. Loads `openmpi/5.0.8 libfabric-cpu`, pins `OMPI_MCA_mca_base_component_path`
   (PRRTE/external PMIx rewrites it), and forwards `PATH`, `LD_LIBRARY_PATH`,
   `OMPI_MCA_*` and `FI_*` to the remote ranks. ssh carries no environment.
3. Checks that every host sees the run directory.
4. Writes `HPL.dat`, then copies it to `.input` and itself to `.run`.
5. Writes the start time, runs `mpirun ... numactl --localalloc xhpl &> .rslts`,
   appends the end time.
6. Prints the result line and fails if mpirun failed or no `PASSED` appears.

`cert-hplmxp.run`:
1. Sets up the environment the way `scripts/hpl-mxp/hpl-mxp.sbatch` does: `env.sh`,
   `openmpi/5.0.8`, `nccl-opx`, the component path, and
   `NCCL_PATH=/usr/lib/x86_64-linux-gnu`. The NCCL bundled with HPC-Benchmarks has
   no sm_120 code: without the system NCCL, the run "finishes" and then fails the
   residual check.
2. On each host: checks the run directory, refuses busy GPUs, prints the driver,
   power limit and temperature, and works out the GPU/CPU/NUMA affinity there
   (core numbers differ between cxl05/07 and cxl09).
3. Writes `mxp-rank.sh`. Each rank raises its open-file limit (OPX + CUDA IPC use up
   the default 1024) and execs `hpl-mxp.sh` with its own node's affinity.
4. `.input` is a single line, the `hpl-mxp.sh` arguments plus the affinity, as in the
   committee's example. If the nodes' affinities differ, it has one line of
   arguments and then one line per node.
5. Writes the timestamps around `mpirun --bind-to none`, prints the
   `HPL MxP Result` block, fails without `PASSED`, and greps the iteration count
   for you to check.

`collect-config.sh` reads, over ssh from `HOSTS` (default cxl05,cxl07, the HPL
nodes):

| Field | Source |
|---|---|
| 1 Cluster name, 12 peak power | `CLUSTER_NAME`, `PEAK_WATTS` (required) |
| 2 Model, 3 Vendor | `sudo -n dmidecode -s system-product-name / system-manufacturer`; override with `SYSTEM_MODEL`, `VENDOR` |
| 4 Node count | number of `HOSTS` |
| 5–7 CPU, sockets, cores/socket | `lscpu` |
| 8 Speed | sysfs `base_frequency`, else nameplate base (9655: 2600 MHz, 9355: 3550 MHz) |
| 9–11 Accelerators | "none used" (CPU-only HPL), plus the GPUs found; `ACCEL_NOTE` overrides |
| 13 Cores | sockets × cores per node, and total |
| 14 OS | `/etc/os-release` + kernel |
| 15 Interconnect | fixed text (Cornelis CN5000 Omni-Path, OPX); `INTERCONNECT` overrides |
| 16 Memory | DDR (NUMA nodes with CPUs) + CXL listed separately |
| 17 HPL origin | fixed text (AMD Zen HPL + Open MPI 5.0.8/OPX); `HPL_ORIGIN` overrides |

If a value differs between nodes, the field lists it per node, for example
memory: 755 GiB on cxl05 vs 1.48 TiB on cxl07.

## Checks before submitting

- **HPL:** `.rslts` has a `WR...` result line and `PASSED`. The `.tstamps` start and
  end times bracket the `HPL_pdgesv() start/end time` lines, and `.input` matches the
  "parameter values" echoed at the top of `.rslts`.
- **HPL-MxP:** `PASSED` (scaled residual ≤ 16) **and** the iterative refinement
  takes ≤ 50 iterations. Otherwise the run doesn't count. Look at the GFLOPS line
  marked "The HPL-MxP performance to report". The `LU GFLOPS` line isn't the score.
- **Configuration:** read every line. Fill in model and vendor by hand if
  `dmidecode` gave nothing useful, and check that the power figure is the PDU peak
  during *this* HPL run.
- The `.run` trailer records what actually ran; check it against what you meant to
  run.

## Overrides

| Script | Variables |
|---|---|
| `cert-hpl.run` | `HOSTS` (cxl05,cxl07), `N` (400128), `NB` (384), `AMD_HPL_DIR` (/projects/apps/amd-hpl) |
| `cert-hplmxp.run` | `HOSTS` (cxl07), `GPN` (4), `N` (284672), `NB` (2048), `NPROW`/`NPCOL`, `MXP_PREFIX`, `MXP_EXTRA`, `MXP_DMABUF`, `HPLGEN` |
| `collect-config.sh` | `CLUSTER_NAME`, `PEAK_WATTS`, `HOSTS`, `SYSTEM_MODEL`, `VENDOR`, `INTERCONNECT`, `HPL_ORIGIN`, `ACCEL_NOTE` |

Multi-node HPL-MxP (validated 2026-11-16, cxl05+cxl07, 1449.7 TF, see below):
`HOSTS=cxl05,cxl07 N=401408 bash cert-hplmxp.run 6`. Across nodes the script uses
NCCL for the panel broadcast (`--use-mpi-panel-broadcast 0`): Open MPI's `MPI_Bcast`
of GPU buffers over OPX runs ~60× slower than on one node, which made the first
two-node attempt crawl. The job must also `module load slurm/26.05.6` (mpirun starts
the second node with `srun`) and `module use ~/modulefiles` for `nccl-opx`. Size N for the smallest
node: each rank's FP64 share (8·N²/ranks bytes) must fit ~80% of its DDR NUMA
node (189 GiB on cxl05/07 since the DIMM swap; 94 GiB on cxl09). 8 ranks on
cxl05+cxl07 gives N ≈ 401k (401408 = 196·2048). Run `verify` 4+4 and a two-node
`all_reduce_perf` first (CLAUDE.md test ladder), and load `nccl-opx`.

## Open items

- First run on the cluster still needed; it may need fixes.
- Multi-node HPL-MxP: next is cxl05 + cxl07 (both NICs healthy), after the NCCL
  plugin is rebuilt into the new `/apps`. Not with cxl09 until its `hfi1_1` card is
  replaced.
- `/apps` moved to the NUC on 2026-11-16 and is being rebuilt (Open MPI, modules,
  libfabric-cpu, then HPC-Benchmarks and the NCCL plugin). HPL-MxP can't run until
  HPC-Benchmarks is installed there.
