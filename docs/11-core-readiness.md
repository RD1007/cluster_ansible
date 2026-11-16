# 11 — CORE Readiness

Source: the October 7, 2026 SC26 CORE webinar slides in
[SCC26 Core.pptx - SCC26_core.pptx.pdf](../SCC26%20Core.pptx%20-%20SCC26_core.pptx.pdf).
This replaces the earlier provisional mapping. The slides give the
evaluation format and category scores, although not every scoring detail.

## Format and scoring

Slides 4–6 and 11 describe a Day 2 interview at the team's table, before
certification/verification. It includes a hands-on section and Q&A.
Judges want to understand what the team did, why, and how it is actually
used. A fully mature production platform is not required.

| Category | Points | Share |
|---|---:|---:|
| HPC Account and Job Management | 20 | 40% |
| Monitoring | 8 | 16% |
| Network Security | 8 | 16% |
| Software Management | 8 | 16% |
| Overall Learnings | 6 | 12% |
| **Total** | **50** | **100%** |

The hands-on section is expected to take 10–15 minutes. Q&A answers
should take about two minutes each. Online syntax searches are permitted
within the committee's stated limits. Slide 6 mentions bonus opportunities
for the three category questions without specifying exact bonus values.

## Interview notes — deployed competition cluster, November 16

These are first-person talking points for Ryan's infrastructure work. The
application owners built/tuned their applications, and a teammate built Slurm
26.05.6; explain the integration and validation work without taking credit for
someone else's build. The current deployment is the NUC plus cxl05/07/09, not
the older single-node lab. The first-stage UFW rollout is deployed and verified; an external organizer-side
probe and a reboot test remain unverified.

### HPC Account and Job Management — 20 points / 40%

- I provisioned six named team accounts with SSH keys and consistent UIDs/GIDs
  across the login and compute nodes. Each has a private home stored on cxl09
  and mounted at the same path everywhere, so ownership remains consistent.
- I set up the Phoenix project group and shared project directory with setgid
  and default ACLs so teammates can collaborate while private homes stay private.
  Personal accounts have no sudo; gatech is the separate administrator. The
  existing shared gatech key access is intentionally retained, so this is not
  complete separation of which people can administer the cluster.
- I integrated the teammate's source-built Slurm 26.05.6: controller, accounting
  and MariaDB on the NUC, three compute daemons, shared software on cxl09 and
  matching MUNGE authentication. I corrected CPU/NUMA, memory and GPU registration
  and validated ordinary-user CPU, GPU, multi-node MPI and accounting checks.
- I configured/tested cgroup CPU, memory and GPU isolation, private job /tmp,
  and pam_slurm_adopt so compute SSH joins an allocation. Team per-user scheduler
  caps are unset; a separate guest-enrollment script records explicit limits and
  creates private accounts without team access. The interactive command now offers
  account-plus-Slurm enrollment as well as OS-only, save-only and read-only
  preflight modes.

Evidence: [source migration and acceptance](27-slurm-source-migration.md),
`scripts/enroll-user.py`, `roles/project_groups`, `playbooks/cluster_accounts.yml`,
and `roles/cluster_user_limits`. Acceptance jobs 149–154 exercised all six named
team identities and home/project writes. No new jobs were submitted for these
interview notes.

Hands-on rehearsal still needed: create a genuinely new project group and two
users, demonstrate collaboration and denied access for a nonmember, submit and
cancel a job, then remove login access and scheduler associations and verify a
fresh SSH attempt fails. The guest script alone does not create arbitrary project
memberships or implement offboarding. Decide how to retain project data; deleting
an account must not blindly delete shared files. Keep a current admin session open
and use temporary demonstration identities, never team accounts.

### Monitoring — 8 points / 16%

- I built a local Prometheus, Grafana and Alertmanager stack on the NUC, with
  exporters on the real compute nodes and a dedicated booth dashboard. It shows
  rack/node power, CPU utilization and temperatures, and utilization/temperature
  for all 12 GPUs, arranged consistently by node and GPU index.
- I made the competition PDU the authoritative source for the 10,000 W limit.
  Rack warnings are 9,000 W and severe alerts 9,500 W. Per-node chassis/BMC and
  GPU readings are diagnostic views, not additional watts to add to the PDU sum.
- I configured Discord notifications and recovery messages, grouped alerts,
  service/mount/disk/collector checks and missing-data detection. GPU temperature
  warnings are 95 C for 3 minutes and critical alerts 100 C for 30 seconds; compute
  CPU alerts also currently evaluate at 95/100 C. These notify people; they do not
  automatically cap power or shut down workloads.
