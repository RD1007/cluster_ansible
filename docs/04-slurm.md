# 04 — Slurm on Ubuntu 26.04

This document preserves a historical deployment workflow. For the running
competition cluster, use [the source Slurm runbook](27-slurm-source-migration.md)
and [NUC monitoring](22-nuc-monitoring.md). Do not apply the package-based
installation or `make site` instructions below to the active cluster.

`make slurm` applies munge → slurm_build → slurm_dbd → slurm_controller →
slurm_compute. The historical slurm_build role now installs Ubuntu's
slurm-client, basic plugins and libpmix-dev on every node. GPU nodes also
get slurm-wlm-nvml-plugin from multiverse; no build host or RPM output is
required. Controllers, compute daemons and slurmdbd use native apt packages
and systemd units. The MariaDB plugin comes from slurm-wlm-mysql-plugin.

Munge creates the fixed UID/GID before package installation and distributes
the head's key. The database role creates the accounting DB and manages
the database user idempotently through ansible.mysql. The controller
renders node topology from facts or slurm_node_spec, reserves 5% of memory
when using facts, creates QOS/accounts and enables configless scheduling.
GPU resources are only declared when GPU nodes exist.

Run make gpu first to install CPU governor settings and the controller's
prolog/epilog scripts, even on CPU-only nodes. Run the security/storage
stage before Slurm. Follow [the Ubuntu lab walkthrough](12-ubuntu-single-node.md)
for a complete first-node test and the ryan scheduler association.

`make manifest` records actual installed Slurm/PMIx package versions.
Archive package revisions must be pinned or snapshotted before competition
freeze. The versions.yml entries identify these as Ubuntu archive packages,
not the former upstream source pins.
