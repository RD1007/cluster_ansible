# 05 — GPU and Power

## Approved cap and deployment status

The approved competition override is **600 W per GPU**. It was deployed on
November 16, 2026, and verified on all eight GPUs across cxl05/cxl07.
cxl09 was down and excluded from this rollout; its last verified policy was
500 W per GPU. The boot unit and job-start prolog on cxl05/cxl07 reassert
600 W. No reboot, Slurm restart or NVIDIA persistence restart was needed.

The dedicated deployment changes only power scripts and their boot service:

```bash
ansible-playbook -i inventories/cn5000 playbooks/gpu_power_cap.yml --limit cxl05,cxl07 -e gpu_power_cap_apply=true
```

This requires explicit approval and checks all GPU-supported ranges before
changing any node. It saves previous limits and prologs in private
`/var/backups/phoenix-gpu-cap-*` directories. The playbook verifies all selected GPU limits,
boot service enablement and unchanged scheduler/authentication process IDs.
HPL reads the same `gpu_power_cap` value. The separate legacy CXL inventory
still disables broad automatic GPU management; use the dedicated playbook above,
not the driver/CUDA installation playbook, for the delivered source-built cluster.

Recovery snapshots for this rollout: cxl05
`/var/backups/phoenix-gpu-cap-30j6qyyx`, cxl07
`/var/backups/phoenix-gpu-cap-_gu62wqy`. Update cxl09 separately when it returns;
the shared repository setting does not update an offline node.

## Budget-derived fallback

```
gpu_power_cap_budget = ((budget * (1-margin) - switch) * (1-derate) - cpu_total - platform_reserve) / gpu_count
                     = ((10000 * 0.90 - 256) * 0.94 - 1920 - 1992) / 12
                     = 359 W        clamped to [gpu_min_watts, gpu_max_watts] = [300, 600]
gpu_power_cap        = gpu_power_cap_override_watts if set (600 W approved, 2026-11-16)
                       else min(gpu_power_cap_budget, gpu_thermal_cap_watts) = min(359, 300) = 300 W
                     = 600 W   (what the deployed boot and job-start scripts apply on cxl05/cxl07)
```

The previous 450 W policy was tested experimentally against the PDU; the
600 W policy is applied and verified on cxl05/cxl07, but has not been full-load tested.
Raising these eight caps from 500 W to 600 W permits 800 W more aggregate GPU draw.
The override does not prove
that a workload fits the 10 kW rack budget; the PDU remains authoritative.
An empty `gpu_power_cap_override_watts` returns to the computed fallback.

Inputs (2026-11-15, from docs/13's budget): CPUs at their BIOS cTDP caps,
4 × 360 W (EPYC 9655, nodes 1-2) + 2 × 240 W (EPYC 9355, node 3) = 1920 W;
platform 664 W per node (NICs, CXL, DDR, NVMe, board/fans) × 3 = 1992 W; the
CN5000 switch, AC, 256 W (measured at the PDU 2026-11-15 with nothing else
running on the cluster). The old inputs (homogeneous EPYC 9335 at 210 W, 1400 W platform)
gave 483 W, above the 450 W ceiling. `gpu_thermal_cap_watts` (300) is the team's
starting cap for cooling; raise it in steps while temperatures hold, and the
budget cap still bounds it.

`cpu_total` sums every node in the `compute` group (every node draws
CPU power against the budget, GPU or not), each with its own `cpu_tdp_watts`
(node 3's is in `host_vars/scc26-n3.yml`); `platform_reserve_watts` does
**not** scale by node count — it's a cluster-wide constant covering DRAM,
CXL, NICs, NVMe, fans, and the BMC. See `group_vars/all/power.yml` for the
full comment and both inventories' actual numbers (Pho's budget is set
deliberately generous — it's not under a real PDU constraint, so the cap
just clamps to `gpu_max_watts`; what's being rehearsed there is the
mechanism, not a real number).

Nothing hardcodes "4x RTX PRO 6000 at 600W" — `gpus_per_node`,
`gpu_max_watts`, `gpu_min_watts`, `cpu_tdp_watts` are inventory variables.
A hardware substitution (PLAN.md's "Plan B") means editing four numbers,
and every derived cap recomputes.

**The PDU is the only measurement that counts** for the actual competition
penalty (≥10,000 W invalidates any benchmark running at the time; >11,000
W risks disqualification) — summing `nvidia-smi` across 12 GPUs does not
measure that. `roles/datadog_pdu` polls the PDU directly over SNMP for
exactly this reason; GPU telemetry is the diagnostic layer beneath it, not
the source of truth.

## The reboot-persistence trap

Hand-running `nvidia-smi -pl <cap>` does not survive a reboot — a silent
way to fail a power check hours after everyone stopped thinking about it.
`roles/power_management` deploys a systemd unit that reapplies the cap
every boot, after `nvidia-persistenced`, plus a Slurm prolog that
re-asserts it per job. `make power` re-derives and re-applies whenever the
inputs change. The oneshot service is restarted when its rendered script or unit
changes, so an already-active service does not retain the previous cap silently.

**No reboots after the benchmarking freeze** (PLAN.md's competition
timeline) — anything that needs one (driver install, kernel cmdline,
hugepages, SMT) has to land before that
point. Every role that needs a reboot appends a reason to
`reboot_required_marker` (`/var/run/scc26-reboot-required.txt`); `make
freeze`/`make validate` fail while it's non-empty.

## Noise

GPU power caps cut fan speed as well as watts — 85 dBA is a safety limit
with teeth, and power/noise are the same story. Fan speed and thermals go
to Datadog next to power (see `06-monitoring-datadog.md`) so a noise
complaint can be traced back to a specific workload rather than argued
about.

## BIOS settings this repo can verify but not set

`roles/power_management` reports `Thread(s) per core` (SMT) — the one
setting portably readable from inside the OS. cTDP/PPT, NUMA NPS, and
SR-IOV need the Penguin Solutions BMC or AMD's `amd-smi` against the real
hardware. See `10-bios-checklist.md` for the human half.
