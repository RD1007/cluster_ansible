# datadog_agent

Installs and configures the Datadog Agent by calling the official
`datadog.dd.agent` role (from the `datadog.dd` collection,
`requirements.yml`) rather than hand-rolling package management — reuses
its real, verified variable names (`datadog_config`, `system_probe_config`,
`datadog_checks`), confirmed by installing the collection and reading its
own README/defaults rather than guessing at the shape.

Assembles that config from smaller pieces defined in `defaults/main.yml`
(base identity, GPU, PDU SNMP check, slurm/GPU-kernel logs) and
`combine()`s only the ones that apply to a given host — GPU config only
where `has_gpu`, the PDU check only on `head` (one poller for the one
physical PDU, not one per node). Each piece is easy to find and change on
its own rather than one flat, hard-to-read dict.

**Genericity**: `dd_api_key`/`dd_site`/`dd_name_prefix`/`dd_env`/`dd_tags`
all come from `.env` via `group_vars/all/00-env.yml` — no org, team, or
account name from any real Datadog org appears here.

Also deploys a small `squeue`-polling script + systemd timer (head only,
every minute) that submits `slurm.jobs.running`/`slurm.jobs.pending` via
DogStatsD — nothing else in this repo gets Slurm state into Datadog, and
the booth dashboard's job-throughput widget (`datadog_monitors`, Phase 9)
reads exactly this.

## Usage

```bash
make monitoring
```
