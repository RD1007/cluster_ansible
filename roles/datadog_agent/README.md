# Datadog Agent

For deployment and activation commands, see [the CXL monitoring runbook](../../docs/17-cxl-monitoring.md).

The wrapper uses the official `datadog.dd.agent` role for Agent 7 package
management and configuration. Baseline checks cover host metrics, Slurm,
service processes, disk capacity and shared-mount presence. The GPU
system-probe block is passed through `system_probe_other_config`.

CXL defaults to offline staging: persistent service masks are installed
before package installation, no API key is deployed, and the job-metric
timer stays disabled. GPU Monitoring and log ingestion have independent
opt-in flags and remain disabled during baseline activation. Their
profiles and required log-read permissions are prepared in advance.

`make monitoring-activate INV=cxl ENV_FILE=.env.cxl` validates the private
API key at the selected site before unmasking and enabling the core Agent.
The playbook never targets bigbang0. API-managed dashboards/alerts and PDU
polling remain separate, disabled stages.
