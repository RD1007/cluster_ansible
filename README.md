# scc_2026 — Team Phoenix cluster automation

Ansible automation for Georgia Tech Team Phoenix's **SC26 Student Cluster
Competition** cluster (two active Penguin Solutions nodes with dual AMD EPYC 9655 CPUs
and 4x RTX PRO 6000 Blackwell Server Edition GPUs per node, two Cornelis CN5000 Omni-Path NICs per node on one CN5000
switch, 10,000 W PDU cap; see [docs/00](docs/00-architecture.md)) plus the GT
"Pho" training cluster, preserved as a historical rehearsal reference.

See [`PLAN.md`](PLAN.md) for the full design, the rules-driven rationale
behind each decision, and shipped-vs-remaining status. `docs/` has one
numbered doc per subsystem.

## Ubuntu 26.04

The active competition cluster uses **brainard-6 at 10.0.0.1** as login node,
Slurm controller/accounting host and monitoring server. cxl05 and cxl07 are
the active compute nodes (384 CPUs, 8 GPUs). cxl09 was permanently retired
on November 17, 2026 (see [retirement record](docs/33-cxl09-retirement.md)). The NUC now serves homes, projects and shared Slurm software.
Old cxl09 user/application files were not recovered; existing backup archives are retained. Core GCC/MPI software
has been rebuilt on the NUC; see [shared toolchains and SSH](docs/31-shared-toolchains-and-ssh.md)
and [storage recovery](docs/30-nuc-shared-storage.md).
**Slurm 26.05.6 is installed from
source** under `/utilities/slurm/26.05.6`. Use the
[current Slurm operating and recovery runbook](docs/27-slurm-source-migration.md)
and [NUC/booth monitoring guide](docs/22-nuc-monitoring.md).
Benchmark submission files (HPL, HPL-MxP): [docs/30](docs/30-benchmark-submissions.md).
`inventories/cn5000` provides the reviewed SSH transport through the NUC.
The retired bastion is not used. The earlier CXL installation, shipping and
25.11 staging documents are historical references, not current deployment steps.

All managed nodes target **Ubuntu 26.04 LTS**. Pho and ubuntu-lab are
historical references; their files and the [single-node walkthrough](docs/12-ubuntu-single-node.md)
are retained. They are not current competition deployment instructions.

## Historical full-install quickstart

These full-install commands are for initial deployments. Do not run `make site`
or the legacy packaged-Slurm roles against the active source cluster. Its routine
checks and backup commands are in the source runbook above.

```bash
make deps                     # ansible-galaxy install -r requirements.yml
cp .env.example .env           # fill in real values; .env is gitignored
make check                     # lint + syntax-check + inventory graph — no network, no nodes
make ping                      # connectivity + preflight .env assertions
make site                      # full build: bootstrap -> security -> network -> gpu -> cxl -> slurm -> software -> monitoring
```

`make help` lists every target. Default inventory is `scc26` (the
hardware/application profile); `INV=pho` selects historical training data.
Routine competition operations use the explicit NUC/source-Slurm targets.

## Layout

- `inventories/` — `scc26` (competition) and `pho` (training), same roles
- `roles/` — one concern each; every role has its own `README.md`
- `playbooks/` — one per `make` target
- `group_vars/all/{versions,fabric,power,datadog}.yml` — the data every role
  derives from, so there is exactly one place to change a number
- `docs/` — architecture, runbook, and the CORE-readiness rubric mapping
- `patches/` — team modifications to third-party sources, with a generated index

## Status

Ubuntu 26.04 bootstrap, security/storage, CPU power hooks, Munge and Slurm
have passed on the CPU-only `ubuntu-lab` node (`pho-storage1`), including
one-task/four-task jobs and `make validate`. Patched GCC 13.4.0 also built
and passed language/sanitizer smoke tests. OpenMPI 5.0.8 passed four-rank
C/C++/Fortran communication tests under mpirun and Slurm PMIx. Remaining
software, multiple-node GPU/RDMA/CXL paths and monitoring still need live verification. See `PLAN.md` for the
broader design and remaining work.

## Configuration ownership

Repository cleanup does not deploy changes or require a reboot. Existing
entry-point playbooks remain available; they delegate shared operations.

| Concern | Maintained owner |
|---|---|
| Current topology and Slurm release | `vars/competition-cluster.json` |
| Public team identities and explicit shared gatech authorization | `vars/team-identities.json` |
| Shared software pins / CXL overrides | `vars/software-common.yml` / `vars/software-cxl.yml` |
| Source public Slurm configuration | source templates, published by `slurm_public_config` |
| Compute SSH/PAM files | `compute_pam`; callers retain backend and containment checks |
| Account records | `account_identity`; callers retain group, guest, key and home policy |
| NUC scrape configuration / exporter arguments | `nuc_monitoring/tasks/prometheus_config.yml` / `nuc_node_exporter` |
| Rack power thresholds | `vars/monitoring-policy.json`; check derived artifacts with `python scripts/render-monitoring-policy.py` |
| HPL and BLIS artifact pins | `vars/hpl-software.json`; `scripts/sync-hpl-pins.py` checks standalone recipe defaults |
| OPX host capability / workload choices | `vars/opa-runtime.json`; host login is enabled, OpenMPI/HPL overrides remain disabled, NCCL enabled |
| Shared mounts and exports | `storage_nfs`; `/utilities` keeps its separately guarded read-only workflow |
| Shared entry-point permissions | explicit inventory profile through `shared_directory`; stricter guest/access policy remains opt-in; reopening protected roots is refused |

The generic NVIDIA/package-Slurm implementations remain historical backends,
with ownership guards. The current cluster uses the qualified vendor workflow
and source Slurm. No driver, kernel, firmware, network, or access-policy
migration is implied by consolidation.

All three HPL paths are retained: `roles/benchmarks`, `hpl-ansible`, and the
native `scripts/hpl-hetero` / `scripts/hpl-mxp` installers. Container and native
release pins describe different artifacts. Standalone HPL keeps its historical
450 W default; the competition hardware profile explicitly supplies 600 W.
Migration receipts, recovery snapshots, independently reviewed safety checks,
and historical site data keep the values they recorded.
