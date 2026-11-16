# 18 — hpl-ansible: HPL tuning pipeline (CPU and GPU, containers)

`hpl-ansible/` builds HPL into Apptainer images (CPU: AOCL-BLIS/OpenBLAS/AOCC;
GPU: NVIDIA HPC-Benchmarks), tunes it per node from a hardware profile, and runs
it across nodes with `srun --mpi=pmix`, one container per rank. Start with
`hpl-ansible/README.md`; how it works is in `hpl-ansible/HOW-IT-WORKS.md`.

It replaces the `hpl-ansible-2026-10-28/` snapshot. The changes made to that
snapshot here were merged in, not dropped: the CPU image's BLAS-link fix and
AOCC binary, the `halfccd` layout, `hardware/cxl-epyc9655.yml` and `tests/cxl/`.
It lives here now; the PACE development copy (`ssh51117/xhpl_testing`) is retired.

## Running it on the competition nodes

The `scc26` inventory has the hooks: groups `hpl_nodes` (= `compute`) and
`build` (= `head`), node 3's profile in `host_vars/scc26-n3.yml`, and the
pipeline's settings in `group_vars/hpl_nodes.yml`: the Omni-Path network
(`opx`), a work dir on each node's local disk (`/var/tmp/hpl-work-<user>`, since
home is on NFS), GPU-aware `srun`, and CPU runs across all three nodes.

```bash
salloc -N 3 --exclusive --gpus-per-node=4
cd hpl-ansible
ansible-playbook -i ../inventories/scc26 build.yml prep.yml bringup.yml   # minutes
less results/bringup/report.txt
```

`bringup.yml` runs only quick checks and writes a report: hardware against the
profile (NUMA, DDR, CXL, GPUs, the GPU power cap), images, NICs, the host
libfabric, MPI between every pair of nodes and NIC inside the images (behind the
CN5000 switch every NIC should reach every node), and a few-second HPL across
the nodes. The long runs come
after, with the team's go-ahead: `tune.yml` (hours, every node), then
`multinode.yml`.

### First GPU run

Single-node GPU HPL on every node at once is the path already tested end to
end (PACE, 4× RTX PRO 6000 Server Edition: 69.3 TFLOPS with Ozaki-II,
PASSED, but **not a valid run**: SCC26 uses the Top500 rules, which exclude FP64
emulation with integer arithmetic, and that's what Ozaki-I/II are. Only native
FP64 counts: ~6.1 TFLOPS in the same PACE sweep). Before it:

- **GPU cap:** after `salloc`, `nvidia-smi --query-gpu=index,power.limit
  --format=csv` should show 450 W. If it shows anything else, the nodes still
  have an old cap: re-apply it (`make power`).
- **sudo:** `prep.yml` sets the cap with `become`; add `-K` if sudo asks for a
  password.
- **Driver:** must be 610.57.04; `bringup.yml`'s "NVIDIA driver" line checks
  it (`gpu_driver_version`) and shows the CUDA version it supports, which must
  be at least the image's (`apptainer exec --nv hpc-benchmarks.sif nvcc --version`).
- **Images:** `build.yml` builds the CPU images too, even for a GPU-only run.

```bash
ansible-playbook -i ../inventories/scc26 tune.yml -e hpl_run_cpu=false
```

The cluster profiles sweep native FP64 only (`emulation_modes: [0]`), and
`hpl_allow_fp64_emulation: false` makes every playbook refuse anything else.
Planned per node: preflight N=20480, sweep N=78848 (NB 512/1024 × 2×2/1×4
grids, ~4 min), final N=206848 (~319 GiB of GPU memory). Expect ~5.5 TFLOPS
native FP64 per node, about a third of a node's CPUs. All three nodes run at
once: up to 10,162 W at the wall on paper at 450 W, switch included, over the
10 kW line. Watch the PDU (lower `gpu_power_cap_override_watts` if it nears 10 kW) and
`nvidia-smi --query-gpu=index,temperature.gpu,power.draw,clocks.sm,clocks_event_reasons.active --format=csv -l 1`.
Known gaps:
`hpl-ansible/HOW-IT-WORKS.md` section 11.

