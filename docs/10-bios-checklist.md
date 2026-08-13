# 10 — BIOS Checklist

Ansible can **verify** these from inside the OS (`roles/power_management`'s
`bios_report.yml` reads SMT; the rest need the Penguin Solutions BMC or
AMD's `amd-smi`) but cannot **set** any of them — they're BIOS/firmware
settings, checked before the OS ever boots. This is the human half. Do
this before the first `make site` run, and definitely before the
benchmarking freeze (`08-runbook.md`) — none of it can change after that.

- [ ] **SMT (simultaneous multithreading)** — decide on vs. off and record
  the decision here once made. `roles/power_management` reports
  `Thread(s) per core` at build time so a drift shows up, but doesn't pick
  a side.
- [ ] **cTDP / PPT (package power tracking)** on both EPYC 9335 sockets —
  confirm it matches what `cpu_tdp_watts` in `group_vars/all/power.yml`
  (210 W) assumes. If the BIOS default differs, either the BIOS setting or
  that variable is wrong, and the derived GPU power cap is computed off a
  false premise either way.
- [ ] **NUMA NPS (nodes per socket)** — pick a value and confirm it's
  consistent across all three nodes before generating `slurm.conf`'s
  `NodeName` lines (`roles/slurm_controller`) — a mismatch there produces
  a working but wrong core topology in Slurm's accounting.
- [ ] **SR-IOV** — only relevant if any workload plans to use it (unlikely
  for the named benchmarks/applications); confirm off unless something
  specifically needs it.
- [ ] **CXL memory expansion enabled** in BIOS, if using Penguin
  MemoryAI — `roles/cxl_memory` detects and configures it from the OS
  side, but the BIOS has to expose it first.

## Why this matters more than it looks like

Every one of these interacts with the power/scheduling model this repo
computes automatically: SMT and NPS feed Slurm's node topology; cTDP/PPT
feeds the power cap formula (`05-gpu-and-power.md`). A BIOS setting that
doesn't match what the Ansible variables assume produces something that
*runs* — just wrong, and wrong in a way that's hard to notice until a
benchmark number looks off or a power check trips unexpectedly.
