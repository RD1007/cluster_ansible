# 00 — Architecture

**Hardware as confirmed 2026-11-15** (provider and team; the proposal is
[13 — Hardware proposal](13-hardware-proposal.md)): three Penguin Solutions
4U servers. Nodes 1-2: dual AMD EPYC 9655 (96C, BIOS cap 360 W per socket),
768 GiB DDR5. Node 3: dual EPYC 9355 (32C, 240 W per socket), 1.5 TB DDR5
(proposal; not reconfirmed). Every node: four NVIDIA RTX PRO 6000 Blackwell
Server Edition GPUs (12 total, 500 W per-GPU cap applied and verified on 2026-11-16), at least two
CXL memory cards (memory-only NUMA domains; use the measured topology), and two Cornelis CN5000
Omni-Path 400G NICs, all six on **one CN5000 switch**. 10GBase-T front
network between the nodes and the laptops. One hard constraint sits above
all of it: a 10,000 W cap measured at the PDU (`power_dq_watts: 11000` is the
disqualification line — see `group_vars/all/power.yml` and
[05](05-gpu-and-power.md)).

```
brainard-6 (10.0.0.1): login, slurmctld, slurmdbd, MariaDB, monitoring
                     | management Ethernet
       cxl05         cxl07         cxl09 (NFS storage)
       2x CN5000     2x CN5000     2x CN5000
             \___________|___________/
                    CN5000 switch
```

Omni-Path isn't IP-routed like the old design's RoCE triangle: the reviewed
CXL vendor/CN5000 workflows manage the Cornelis stack, and MPI/NCCL reach it through libfabric's `opx`
provider, so `group_vars/all/fabric.yml` is `fabric_mode: none` and
`roles/network_fabric` does nothing on scc26. The earlier design (two
ConnectX-7s per node in a switchless triangle) and why CN5000 direct links
weren't used instead: `03-network-triangle.md`.

## Node roles

| Group | Members | Runs |
|---|---|---|
| `nuc` | brainard-6 | login, Slurm controller/accounting, MariaDB, Prometheus/Grafana and PDU collection |
| `compute` | cxl05, cxl07, cxl09 | source Slurm 26.05.6 `slurmd`, four GPUs each |
| `storage` | cxl09 | shared homes, projects, apps and read-only client Slurm installation |

`vars/competition-cluster.json` is the current address/topology profile.
`inventories/cn5000` supplies the reviewed NUC transport; `inventories/nuc`
selects NUC operations. The older `scc26` inventory retains useful hardware,
application and power profiles. Pho and ubuntu-lab are historical references.
The gated `competition` inventory retains the proposed guest/access workflow
and its unassigned network placeholders; cleanup does not activate it.

## Power budget

`group_vars/all/power.yml` derives the per-GPU cap rather than guessing it:

```
gpu_power_cap_budget = ((budget * (1-margin) - switch) * (1-derate) - cpu_total - platform_reserve) / gpu_count
                     = ((10000 * 0.90 - 256) * 0.94 - 1920 - 1992) / 12
                     = 359 W        clamped to [gpu_min_watts, gpu_max_watts]
gpu_power_cap        = min(359, gpu_thermal_cap_watts = 300) = 300 W
                       (approved override: gpu_power_cap_override_watts = 500 W; applied 2026-11-16)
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
