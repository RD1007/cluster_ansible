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

For **cxl05/cxl07/cxl09 through bigbang0**, use the dedicated
[CXL deployment walkthrough](docs/14-cxl-deployment.md) and `INV=cxl`.
bigbang0 is an unmanaged jump host; cxl09 hosts the controller and storage.
For rebuild order and encrypted configuration backups, see the
[CXL recovery guide](docs/18-cxl-rebuild-and-recovery.md).
Current pre-shipping observations and remaining work are in the
[shipping and NUC handoff status](docs/19-cxl-shipping-and-nuc.md).

All managed nodes target **Ubuntu 26.04 LTS**. For the fresh CPU-only
pho-storage1 node, follow [the staged single-node walkthrough](docs/12-ubuntu-single-node.md)
using `INV=ubuntu-lab` and `ENV_FILE=.env.ubuntu-lab`. The defaults below
still target the three-node competition inventory.

## Quickstart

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
