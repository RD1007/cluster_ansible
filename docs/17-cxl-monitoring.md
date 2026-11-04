# CXL monitoring and NUC handoff

Datadog was retired on November 4, 2026. The CXL inventory sets
`datadog_retired: true` and `monitoring_enabled: false`; the old Datadog
entry point refuses installation/activation for this inventory. Do not run
the historical staging or activation commands from earlier revisions.

To repeat its explicit removal:

```bash
INV=cxl ENV_FILE=.env.cxl make monitoring-remove
```

The removal targets only cxl05/cxl07/cxl09, one at a time. It purges only
the Agent and signing-key packages, removes Datadog units/masks, its Slurm
submission timer/script, repository/key files, service account and log ACLs.
It does not run autoremove or change NVIDIA, Cornelis, MPI, Slurm or NFS
services. Older encrypted snapshots intentionally retain historical
configuration; they are not a request to reinstall Datadog.

## Replacement plan

The intended monitoring system is Prometheus/Grafana on the future Ubuntu
26.04 NUC. Ansible is the deployment/control tool, not a replacement metrics
collector. The team-provided monitoring software and the NUC are not yet
available; the Prometheus/Grafana server remains pending. Compute-node exporters are
now managed separately; see [CXL exporters](20-cxl-prometheus-exporters.md).

Required coverage remains host CPU/memory/disk/network, NFS/shared mounts,
Slurm controller/accounting/node health, NVIDIA GPU utilization/temperature/
power, and eventual PDU wall power. GPU power is not total wall power. The
PDU is not yet available, and application metrics/NCCL validation remain
with application owners. The NUC stack should scrape the installed standard host and NVML metrics
and the documented Slurm/health textfile metrics; adapt dashboards to those
names. PDU collection and application-specific metrics remain separate.

## Bring up the NUC as an Ansible controller

The portable handoff is generated under the ignored `local/nuc-handoff/`
directory. Its README records the exact artifact paths and controller
versions; no SSH destination has been assumed and nothing was deployed to
a NUC or to bigbang0.

On the Ubuntu 26.04 NUC, install Python 3, venv, Git, GnuPG, OpenSSH client,
and Make. Create a controller venv using the supplied pinned requirements,
restore the repository bundle and saved workspace, and unpack the supplied
Ansible collections. The handoff README contains the copy/paste sequence.
Run offline syntax/inventory checks before any deployment.

The encrypted workspace includes `.env.cxl` and the captured Cornelis
installer. Transfer its recovery passphrase separately and keep it private.
The laptop's private SSH key is deliberately excluded. Enroll a NUC public
key once it exists, or use the existing authorized workstation identity
through a trusted operator-controlled SSH agent. Update `SSH_KEY` in the
NUC's private environment file to the identity actually available there.

Ansible control/monitoring on the NUC does not itself move slurmctld,
slurmdbd, MariaDB or NFS away from cxl09. Migrate those services separately
with accounting/key/state recovery and an explicit maintenance plan.

## Management access after shipping

Current nodes obtain their management addresses through DHCP on eno1np0:
cxl05 10.22.51.5, cxl07 10.22.51.7, cxl09 10.22.51.9, gateway/DNS
10.22.255.254. The firewall permits SSH from the existing bastion's internal
address and trusts the three existing node addresses. These are current
lab observations, not confirmed competition-site addressing.

Before connecting the competition LAN, agree on DHCP/reservations, gateway,
DNS, routing and NUC source address. One possible continuity plan is to
reproduce the existing private LAN/gateway on an isolated competition
network; do not duplicate bigbang0's live IP while connected to its lab LAN.
An alternative requires updating node firewall/host records from a working
console or already-authorized access path. Changing only the public
ProxyJump destination will not bypass source-restricted firewalls.

Keep a BMC/physical console path and the current working administrator key.
The old bastion is not a permanent dependency that can simply be assumed
present at competition. Confirm whether the Cornelis switch ships; do not
apply the older ConnectX triangle configuration or guess IPoIB addressing.
