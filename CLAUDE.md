# CLAUDE.md — working on the SCC26 CXL cluster

This repo (`github.com/RD1007/cluster_ansible`, branch `main`) is the **source of
truth** for how cxl05/cxl07/cxl09 are configured. A change that only exists on a
node is drift: it will be lost on the next rebuild and confuses the next person.

## Golden rules

1. **No reboots, ever, without explicit permission** from the user. That includes
   playbook flags/handlers that reboot. **Never touch BIOS** (NPS, power, etc.).
2. **Don't disturb other people's work.** Before using a node's GPUs, run
   `nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv`
   and `uptime`. If something is running, leave that node alone (read-only only)
   and ask. Never kill or renice processes you didn't start.
3. **Change the repo, not the node.** Config under `/etc`, modulefiles, packages,
   services: edit the role/template/inventory here, then apply with Ansible.
   Files on nodes saying "Managed by Ansible" must never be hand-edited.
   If something truly must be done by hand first (debugging, emergency), write
   it down and fold it back into a role in the same session or open an issue.
4. **Ask before outward-facing or hard-to-reverse actions**: applying playbooks
   (other than `--check --diff` / read-only audits), restarting daemons, editing
   anything in `/etc`, pushing to GitHub.
5. Don't "fix" Slurm problems unless asked — Slurm is not yet in use (see below);
   most work runs manually with `mpirun`.

## Git workflow (keeping GitHub authoritative)

- `git fetch && git status` before starting; never assume the local tree is current.
- Work on a branch (`fix/<topic>`, `feat/<topic>`), never commit straight to `main`.
- Commit the repo change together with a note of what was verified on the nodes
  (command + result) in the commit message or the relevant `docs/NN-*.md`.
- Push and open a PR with `gh pr create`; merge after review. Only push/commit
  when the user asks.
- Don't commit secrets (`.env*` other than `*.example`), large tarballs
  (`*.tar.gz`, `*.tar.xz` — put them in `/projects` or `make cache-sources`),
  or raw benchmark output (`results/` is untracked on purpose; summarize
  results into `docs/` instead).
- When you find drift (node differs from repo), either encode it in a role or
  revert the node — and say which in the PR.

## Topology and access

| Host | Role | Notes |
|---|---|---|
| `brainard-6` (NUC, `gatech@10.0.0.1`, alias `cxl-admin`) | gateway / Ansible transport | reach all nodes from here |
| cxl05 (`10.0.0.5`, `cxl105-eth`) | compute, 4 GPUs, **OPA fabric manager** (`opafm`) | 2×96 cores |
| cxl07 (`10.0.0.7`) | compute, 4 GPUs | 2×96 cores |
| cxl09 (`10.0.0.9`) | compute, 4 GPUs, Slurm controller, **NFS server** | 2×32 cores |

