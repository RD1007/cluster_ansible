# 00 — Architecture

**Updated proposal:** see [13 — Hardware proposal](13-hardware-proposal.md)
for the team's October 30 heterogeneous 9655/9355 configuration and power
budget reconciliation. The earlier topology/power description below and
the competition inventory still need updating against that proposal.

Three Penguin Solutions servers, each identical: dual AMD EPYC 9335 CPUs,
four NVIDIA RTX PRO 6000 Blackwell Server Edition GPUs (12 GPUs total),
CXL memory expansion via Penguin MemoryAI, two ConnectX-7 adapters wired
into a switchless triangle. One hard constraint sits above all of it: a
10,000 W cap measured at the PDU (`power_dq_watts: 11000` is the
disqualification line — see `group_vars/all/power.yml`).

```
        scc26-n1 (head: login, storage, slurmctld, slurmdbd)
           /  \
    ens1f0/    \ens1f1
         /      \
  scc26-n2 ------ scc26-n3
       ens1f1  ens1f0
```

Every edge in that triangle is a direct point-to-point link — no switch —
so the fabric role (`roles/network_fabric`) derives NM keyfiles, /32
routes, and MPI/NCCL environment from `group_vars/all/fabric.yml` alone.
See `03-network-triangle.md`.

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
(which happens to be homogeneous) arrives. See each inventory's
`group_vars/all/*.yml` for the concrete numbers.

## Power budget

`group_vars/all/power.yml` derives the per-GPU cap rather than guessing it:

```
gpu_power_cap = (budget * (1-margin) * (1-derate) - cpu_total - platform_reserve) / gpu_count
              = (10000 * 0.90 * 0.94 - 1260 - 1400) / 12
              ≈ 483 W        clamped to [gpu_min_watts, gpu_max_watts]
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