## Two routes to multi-node HPL

| | `hpl-ansible/multinode.yml` | AMD Zen HPL binary (docs/17) |
|---|---|---|
| MPI | the images' own (Open MPI 4.1 CPU; HPC-X GPU), started by srun | host Open MPI 5.0.8 |
| Network | `hpl_multi_net`: `opx` or `ucx`, never TCP | `opx` via the openmpi module |
| GPU HPL | yes (NVIDIA HPC-Benchmarks, NCCL) | no |
| Tested | PACE, 2-3 nodes over InfiniBand (CPU and GPU) | cxl05+cxl07 over Omni-Path: 26.15 TFLOPS, 99% scaling |

For CPU HPL the AMD route has the real Omni-Path numbers. Worth trying
`multinode.yml` on cxl05/07 too, to see the container route on the same fabric.

**CPU runs across all three nodes** (`hpl_multi_cpu_hetero: true` for scc26):
node 3's EPYC 9355 is slower than nodes 1-2's 9655, and HPL gives every rank the
same work, so the planner sizes ranks per node to be about equally fast, from
each node's own single-node result. Expected: 47 ranks × 4 threads on each 9655
node, 20 × 3 on the 9355, about 29 TFLOPS, roughly 15% over nodes 1-2 alone.
Tested on PACE (3 nodes, one with half the cores). The 9655 profile also sweeps
`halfccd` and `blis-aocc`, the cxl nodes' winners.

## Open questions

- **Fabric: decided, Cornelis CN5000 400G through a CN5000 switch**
  (2026-11-15). `scc26` `fabric.yml` now sets `fabric_mode: none` (Omni-Path
  isn't IP-routed like the old ConnectX-7 RoCE triangle). Still open: enabling
  `roles/opa` for scc26 and where the fabric manager runs. The switch's wall
  power: 256 W measured (see the power item below). docs/00, docs/03, docs/13, README and PLAN.md still describe the
  switchless triangle. Without the switch, 3-node runs (GPU on all 12 GPUs, CPU
  across all three nodes) wouldn't have worked: each NIC would reach one node,
  and neither Open MPI's `cm`/`ofi`, NCCL, nor OPX's dual-plane mode picks a NIC
  per peer.
- **GPU power cap: one owner now** (2026-11-15). `power.yml` derives the cap
  from the confirmed CPUs (BIOS caps 360/240 W), the proposal's platform figures
  and the switch's measured 256 W: 359 W, held at `gpu_thermal_cap_watts`
  (300 W). The team overrides it (2026-11-16): `gpu_power_cap_override_watts:
  450` → `gpu_power_cap` = 450 W, tested experimentally against the PDU
  (10,162 W worst case on paper). The power role applies it, and
  `hpl_nodes.yml` sets hpl-ansible's `gpu_power_limit_w` to the same value.
  The switch measured 256 W at the PDU (2026-11-15, idle cluster), now
  `power_switch_watts`. Still open: that the BIOS CPU caps are really set (with
  the 400/280 W TDPs the budget cap is 339 W). `scripts/test-power-math.sh` pins the numbers.
- **Host libfabric and glibc** (`opx` only). The images are Ubuntu 24.04
  (glibc 2.39); a libfabric built on Ubuntu 26.04 may not load in them.
  `bringup.yml` checks this. The CPU build (`/apps/libfabric-nocuda`) may need
  building inside an Ubuntu 24.04 container.
- **Both NICs per node.** Each rank uses its nearest NIC. Striping one rank's
  traffic over both (OPX `FI_OPX_MULTI_HFI_STRIPING`, NCCL over two NICs) is
  untested.