- I tested alert logic with offline Prometheus fixtures and checked real scrapes
  and dashboards. NUC monitoring recovered in an earlier reboot test; a full
  reboot test of the current source-Slurm deployment remains deferred while users
  are working. For a sluggish job I compare queue/allocation, CPU/memory/I/O,
  GPU utilization/temperature/power and storage/network health before intervening.

Evidence: [monitoring runbook](22-nuc-monitoring.md), dashboard UID
`phoenix-booth`, `monitoring/prometheus/tests/phoenix-alerts.test.yml` and the
live Prometheus targets/rules pages. Alert threshold tests use synthetic offline
inputs, not deliberate overheating or fake production metrics.

### Network Security — 8 points / 16%

- I set up the NUC as the login host and gateway, with DHCP reservations and local
  DNS for node names, plus forwarding and persistent masquerading for compute
  downloads. This keeps changing site-facing connectivity out of application
  scripts; the compute nodes use the NUC for routing and name resolution.
- I configured key-based login, disabled direct root/password login on the NUC,
  separated ordinary users from sudo, and tested compute SSH adoption into Slurm
  allocations. Credentials, webhook URLs, MUNGE keys and private backups stay
  outside Git. Public SSH keys are configuration, not private credentials.
- I kept Grafana, Prometheus, Alertmanager and MariaDB listeners local to the NUC;
  users reach the dashboard locally or through SSH forwarding. I inspected actual
  listeners and paths rather than assuming a service is private because it has
  authentication.
- I audited, prepared and isolated-tested interface/source-restricted UFW rules
  with rollback,
  preserving DNS, DHCP, NTP, NFS, MPI/Slurm and gateway NAT. This is now deployed on all four hosts, with live private-path and job/MPI
  acceptance. Broad legacy NFS-export findings remain, and an external scan has
  not been performed. Do not claim the proposed four-subnet separation exists;
  the current private IPv4 network is shared.

Evidence: [verified security plan](23-competition-access-policy.md) and
[gateway runbook](24-nuc-gateway.md). The public-interface policy is deployed; an organizer-side probe remains
unverified. No access to the retired bastion is needed.

### Software Management — 8 points / 16%

- I used version-controlled Ansible roles and inventories to manage the NUC and
  each compute node by role, keeping software versions and topology in shared
  catalogs rather than making every application script know every host address.
- I provided shared software paths and Lmod compiler/CUDA/MPI modules, so users
  can select their environment without replacing the system compiler. The source
  Slurm prefix is /utilities/slurm/26.05.6; the controller uses explicit paths
  and mount dependencies rather than a user's interactive .bashrc.
- I supported application-specific environments with Apptainer and repaired the
  host's path-specific AppArmor/user-namespace issue, verifying container startup
  as an ordinary user through Slurm. Application owners retain responsibility for
  model correctness, tuning and application-specific dependencies.
- I integrated the teammate's NVIDIA/CUDA/Cornelis setup and source Slurm build,
  repaired Cornelis APT signing with a repository-scoped key, and retained build
  provenance, configuration snapshots and recovery instructions. We preserve
  working MPI/fabric settings rather than rerunning stale package-based roles.

Evidence: [source Slurm runbook](27-slurm-source-migration.md),
[Apptainer repair](28-apptainer-userns.md), the shared software/version catalogs,
`module list`, and the team's real application job scripts. Do not claim every
optional role in the repository is installed or that all three HPL paths were
independently validated.

### Overall Learnings — 6 points / 12%

- Consistent identities are essential for NFS: sharing directories is not enough
  if numeric UIDs/GIDs, group permissions and home paths disagree across hosts.
- A successful build is only one part of deployment. We had to reconcile service
  units, runtime libraries, authentication, GPU plugins, CPU/NUMA registration,
  configuration discovery and accounting before real user jobs worked.
- I learned to distinguish evidence from assumptions: missing monitoring data is
  not zero load, GPU power is not total rack power, and a network timeout does
  not prove a host firewall blocked a connection.
- Reproducibility and safe changes matter while teammates are using the cluster.
  I kept configuration in Git, credentials separate, tested narrow changes,
  preserved backups and legacy recovery data, and deferred disruptive tests and
  firewall activation until a reviewed maintenance window.

For each answer, use the same short structure: what I did, why it mattered, and
one real example or check. Be candid about remaining work; the rubric rewards
understanding and intent, not claims of a finished production platform.
