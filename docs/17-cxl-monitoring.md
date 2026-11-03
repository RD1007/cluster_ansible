# CXL monitoring: offline staging and competition activation

Target hosts: **cxl05, cxl07, cxl09 only**. bigbang0 is solely the SSH
bastion and is not managed. The servers ship November 4, 2026; GitHub
Education benefits may not activate until November 5. No temporary Datadog
trial or API key is needed for staging.

## Before shipping

```bash
INV=cxl ENV_FILE=.env.cxl make monitoring-stage
```

This installs Agent **7.82.3**, its bundled integrations and a local
shared-mount check. It creates permanent systemd masks for the Agent,
system-probe, process, trace, security, OTel and auxiliary telemetry services **before** package
installation. Package post-install service starts are suppressed. The
supplemental Slurm timer is stopped and disabled. No API key is written
in offline mode, even if the controller environment contains one.

The inventory defaults to offline mode, so ordinary `make monitoring`
with this inventory also stages rather than activates. Configuration and
masks are on disk and survive reboots; staging does not reboot nodes.

| Prepared collection | Nodes | Activation policy |
|---|---|---|
| CPU, memory, network and default host checks | All three | Baseline activation |
| Capacity of /, boot paths, /projects, /shared/home | All three | Baseline activation |
| Shared-mount presence service checks | All three | Baseline activation |
| Slurmd and Munge process health | All three | Baseline activation |
| Slurm controller/accounting/MariaDB and NFS-server process health | cxl09 | Baseline activation |
| Slurm partitions, queue, accounting and shares | cxl09 | Baseline activation |
| Local Slurm job/PID statistics | All three | Baseline activation |
| Native NVML GPU monitoring for four GPUs/node | All three | Disabled until entitlements confirmed |
| Slurmd logs, plus controller/accounting logs on cxl09 | All three | Disabled until entitlements confirmed |
| Filtered NVIDIA/Xid kernel journal events | All three | Disabled until entitlements confirmed |
| Supplemental custom job gauges via local DogStatsD | cxl09 | Disabled; optional |
| PDU/SNMP wall power | None yet | Requires hardware and verified profile |

Inactive GPU/log profiles are under `/etc/datadog-agent/prepared/`, outside
`conf.d`. Agent user membership and Slurm log ACLs are prepared now. They
do not grant sudo or job-submission privileges. Hostnames are
`phoenix-cxl05`, `phoenix-cxl07`, `phoenix-cxl09`; Slurm checks run every
60 seconds. CPU and network checks are built into the Agent's normal host
collection; no separate per-node exporter is needed.

Mount checks inspect `/proc/self/mountinfo`; they detect missing mounts,
not a hung NFS server. Capacity checks and NFS-server process checks add
coverage. `/projects` and `/shared/home` currently share cxl09's root
filesystem. GPU power does not equal total wall power. No PDU is available.

## Local validation while offline

Persistent services must stay masked and inactive. One-shot check commands
print results locally; do not start the Agent daemon for testing.

```bash
ssh -J gatech@209.234.162.155 gatech@cxl09 \
  'systemctl is-enabled datadog-agent; systemctl is-active datadog-agent'
```

Expected: `masked`, `inactive` (systemctl returns nonzero for these states).
Repeat for cxl05 and cxl07. The deployment itself checks all service masks
and that no Datadog processes remain running. GPU discovery with
`nvidia-smi` is local and does not enable Datadog GPU Monitoring.

Authenticated intake, host visibility, alert delivery and billing
entitlements cannot be verified without the student organization. A
reboot is not required by the monitoring installation.

## Recorded staging result: November 3, 2026

Deployment completed successfully on cxl05, cxl07 and cxl09. On each node:

- Agent 7.82.3 installed; US5 configured; deployed API key empty.
- CPU, memory, network, uptime, disk, process, Slurm and shared-mount
  one-shot checks passed as dd-agent with zero check errors.
- NVML initialized and detected four GPUs (twelve total); kernel BTF present.
- Active and prepared YAML parsed successfully.
- Slurmd log readability and kernel-journal access were checked as dd-agent
  on all three nodes.
- All eleven listed Datadog service units were masked and inactive after
  testing; no Datadog processes remained. The head-node job timer was
  stopped and disabled.

`make check` passed lint, inventory/configuration tests and every playbook
syntax check. No reboot or Datadog intake test was performed. Live native
GPU collection and log ingestion remain untested until their products are
authorized and activated. No applications or MPI settings were changed.

## At the competition

Create the student Datadog organization in **US5**. Save its API key
privately on the Ansible laptop, in the ignored file
`/home/ryan/School-Assignments/super-computing/cluster_ansible/.env.cxl`:

```ini
DD_API_KEY=YOUR_PRIVATE_KEY
DD_SITE=us5.datadoghq.com
```

```bash
chmod 600 .env.cxl
INV=cxl ENV_FILE=.env.cxl make monitoring-activate
```

Activation verifies the API key against the US5 API before unmasking and
starting the core Agent. It uses the already installed package and check
files. The core Agent is enabled for reboot startup. GPU Monitoring, log
ingestion, APM, process-collection and security products remain disabled.
No application key is required for this baseline collection.

If shipping changes the access path or node addresses, first update the
private CXL address/bastion variables, verify SSH, and apply the matching
cluster name-resolution/firewall configuration. Datadog needs DNS and
outbound HTTPS to its US5 endpoints.

```bash
ssh -J gatech@209.234.162.155 gatech@cxl09 \
  'sudo -n datadog-agent status'
```

Repeat on cxl05 and cxl07. Confirm all three hosts, Slurm checks and storage
metrics arrive in the US5 organization. Host availability alerts and
threshold dashboards are a separate account-side step; API-managed
monitors remain disabled (`dd_manage_monitors: false`).

Only after confirming the education plan covers the desired GPU/log
features, explicitly enable them:

```bash
INV=cxl ENV_FILE=.env.cxl make monitoring-activate \
  ANSIBLE_ARGS='-e datadog_agent_gpu_monitoring_enabled=true -e datadog_agent_logs_enabled=true'
```

Either flag can be enabled separately. This renders the staged profiles
into active configuration and allows system-probe only when GPU Monitoring
is enabled. Once adopted, persist the approved flags in the inventory so
future runs retain them. Verify twelve GPUs in the UI and check log intake.
No exporter, driver or CUDA installation is needed at this step.

To return to offline mode, run `make monitoring-stage` with the same
inventory/environment. This clears the deployed API key and stops/masks
telemetry again.

## Version and implementation references

Agent 7.82.3 includes the 7.82.1 Hopper/Blackwell multi-GPU kernel-panic fix
and 7.82.2 NVML concurrency fixes; 7.82.0 is excluded. The official Ansible
role's `system_probe_other_config` renders GPU settings at the top level
of system-probe.yaml. NVML checks and integration behavior should still be
verified against the actual competition environment before enabling the
GPU product. Application/benchmark validation is deferred.

- [GPU Monitoring setup](https://docs.datadoghq.com/gpu_monitoring/setup/)
- [Agent releases](https://github.com/DataDog/datadog-agent/releases/tag/7.82.3)
- [Slurm integration](https://docs.datadoghq.com/integrations/slurm/)
- [Agent commands](https://docs.datadoghq.com/agent/configuration/agent-commands/)
- [API keys](https://docs.datadoghq.com/account_management/api-app-keys/)
