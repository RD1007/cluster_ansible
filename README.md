# scc_2026 — Team Phoenix cluster automation

Ansible automation for Georgia Tech Team Phoenix's **SC26 Student Cluster
Competition** cluster (three Penguin Solutions nodes, dual AMD EPYC 9335,
4x RTX PRO 6000 Blackwell per node, switchless ConnectX-7 triangle, 10,000 W
PDU cap) plus the GT "Pho" training cluster used to rehearse before
competition hardware arrives.

See [`PLAN.md`](PLAN.md) for the full design, the rules-driven rationale
behind each decision, and shipped-vs-remaining status. `docs/` has one
numbered doc per subsystem.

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

Nothing here runs against real nodes yet — see `PLAN.md` for what's built
versus scaffolded. **No hardware exists to test against** until Fall 2026;
rehearsal happens on the `pho` inventory.
