# SCC26 HPL (Team Phoenix)

Ansible + Apptainer pipeline that builds, tunes and runs HPL on the team's
Student Cluster Competition hardware. Code and docs live in `hpl-ansible/`;
start with `hpl-ansible/HOW-IT-WORKS.md`. This file records cluster facts and
constraints that are not in the code.

Source for the hardware and power numbers below:
`../SCC_Hardware_Cloud_Arch_Proposal.pdf` (Team Phoenix Hardware Architecture
Proposal). If it is updated, re-read it and update this file.

## Cluster (as proposed)

Three 4U nodes, each with 2× Cornelis CN5000 Omni-Path 400G NICs, all on one
CN5000 switch (the team's decision, 2026-11-15; the proposal had a switchless
triangle).

**From the hardware provider (2026-11-15), overrides the proposal where they differ:**
- CPUs (confirmed 2026-11-15): nodes 1 and 2 are 2× EPYC 9655, node 3 is 2× EPYC
  9355, as in the table below and the two profiles.
- GPUs: 4× RTX PRO 6000 Blackwell **Server Edition** per node. "You may have to set
  them to 400 W Max-Q to keep from overheating, but depending on workload you may
  be able to push the limit."
- CXL: at least 2 CXL memory cards per server.
- Front network: 10GBase-T between nodes and laptops.
- Node-to-node fabric: options were ConnectX-7 400G InfiniBand, Cornelis CN5000
  400G, or mixed ConnectX-5/-6; **the team chose Cornelis CN5000 400G**
  (2026-11-15), so `hpl_multi_net: opx`. The provider offered it as a CN5000
  switch or direct links ("CN5000 fabric"); **the team chose the switch**
  (2026-11-15), so every NIC reaches every node on one fabric. Still to get from
  the provider: the switch's wall power, whether it plugs into the competition
  PDU, and where the fabric manager runs (on the switch or a node). The
  switch measured **256 W** at the PDU (2026-11-15, nothing else running on
  the cluster), so assume it counts against the 10 kW.

