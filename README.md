# scc_2026 — Team Phoenix cluster automation

Ansible automation for Georgia Tech Team Phoenix's **SC26 Student Cluster
Competition** cluster (three Penguin Solutions nodes: dual AMD EPYC 9655 on
nodes 1-2 and dual EPYC 9355 on node 3, 4x RTX PRO 6000 Blackwell Server
Edition per node, two Cornelis CN5000 Omni-Path NICs per node on one CN5000
switch, 10,000 W PDU cap; see [docs/00](docs/00-architecture.md)) plus the GT
"Pho" training cluster used to rehearse before
competition hardware arrives.

See [`PLAN.md`](PLAN.md) for the full design, the rules-driven rationale
behind each decision, and shipped-vs-remaining status. `docs/` has one
numbered doc per subsystem.

## Ubuntu 26.04

The active competition cluster uses **brainard-6 at 10.0.0.1** as login node,
Slurm controller/accounting host and monitoring server. cxl05/cxl07/cxl09 are
compute nodes; cxl09 retains shared storage. **Slurm 26.05.6 is installed from
source** under `/utilities/slurm/26.05.6`. Use the
[current Slurm operating and recovery runbook](docs/27-slurm-source-migration.md)
and [NUC/booth monitoring guide](docs/22-nuc-monitoring.md).
`inventories/cn5000` provides the reviewed SSH transport through the NUC.
The retired bastion is not used. The earlier CXL installation, shipping and
25.11 staging documents are historical references, not current deployment steps.

All managed nodes target **Ubuntu 26.04 LTS**. For the fresh CPU-only
pho-storage1 node, follow [the staged single-node walkthrough](docs/12-ubuntu-single-node.md)
using `INV=ubuntu-lab` and `ENV_FILE=.env.ubuntu-lab`. The defaults below
still target the three-node competition inventory.

## Quickstart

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
competition cluster); `INV=pho make site` targets the GT training cluster
instead — every role is written to run identically against both.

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
