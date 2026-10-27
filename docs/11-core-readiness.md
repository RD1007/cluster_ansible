# 11 — CORE Readiness

SC26 introduces the Cluster Operational Readiness Evaluation (CORE),
replacing the Reproducibility Challenge. Judges grade user and admin
accounts, adding new users, job scheduler management, cluster networking,
security, monitoring, and software environment management — which is a
description of this repo, so CORE is treated as an organizing principle
throughout rather than an afterthought bolted on at the end.

**The official rubric is not published yet** (CORE lead: Wajdi Halabi,
Microsoft). This maps to the areas the committee has *named* so far.
Re-map this table the day the real rubric lands — that's the entire
purpose of keeping it in its own doc instead of scattered across role
READMEs.

| Rubric area | Implementation | Demo |
|---|---|---|
| User and admin accounts | `roles/users_ssh`, `roles/security` | `make show-users` |
| **Adding new users** | `playbooks/adduser.yml` — one command, end to end | `make adduser USER=x` |
| Job scheduler management | `roles/slurm_*`, QOS/limits/fairshare, accounting | `sinfo`, `sacctmgr show assoc` |
| Cluster networking | `roles/network_fabric`, derived from one data structure | `make net-check` |
| Security | firewalld on, AppArmor enforcing profiles, sshd hardening, auditd | `make security-report` |
| Monitoring | `roles/datadog_*` — GPU, PDU power, logs, monitors as code | booth dashboard |
| Software environment mgmt | `roles/lmod`, `roles/apptainer`, `roles/spack`, pinned `versions.yml` | `module avail` |
| Provenance | checksummed sources, `make manifest`, `patches/` index | `make manifest` |

## Why each demo command is what it is

Every demo above is a single `make` target, not a multi-step manual
procedure — matching the rest of this repo's "a tired 20-year-old at 3am"
bar (`08-runbook.md`). A judge asking "show me X" should get a command,
not a conversation.

## What's still a gap

- **Provenance for the vendor-channel benchmarks** (HPL/HPL-MxP/MLPerf
  Training container refs) is `TBD` pending NGC account access — see
  `07-applications.md`. Everything source-built (gcc, openmpi, spack, WRF,
  MFC) already has a real, verified commit or checksum.
- **AOCC/AOCL** are the two `versions.yml` entries with no public
  git/API to resolve against at all — direct downloads from AMD's
  developer portal, `TBD` until someone with a browser fills them in.
- Both gaps are the kind `make manifest`'s provenance table surfaces on
  its own — a judge asking to see it would see exactly this, not a
  cover-up.