All nodes: Ubuntu 26.04.1, kernel 7.0.0-43, NVIDIA 610.57.04, 4× RTX PRO 6000
Blackwell (sm_120), CUDA 13.3 (`/usr/local/cuda` → 13.3; plain `nvcc` on PATH
may be Ubuntu's 12.4 — use `/usr/local/cuda-13.3/bin/nvcc`), Cornelis OPX
12.4.1.0.2 (hfi1 10.14, `use_bulksvc=Y`, `iommu=pt`), libfabric-cuda 2.0.0
(`/usr/lib/libfabric.so.1.31.0`), GDRCopy 2.6, NCCL 2.31.2. NUMA: NPS4-style
(8 populated NUMA nodes; each GPU is local to one NUMA node).

The nodes are **not identical** (checked with `dmidecode -t memory` and `numactl -H`):

| Node | CPU | DIMMs | DDR (8 NUMA nodes) | CXL (nodes 8, 9) |
|---|---|---|---|---|
| cxl05 | EPYC 9655, 24 cores/NUMA | 24 × 64 GB 2R DDR5-6400 (swapped 2026-11-16) | 1.48 TiB (8 × 189) | 2.95 TiB |
| cxl07 | EPYC 9655, 24 cores/NUMA | 24 × 64 GB 2R DDR5-5600 | 1.48 TiB (8 × 189) | 0.98 TiB |
| cxl09 | EPYC 9355, 8 cores/NUMA | 23 × 32 GB DDR5-5600 (swapped 2026-11-16, 1 slot empty) | 1.2 TiB total; 94 GiB/NUMA (63 on node 0) | 0.49 TiB |

GPUs sit on NUMA nodes 2, 3, 6, 7 on every node, but the **core numbers differ**
(GPU0: cores 48-71 on cxl05/07, 16-23 on cxl09). Never reuse one node's CPU
affinity on another. Each card is a Version I single-port SuperNIC (PCI subsystem
`0x0001`): traffic is on **port 2**; port 1 always reads DOWN/Offline, which is
normal (Fabric Installation Guide 5.1 p87; Maintenance Guide 4.2 p58).

```bash
# From the laptop (bigbang0 is retired; the NUC is the jump host):
ssh gatech@10.0.0.1                 # NUC
ssh gatech@10.0.0.1 ssh cxl09       # one-shot command on a node
```

Node-to-node SSH as `gatech` works (needed by `mpirun`). If you see
"Host key verification failed", verify the fingerprint against the NUC's
trusted entry (`ssh-keygen -F 10.0.0.X | ssh-keygen -lf -` on the NUC) before
adding it — never use `StrictHostKeyChecking=no`.

Shared storage (NFS from cxl09): `/projects` (and `/apps` → `/projects/apps`),
`/srv/cxl/home`, `/srv/cxl/utilities`. Homes are currently **local** per node,
so binaries built in `~` must be copied to the same path on other nodes — or
build under `/projects` instead.

## Applying configuration with Ansible

Run from this repo on the laptop. The current transport inventory is
`inventories/cn5000` (goes through the NUC via `scripts/ssh-via-nuc.py`);
`INV=cxl` is the older bigbang0-based inventory.

```bash
make check                                   # lint + syntax, no nodes touched
ansible-playbook -i inventories/cn5000 playbooks/cn5000_audit.yml   # read-only
# Always preview first, then apply only with user approval:
ansible-playbook -i inventories/cn5000 playbooks/<pb>.yml --check --diff --limit cxl09
ansible-playbook -i inventories/cn5000 playbooks/<pb>.yml --limit cxl09
```

`make help` lists all targets. Sudo on nodes is passwordless for `gatech`
(`ansible_become_exe: /usr/bin/sudo.ws`).

## Running code without Slurm (current method)

Slurm is **not usable yet**: nodes register as `inval` because NVML GPU
affinity (one NUMA node) doesn't match socket boundaries under
`gres.conf AutoDetect=nvml`. Launch manually with `mpirun` from a node.

```bash
source /etc/profile.d/lmod.sh
module use /apps/modulefiles
module load cuda/13.3 openmpi/5.0.8          # + nccl-opx for NCCL jobs

# REQUIRED for GPU buffers over OPX: PRRTE/external PMIx rewrites the MCA
# component path, so ranks silently fall back to the `null` accelerator and
# OPX memcpy's GPU pointers -> SIGSEGV in fi_opx_hfi1_do_dput.
export OMPI_MCA_mca_base_component_path=/apps/openmpi/5.0.8/lib/openmpi

mpirun -np 2 -H cxl07:1,cxl09:1 \
  -x OMPI_MCA_mca_base_component_path -x LD_LIBRARY_PATH -x PATH \
  --mca pml cm --mca mtl ofi -x FI_PROVIDER=opx \
  ./my_app
```

Sanity check that the CUDA accelerator is active inside ranks:
`mpirun -np 1 ompi_info | grep accelerator` must show `cuda`, not only `null`.

Pick nodes that are idle (rule 2). Prefer one rank per GPU, bound to the
GPU's NUMA node (`nvidia-smi topo -m` shows CPU/NUMA affinity).

## Working with the GPUs (lessons from 2026-11-16)

GPU job failures here were silent or misleading; check these first.

- **CUDA accelerator must be active in the ranks.** Without the component-path
  export above, Open MPI picks the `null` accelerator, passes GPU buffers to OPX
  without a memory registration, and OPX treats them as host memory: intra-node
  rendezvous `memcpy`s a device pointer (crash chain `fi_opx_shm_poll_many` →
  `fi_opx_hfi1_rx_rzv_cts` → `fi_opx_hfi1_do_dput` → libc memcpy). The SIGSEGV
  shows `Signal code: (-6)` (SI_TKILL). Same cause made `--mca btl smcuda` report
  "component not found". `ompi_info` run directly lists `cuda` either way; only
  `mpirun -np 1 ompi_info` shows what ranks see.
- **Don't use the NCCL bundled with NVIDIA HPC-Benchmarks 26.02.04**
  (`cuda13/lib/nccl/libnccl.so.2.29.2`): it has SASS for sm_80/90/100 only and
  no PTX, so on sm_120 every launch fails with `named symbol not found`.
  HPL-MxP does not stop on it — NCCL broadcasts silently don't happen, the run
  "completes" and fails the residual check (~8e9, refinement stuck at ~1.0).
  Use the system NCCL 2.31.2 (has sm_120): `export NCCL_PATH=/usr/lib/x86_64-linux-gnu`
  (honoured by `hpc-benchmarks-gpu-env.sh`). Check any CUDA library with
  `cuobjdump --list-elf/--list-ptx <lib> | grep -o 'sm_[0-9]*' | sort -u`.
- **Raise the open-file limit** for GPU MPI jobs: the soft limit is 1024 and OPX
  with CUDA IPC exhausts it ("Too many open files" abort). `ulimit -n "$(ulimit -Hn)"`.
- **Keep DMA-buf on** (`FI_HMEM_CUDA_USE_DMABUF=1`, set by `nccl-opx`). With
  `FI_OPX_HFISVC=1` it is required (libfabric PR #13054); with it off, GPU
  transfers are silently corrupted. The cross-node hang with ≥2 ranks per node
  (`cuMemGetHandleForAddressRange failed: CUDA_ERROR_OPERATING_SYSTEM`) was the
  1024 open-file limit on remote ranks (each DMA-buf export is an fd) — fixed by
  raising `ulimit -n` inside each rank — plus cxl09's faulty `hfi1_1` card.
- **cxl09 `hfi1_1` (Slot10, serial 0x0276, node GUID d006:6a01:0100:0276) is
  faulty**: firmware 12.0.3.0.40 (others 12.4.0), its SDMA engines stick in
  `s10_HwStartUpHaltWait` at boot, and three firmware updates timed out
  (logs in the team's `nic_crash_logs/`). Socket-1 GPU traffic through it hangs.
  Leave cxl09 out of GPU multi-node runs (or `FI_OPX_HFI_SELECT=0` there) until
  the card is replaced.
- **Keep homes in sync** for multi-node runs: `hplgen.py`, launch scripts and test
  binaries must exist at the same `~/…` path on every node.
- **Don't trust a finished run, check validity.** HPL-MxP counts only if the
  backward error is ≤ 16 and refinement takes ≤ 50 iterations.

Reproducers and tools on the nodes (copy to the other nodes' homes as needed):
`cxl05:~/mxp-test/bcast-test/verify.cu` (byte-exact GPU-buffer `MPI_Bcast` from
every root + ring `MPI_Sendrecv`, 4 KiB–1 GiB; build with
`/usr/local/cuda/bin/nvcc -O2 -arch=sm_120 -ccbin /apps/openmpi/5.0.8/bin/mpicxx`,
run each rank through `rank.sh`, which sets `CUDA_VISIBLE_DEVICES` per local rank
like `hpl-mxp.sh`), `cxl05:~/mxp-test/nccl-tests` (built against NCCL 2.31.2;
run with all GPUs visible — nccl-tests picks GPU = local rank), and
`~/mxp-test/run-manual.sh` + `~/mxp-test/shim/{srun,scontrol}` to run
`scripts/hpl-mxp/hpl-mxp.sbatch` without Slurm
(`NODES=2 HOSTS=cxl05,cxl09 ./run-manual.sh`).

Debugging tips that worked: `libfabric.so.1.31.0` is not stripped, so map
backtrace offsets with `nm -n --defined-only -C`; the libfabric source is on the
nodes (`/usr/src/libfabric-2.0.0-2195`, package `libfabric-src-cuda`);
`FI_LOG_LEVEL=warn` (or `info` with `FI_LOG_SUBSYS=core,mr`) and
`--mca accelerator_base_verbose 100` show the memory-type decisions.

### HPL-MxP (single node, 4 GPUs at 450 W; the cap is 500 W since 2026-11-16)

- Validated: cxl05 N=200704 NB2048 2×2 → **442 TF** (LU 979 TF), cxl07
  N=284672 NB2048 2×2 → **542 TF** (LU 1072 TF), **563 TF with `--fill-device 1`**
  (now in the defaults). N is capped by the FP64 copy of A in the one DDR NUMA
  node each rank is bound to; a two-node job is sized by its smallest node.
  cxl05's 442 TF was with its old 94 GiB NUMA nodes.
- **Two nodes (cxl05 + cxl07), 2026-11-16, 600 W:** N=401408 NB2048 2×4 →
  **1449.7 TF** (LU 2583 TF, 2 refinement iterations, backward error 3.5e-4).
  Single node at 600 W: cxl05 612.3 TF, cxl07 602.5 TF.
- **Across nodes use NCCL for the panel broadcast** (`--use-mpi-panel-broadcast 0`,
  now the default when the job has >1 node). Open MPI's `MPI_Bcast` of GPU buffers
  over OPX is ~60× slower than on one node (0.78 vs 49 GFLOPS in HPL-MxP's own
  stats; a 4+4 `verify` takes >10 min), although MPI point-to-point is fast (23 GB/s
  GPU→GPU across nodes, 40 GB/s host→host, 50+ GB/s GPU→GPU within a node).
- Iterative refinement is a big share of the score (≈ the LU time).
  `--call-dgemv-with-multiple-threads 1` made it 4× slower — keep 0.
- `hpl-mxp.sbatch` now applies the component path, system NCCL and `ulimit -n`
  itself, and works out CPU/NUMA affinity on each node (set `AFF` to force one).
- Size N on (or launch from) the smallest node in the job, or set `NS` explicitly.

## Test ladder (run in order; stop at the first failure)

1. **Node health**: `nvidia-smi`, `fi_info -p opx`, `cat /sys/class/infiniband/*/ports/*/state` (ACTIVE).
2. **Stack parity across nodes**: compare kernel, driver, `dpkg -l | grep -E 'opxs|opa-|libfabric|gdrcopy|libnccl|cuda-toolkit'`,
   `md5sum /usr/lib/libfabric.so.1`, `/sys/module/hfi1/parameters/use_bulksvc`. All three must match.
3. **Host MPI over OPX**: OSU `osu_bw` host-to-host, 2 nodes.
4. **GPU MPI over OPX**: `osu_bw D D` (with the component-path export above);
   reproducer: `cxl05:~/mxp-test/bcast-test/bcast.c` (MPI_Bcast of a cudaMalloc buffer).
5. **NCCL over OPX**: nccl-tests built with MPI
   (`~/nccl-tests` on cxl09:
   `make MPI=1 MPI_HOME=/apps/openmpi/5.0.8 CUDA_HOME=/usr/local/cuda-13.3 NCCL_HOME=/usr NVCC_GENCODE=-gencode=arch=compute_120,code=sm_120`),
   run `all_reduce_perf -b 8 -e 1G -f 2 -g 1` with `module load nccl-opx` and
   `NCCL_DEBUG=INFO`; the log must say `NET/OFI Selected Provider is opx`.
   Compare with the plugin unloaded. (The packaged
   `nvidia-hpc-benchmarks/.../all_reduce_perf_mpi` is missing its
   `verifiable/libverifiable.so.0` — use the source build.)
6. **Benchmarks**: HPL-MxP single node, then multi-node (`scripts/hpl-mxp/`, `docs/17-multinode-hpl.md`).

Record outcomes (command, node pair, numbers) in the relevant `docs/` file in
the same PR as any config change they validate.

## Known state / open items (update as they change)

- **`/apps` moved to the NUC on 2026-11-16** (`/projects/apps`, `root:phoenix 2770`,
  root_squash). gcc/Open MPI/Lmod/libfabric-cpu were rebuilt there by the teammate
  who owns that Ansible. Use it as a `phoenix` member (`sshi77`) inside a Slurm job;
  `gatech` can't read it.
- NCCL OFI plugin (aws-ofi-nccl 1.22.0) at `/apps/aws-ofi-nccl/1.22.0-opx-12.4.1.0.2`,
  **built by hand** on 2026-11-16 with `scripts/hpl-mxp/build-nccl-opx.sh` (as
  `sshi77` on cxl05). `roles/cn5000_host/tasks/nccl.yml` can't build it on the new
  `/apps`: it writes as root (root_squash refuses) and `cn5000_section4.yml` runs it on
  the storage host, now the NUC, which has no CUDA/OPX. A reworked role is saved in
  the team's `patches/cn5000-nccl-as-sshi77.patch`; fold it in with the `/apps`
  owner. Links NVML via `cuda-nvml-dev` stubs. Validated in the two-node HPL-MxP run.
- **The `nccl-opx` modulefile is in `~sshi77/modulefiles/nccl-opx/1.22.0.lua`**, not
  `/apps/modulefiles` (root-only on the NUC). Until the `/apps` owner copies it there:
  `module use ~/modulefiles; module load nccl-opx/1.22.0`.
- Multi-node GPU jobs under Slurm need `module load slurm/26.05.6`: mpirun starts the
  other nodes' ranks with `srun`, and without it they never start (a silent hang).
- Open issue: Open MPI `MPI_Bcast` of GPU buffers across nodes is ~60–100× slower
  than point-to-point (16 MiB in 0.35 s, 256 MiB in 7–9 s per root, 8 ranks on
  cxl05+cxl07), with or without `coll_tuned_bcast_algorithm=1`. HPL-MxP avoids it
  (NCCL panel broadcast); other codes that broadcast GPU buffers with MPI will hit it.
  Reproducer: `~sshi77/mxp-test/bcast-test/verify-progress`.
- Component-path fix: in `scripts/hpl-mxp/hpl-mxp.sbatch` (branch
  `gpu-run-setup-xhpl`, uncommitted); still needed in
  `roles/lmod/templates/openmpi.lua.j2` for other jobs, or fix the PMIx/PRRTE
  build in `roles/gcc_openmpi`.
- The `openmpi` module still sets `FI_HMEM_CUDA_USE_GDRCOPY=0` (`lmod_disable_gdrcopy`)
  while `nccl-opx` sets 1; GDRCopy now passes its checks on all nodes, so flip it off.
- Slurm: running daemons are Ubuntu's 25.11.2; a hand-built 26.05.6 exists in
  `/utilities/slurm/26.05.6` on cxl09 (not in this repo — drift). Nodes `inval`
  (gres affinity, see above).
- cxl09 `/etc/fstab` has a stale `scc26-n1:/export/scc26` NFS entry (90 s boot timeout).
- GPU power limit 500 W on all GPUs (was 450 W until 2026-11-16).
