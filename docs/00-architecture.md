# 00 — Architecture

**Hardware as confirmed 2026-11-15** (provider and team; the proposal is
[13 — Hardware proposal](13-hardware-proposal.md)): three Penguin Solutions
4U servers. Nodes 1-2: dual AMD EPYC 9655 (96C, BIOS cap 360 W per socket),
768 GiB DDR5. Node 3: dual EPYC 9355 (32C, 240 W per socket), 1.5 TB DDR5
(proposal; not reconfirmed). Every node: four NVIDIA RTX PRO 6000 Blackwell
Server Edition GPUs (12 total, capped at 450 W, tested against the PDU), at least two
CXL memory cards (CPU-less NUMA nodes at NPS1), and two Cornelis CN5000
Omni-Path 400G NICs, all six on **one CN5000 switch**. 10GBase-T front
network between the nodes and the laptops. One hard constraint sits above
all of it: a 10,000 W cap measured at the PDU (`power_dq_watts: 11000` is the
disqualification line — see `group_vars/all/power.yml` and
[05](05-gpu-and-power.md)).

```
   scc26-n1 (head: login, storage, slurmctld, slurmdbd)   scc26-n2   scc26-n3
        2x CN5000                                         2x CN5000  2x CN5000
            \_____________________________________________ | ______/
                                CN5000 switch (one Omni-Path fabric)
```

Omni-Path isn't IP-routed like the old design's RoCE triangle: `roles/opa`
installs the Cornelis stack, and MPI/NCCL reach it through libfabric's `opx`
provider, so `group_vars/all/fabric.yml` is `fabric_mode: none` and
`roles/network_fabric` does nothing on scc26. The earlier design (two
ConnectX-7s per node in a switchless triangle) and why CN5000 direct links
weren't used instead: `03-network-triangle.md`.

## Node roles

| Group | Members | Runs |
|---|---|---|
| `head` | scc26-n1 | slurmctld, slurmdbd, NFS server, PDU SNMP poller |
| `compute` | all three | slurmd (head included — it's a compute node too) |
| `gpu` | all three | nvidia_driver/nvidia_cuda/power_management (homogeneous — every node has 4 GPUs) |

The Pho training cluster (`inventories/pho`) runs the exact same roles
against a **heterogeneous** topology instead — only `pho-gpu1` has a GPU.
That asymmetry is deliberate: it's what exercises the parts of this repo
that can't assume every node looks the same, before the real hardware
(same GPUs everywhere, but node 3 has different CPUs and DIMMs: per-host
values such as `cpu_tdp_watts` and hpl-ansible's `hw_profile` are in
`host_vars/scc26-n3.yml`) arrives. See each inventory's
`group_vars/all/*.yml` for the concrete numbers.

## Power budget

`group_vars/all/power.yml` derives the per-GPU cap rather than guessing it:

```
gpu_power_cap_budget = ((budget * (1-margin) - switch) * (1-derate) - cpu_total - platform_reserve) / gpu_count
                     = ((10000 * 0.90 - 256) * 0.94 - 1920 - 1992) / 12
                     = 359 W        clamped to [gpu_min_watts, gpu_max_watts]
gpu_power_cap        = min(359, gpu_thermal_cap_watts = 300) = 300 W
                       (overridden: gpu_power_cap_override_watts = 450 W, 2026-11-16)
```

Nothing hardcodes "4x RTX PRO 6000" — `gpus_per_node`, `gpu_max_watts`, and
`gpu_min_watts` are inventory variables, so a hardware substitution
recomputes the cap instead of silently keeping a stale one. Full
derivation, the reboot-persistence trap, and the noise/thermal angle:
`05-gpu-and-power.md`.

## Why this is more than build tooling

SC26 introduces the Cluster Operational Readiness Evaluation (CORE),
replacing the Reproducibility Challenge — judges grade accounts, adding
users, scheduler management, networking, security, monitoring, and
software environment management. That's a description of this repo. See
`11-core-readiness.md` for the rubric-area-to-implementation map.

## Where the rest of the story lives

Every other doc in this set covers one slice; role `README.md` files
cover the how. This doc is the map, not the destination — `PLAN.md` at the
repo root has the full rules-driven rationale (thirteen places the SC26
rules changed what would otherwise have been built) and the build status.
