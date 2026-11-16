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
libfabric, MPI between every pair of nodes and NIC inside the images, which NIC
reaches which node, and a few-second HPL across the nodes. The long runs come
after, with the team's go-ahead: `tune.yml` (hours, every node), then
`multinode.yml`.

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

- **Fabric: decided, Cornelis CN5000 400G** (2026-11-15). `fabric.yml` and
  docs/13 still describe ConnectX-7 with RoCE and need redoing.
- **GPU power cap.** hpl-ansible's `prep.yml` applies `gpu_power_limit_w` (300 W,
  the team's starting cap); `power.yml` derives `gpu_power_cap` from the older
  9335 numbers. One owner, please.
- **Host libfabric and glibc** (`opx` only). The images are Ubuntu 24.04
  (glibc 2.39); a libfabric built on Ubuntu 26.04 may not load in them.
  `bringup.yml` checks this. The CPU build (`/apps/libfabric-nocuda`) may need
  building inside an Ubuntu 24.04 container.
- **The switchless triangle.** Each NIC reaches one neighbour. `bringup.yml`
  maps which NIC reaches which node and writes a NIC map that `multinode.yml`
  uses for 2-node runs; 3-node runs (GPU, and CPU across all three nodes) need a
  NIC per peer, which neither Open MPI's `cm`/`ofi` nor NCCL picks by default.
