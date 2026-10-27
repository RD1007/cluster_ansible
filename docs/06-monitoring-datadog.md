# 06 — Monitoring (Datadog)

Four roles: `datadog_agent` (install + config, calling the official
`datadog.dd.agent` role rather than hand-rolling package management),
`datadog_gpu` (version assertions + the optional DCGM exporter),
`datadog_pdu` (SNMP against the competition PDU), `datadog_monitors`
(monitors/dashboards as code, opt-in). Each has a `README.md` with the
mechanism; this doc covers the two things that don't belong in any single
role: the deprecated-integration trap, and network compliance.

## The integration a team would reach for first is deprecated

The DCGM Exporter check is
[flagged legacy](https://docs.datadoghq.com/integrations/dcgm/). Native
GPU Monitoring is the default here (`datadog_gpu_backend: native`) — on
bare metal, **both** `datadog.yaml`'s `gpu.enabled` **and**
`system-probe.yaml`'s `gpu_monitoring.enabled` are required; editing only
the first loads no eBPF module and yields zero metrics. Both
`datadog-agent` and `datadog-agent-sysprobe` need to restart, which is
exactly what calling the real `datadog.dd.agent` role handles — see
`roles/datadog_agent/README.md`.

`roles/datadog_gpu` asserts Agent ≥ 7.80 (pinned away from 7.82.0, a known
kernel-panic bug), kernel ≥ 5.8 (Ubuntu 26.04 satisfies this), driver ≥ 450.51 —
before any of this installs, not discovered after.

## Network compliance

Datadog must be **provably** network-compliant under the SCC rules:
outgoing connections only, all logged and inspected, over the one shared
uplink; no VPN, proxy, tunnel, or remote desktop; public sites only. The
Agent qualifies as-is — outbound HTTPS to a public Datadog intake, no
inbound path, no proxy, no remote access into the cluster. State this
plainly to a judge if asked; it's not a workaround, it's what the Agent
already does.

If the uplink drops mid-run, the Agent buffers through it. DCGM/`nvidia-smi`
CSV logging to local disk (not built here — see `roles/datadog_gpu`'s
known limits) is the documented fallback if a longer outage needs a local
record.

## Never calls the API by default

`dd_manage_monitors: false` (`group_vars/all/datadog.yml`) and every
API-touching task in `roles/datadog_monitors` is additionally gated on
`ansible_check_mode` — `--check` renders every monitor/dashboard payload
to stdout and calls nothing, regardless of that flag. See
`roles/datadog_monitors/README.md` for both gates and why neither one
alone is the guarantee PLAN.md asks for.

## Genericity

Every monitor, dashboard, and tag templates from `dd_name_prefix` (default
`scc26`) and reads `DD_API_KEY`/`DD_APP_KEY`/`DD_SITE` from `.env` — no
org, team, dashboard, or monitor name from any real Datadog account
appears anywhere in this repo.

## The booth display

`make booth` (`playbooks/dd_monitors.yml --tags booth`) applies the
dashboards and prints the booth dashboard's URL — Ansible has no way to
control which browser on which machine actually shows it on the venue's
back wall, so printing the URL for a student to open there is as far as
automation goes. The dashboard itself doubles as the SCC rules' required
"visualization of the team's work" display *and* shows CORE judges the
monitoring story without a separate demo.