| | Nodes 1 & 2 | Node 3 |
|---|---|---|
| CPU | 2× AMD EPYC 9655 (96C, 400 W TDP) | 2× AMD EPYC 9355 (32C, 280 W TDP) |
| CPU cap (BIOS cTDP) | 360 W per socket | 240 W per socket |
| GPU | 4× RTX PRO 6000 Blackwell Server Edition, capped at 450 W (team's call 2026-11-16, tested experimentally; 600 W TDP) | same |
| DDR5 | 24× 32 GB RDIMM = 768 GiB (confirmed 2026-11-15) | 24× 64 GB RDIMM (proposal; not reconfirmed) |
| CXL | risers + 1.5 TB, NUMA nodes 2 and 3 (CPU-less) | same |
| NVMe | 2× 512 GB | 2× 2 TB |
| PSU | 2× 3 kW 80 Plus Titanium in use + 2 spare (≥94% efficiency) | same |

NUMA: NPS1 in BIOS, so DDR is NUMA nodes 0-1 and CXL is CPU-less nodes 2-3.
Both hardware profiles use `nps: 1`. HPL keeps the matrix in DDR
(`numactl --membind` on the CPU-bearing nodes).

Hardware profiles: `epyc9655-rtxpro6000` (nodes 1-2, default) and
`epyc9355-rtxpro6000` (node 3, set per host in `inventory.yml`). DDR per node
is 768 GiB on nodes 1-2 (24× 32 GB, confirmed) and 1536 GiB on node 3 (the
proposal's 24× 64 GB). With 768 GiB a 2-node CPU final is about N = 397k, ~30 min.

## Multi-node HPL

`multinode.yml` runs after `tune.yml` and starts from the launcher's
single-node best.json. GPU runs use all 3 nodes (same GPU count); CPU runs use
only nodes with the launcher's `hw_profile` (nodes 1-2), because HPL runs at
the slowest node's speed, unless `hpl_multi_cpu_hetero: true`: then all nodes,
with ranks and threads per node sized so every rank is about equally fast
(speeds from each node's tune.yml result). Ranks start with `srun --mpi=pmix` → `rank.sh` →
`apptainer exec` per rank, not `mpirun` inside the container (that only works
on one node). How it works: `hpl-ansible/HOW-IT-WORKS.md` section 6,
"Multi-node runs". Tested on PACE (2 nodes, InfiniBand, 2026-11-14: GPU and CPU
both PASSED), not yet on the cluster. Open questions: PMIx through Apptainer on
the team's Slurm, and Omni-Path from inside the images.

Network between nodes: `hpl_multi_net` (`opx` default for the cluster, `ucx` in
the PACE test vars). **HPL's data must not go over TCP:** every preset names the
transport with TCP excluded and fails loudly if it can't start; only
`hpl_multi_net: tcp` (never a default) runs over IP. Left alone, the CPU image's
Open MPI would use TCP (Ubuntu's MCA config disables UCX and libfabric) and NCCL
would fall back to sockets. Neither image's libfabric has `opx`, so `opx` binds
a host libfabric into each image, one per mode (`hpl_host_libfabric.cpu/.gpu`):
the vendor's CUDA build aborts without a visible GPU, so CPU runs need a build
without CUDA (cluster_ansible: `/apps/libfabric-nocuda`), and the GPU one must be
2.x for NCCL's OFI plugin. Both must load under the images' glibc 2.39. GPU runs
also set `FI_HMEM_CUDA_USE_GDRCOPY=0` until GDRCopy works. GPU: NCCL through its
OFI plugin (`NCCL_NET=Libfabric`), HPC-X's MPI
through UCX with `UCX_TLS=^tcp`, which needs a verbs device on the CN5000. On
PACE, the CPU route is tested with InfiniBand `verbs` standing in for `opx`; the
GPU route (NCCL's OFI plugin over an RDMA provider) can't be, because PACE has no
libfabric 2.x with one.

**Why a switch:** without one, each NIC would reach only the node it's cabled to.
Open MPI's `cm`/`ofi` and NCCL use one NIC per rank or GPU, and OPX's dual-plane
mode (on by default for CN5000) sends on a second NIC but receives only on its
first, so no layer picks a NIC per peer and 3-node runs (GPU on all 12 GPUs,
mixed-CPU) wouldn't work. With the switch, every NIC reaches every node and the
stack runs as designed. Using both NICs per rank at once (OPX
`FI_OPX_MULTI_HFI_STRIPING`, NCCL with two NICs) is a tuning question, not
tested. The full analysis (each layer, UCX/verbs, libfabric `lnx`/`mrail`, the
HPL grid check) is in `../docs/03-network-triangle.md`.

**FP64 emulation is not allowed (2026-11-16).** SCC26 defines a valid HPL run
as Top500 does, which excludes "methods that emulate floating-point arithmetic
in software using integer arithmetic". NVIDIA HPL's Ozaki-I and Ozaki-II
(`HPL_EMULATE_DOUBLE_PRECISION=1/2`) do exactly that on the INT8 tensor cores,
so the PACE GPU numbers with Ozaki-II (69.3 TFLOPS) don't count. The cluster
profiles sweep `emulation_modes: [0]` only, and with `hpl_allow_fp64_emulation:
false` (the default) every playbook and `hplgen.py plan` refuse emulation. The
rules also exclude Strassen-type GEMM and mixed-precision iterative refinement
(HPL-MxP). Native FP64 on these GPUs is ~2 TFLOPS each, ~5.5 TFLOPS of HPL per
node, below the CPUs. First GPU run checklist: `../docs/18-hpl-ansible.md`.

**First thing on the cluster:** `ansible-playbook build.yml prep.yml bringup.yml`
inside `salloc -N 3 --exclusive`. It runs the cheap checks (hardware vs profile,
GPU cap, NICs, libfabric, MPI per node pair and per NIC, a few-second HPL across
nodes) and writes `results/bringup/report.txt`. With the switch every NIC should
reach every node; it writes `nic-map.yml` only if MPI fails without pinning a NIC
(e.g. a bad port or cable). Nothing long; tune.yml and multinode.yml still need
the team's go-ahead.

Software stack: Debian stable, Slurm, Warewulf, OpenMPI, Lmod, NFS, MUNGE,
Apptainer, CUDA. Monitoring: Datadog, NVIDIA DCGM, nvidia-smi, PDUs.

## Power: 10,000 W hard limit for the whole cluster, measured at the PDU

Worst-case wall power with GPUs at the 450 W ceiling (the proposal's budget,
table below): 3387 + 3387 + 3132 = **9906 W** for the nodes, plus **256 W**
for the CN5000 switch (measured at the PDU, 2026-11-15, nothing else running)
= **10,162 W on paper: over the limit.** With the CPU caps in place the paper
budget tops the GPUs out at about **437 W** with zero margin; 400 W gives
~9.5 kW, 300 W about 8.25 kW. The team runs 450 W anyway and checks the PDU
experimentally (see "Current team plan"). The caps are required, not optional.

| Per node, full load | Nodes 1 & 2 | Node 3 |
|---|---|---|
| CPUs (capped) | 720 W | 480 W |
| GPUs (4× 450 W) | 1800 W | 1800 W |
| NICs, CXL, DIMMs, NVMe | ~364 W (70 + 120 + 144 + 30) | ~364 W |
| Board, chipset, fans | ~300 W | ~300 W |
| DC total | 3184 W | 2944 W |
| AC at the wall (÷0.94) | 3387 W | 3132 W |

Without caps it would be ~11.9 kW (4110 + 4110 + 3855).

How the caps are enforced:
- **GPU:** `nvidia-smi -pl 450` (persistence mode on). In this repo, `prep.yml`
  applies `gpu_power_limit_w` (default 450) and optional `gpu_clock_lock_mhz`
  (`nvidia-smi -lgc`) whenever they are set, independent of
  `apply_system_tuning`. Both reset on reboot or driver reload, so rerun
  `prep.yml` after a reboot. On the cluster (`scc26` inventory) the number
  comes from cluster_ansible's `inventories/scc26/group_vars/all/power.yml`:
  `gpu_power_cap` = `gpu_power_cap_override_watts` (450 W, the team's call)
  if set, else the power-derived cap (359 W with the switch's 256 W and the 10%
  margin) held at `gpu_thermal_cap_watts` (300 W). `hpl_nodes.yml` sets
  `gpu_power_limit_w` to it, and `roles/power_management` applies it at boot
  and in every job's Slurm prolog. Change the override there to move the GPUs.
- **CPU:** cTDP/PPT in BIOS. Software alternatives: `e_smi_tool --setpowerlimit`,
  `cpupower frequency-set -u`. Note that `apply_system_tuning` sets the
  `performance` governor.
- **System:** BIOS/BMC "fast power brake"; IPMI (`ipmitool dcmi power reading`).
- **Check:** the PDU reading is what counts. nvidia-smi only reports GPU board
  power. Watch the PDU during the main phase of an HPL run, since the power
  limit is a time average and short spikes can go over it.

If total power gets close to 10 kW, lower the CPU caps first, then the GPU caps,
or run fewer jobs at once through Slurm. For HPL, try clock locks against power
caps and compare GFLOPS per watt.

## Current team plan (2026-11-16): GPUs at 450 W, tested experimentally

**Decision (2026-11-16):** the GPUs run at **450 W** and the team checks the
PDU and the temperatures experimentally rather than trusting the paper budget.
In the scc26 inventory that's `gpu_power_cap_override_watts: 450` in
cluster_ansible's `power.yml`; hpl-ansible's own default `gpu_power_limit_w`
is 450 too. On paper the worst case is 10,162 W (above), so on the first
full-load runs watch the PDU, and if it nears 10 kW lower the override (437 W
fits the paper budget exactly, 400 W gives ~9.5 kW). The paper budget assumes
every part at its maximum at once; HPL on the CPUs leaves the GPUs near idle,
and native-FP64 GPU HPL may not reach 450 W per GPU.

Earlier plan (2026-11-14): start every GPU at Max-Q level (**300 W**) and watch
temperatures while running benchmarks. The reason is thermal, not power. The plan was made
assuming Workstation Edition cards in a chassis specced for others; the provider
has since said the cards are Server Edition and suggests about 400 W (Max-Q) to
keep them from overheating, possibly more depending on workload. The full plan
gets settled with Aaron after the reception.

At 300 W, worst case is about 2749 + 2749 + 2494 + 256 (switch) ≈ **8.25 kW**
at the wall (GPUs 1200 W per node instead of 1800 W), so ~1.75 kW of headroom. Power is no longer
the tight constraint at this level; temperature is.

At 450 W, keep an eye on GPU temps and clocks under a full HPL run (below);
if they don't hold, step down (400 → 350 W). Each +50 W per GPU adds about
+640 W at the wall across 12 GPUs. With the switch's 256 W, ~437 W on all 12 is
the ceiling with the CPU caps in place (0 margin); the computed cap with the
10% margin is 359 W (see Power).

Signs of thermal trouble, from nvidia-smi:
`nvidia-smi --query-gpu=index,temperature.gpu,power.draw,clocks.sm,clocks_event_reasons.active --format=csv -l 1`.
Look for falling SM clocks at constant power, or HW/SW thermal slowdown in the
throttle reasons. Compare the top and bottom GPUs in the stack.

## Conventions

- PACE test vars (`hpl-ansible/tests/pace/*.yml`) set `gpu_power_limit_w: ""`
  because there is no sudo on PACE. Keep that when adding test configs.
- No system `ansible` on this Mac. To check: `python3.13 -m venv <dir>` +
  `pip install ansible-core==2.19.14` (the tested version; Python 3.14 is too
  new), then `ansible-playbook --syntax-check site.yml`.
- `tools/hplgen.py` runs offline: `plan` with `examples/hw-json/*.json` writes
  case dirs without running anything. Single-node output must stay unchanged
  when editing the planner (diff against the old version).
- Generated shell must work with `set -u` on old bash too: expand possibly
  empty arrays as `${A[@]+"${A[@]}"}`.
