# 05 — GPU and Power

## The cap is computed, not guessed

```
gpu_power_cap = (budget * (1-margin) * (1-derate) - cpu_total - platform_reserve) / gpu_count
              = (10000 * 0.90 * 0.94 - 1260 - 1400) / 12
              ≈ 483 W        clamped to [gpu_min_watts, gpu_max_watts]
```

`cpu_total` scales by every node in the `compute` group (every node draws
CPU power against the budget, GPU or not); `platform_reserve_watts` does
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
inputs change.

**No reboots after the benchmarking freeze** (PLAN.md's competition
timeline) — anything that needs one (driver install, kernel cmdline,
SELinux enable-from-disabled, hugepages, SMT) has to land before that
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
