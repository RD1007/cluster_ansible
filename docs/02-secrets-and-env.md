# 02 — Secrets and `.env`

`.env.example` is the single site/secret file, committed with placeholders.
`.env` is gitignored. `scripts/env.sh` exports it; the Makefile sources
that script before every target that touches a node; `group_vars/all/00-env.yml`
maps each key into an Ansible variable via `lookup('ansible.builtin.env', ...)`
exactly once, so a renamed environment variable only ever touches that one
file.

## What's required vs. what defaults

Most keys have a sensible fallback baked into `00-env.yml` (`fabric_mode`,
`power_budget_watts`, `dd_site`, ...) specifically so `make check` — which
never sources `.env` — still renders something sane. A handful have **no**
safe default, because a fake one would be actively misleading:
`SLURM_DB_PASSWORD` is required. HEAD_NODE and COMPUTE_NODES default to
inventory membership. PDU_HOST and DD_API_KEY are required when
preflight_monitoring_enabled is true; the ubuntu-lab inventory disables
monitoring and those checks. DD_APP_KEY is used only for opt-in Datadog
API operations. See docs/12-ubuntu-single-node.md for a dedicated lab env.

## Topology keys differ by inventory

`CLUSTER_NAME`, `HEAD_NODE`, `COMPUTE_NODES`, `NFS_SERVER`, `NFS_EXPORT`
mean something different on `scc26` versus `pho`. Recommended usage:
**leave them unset in `.env`** and let whichever inventory `INV=` points
at supply its own default (see the header comment in each inventory's
`00-env.yml`); only set one for a deliberate one-off override, and unset it
again before switching `INV`.

## What's deliberately *not* here

**Pinned software/container versions.** Provenance is a judged artifact
(SC26 requires a source URL or commit hash per component, ready to demo)
and belongs in git history, not an untracked file — see
`group_vars/all/versions.yml` and `roles/cache_sources/README.md`.

## If you'd rather not have a plaintext `.env` on your laptop

Ansible Vault is the alternative for anyone who prefers secrets encrypted
in the repo instead of sitting in a gitignored file: `ansible-vault encrypt`
a vars file and reference it from `group_vars/all/`, or vault-encrypt
individual values inline. Not wired up here — `.env` is simpler for a
laptop only one of six students needs to configure, and the DD/PDU/Slurm
secrets it holds are scoped to a competition that ends in a week anyway.
