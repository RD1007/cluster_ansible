# November 4 shipping status and NUC preparation

Datadog has been removed from cxl05/cxl07/cxl09. Its packages, account,
configuration, repositories/keyrings, log ACLs, units/masks, supplemental
Slurm sender and residual SysV links are removed. CXL inventory and the
monitoring entry-point guard prevent reinstallation/activation. Ansible
remains the deployment tool; Prometheus/Grafana is the planned monitoring
system. Host/GPU exporters and Slurm/shared-mount/service textfile collection are
now installed; see [exporter setup](20-cxl-prometheus-exporters.md). The NUC
Prometheus/Grafana server is still pending.

## Verified before shipping

- Key-based SSH and noninteractive sudo worked on all three nodes.
- SSH uses socket activation: ssh.socket is active/enabled. ssh.service
  being disabled does not mean SSH is unavailable after reboot.
- Munge, slurmd, Chrony and firewalld are active/enabled on all three nodes.
- cxl09's slurmctld, slurmdbd, MariaDB and NFS server are active/enabled.
- Chrony reports normal synchronization; the observations were within a
  millisecond of its reference clock.
- Every software mirror reports both members present, `[UU]`; capacity is
  available. SMART tools were absent, so this is not a full SSD health test.
- Shared project/home NFS mounts are present on cxl05/cxl07, with cxl09's
  corresponding bind paths. NHC binary and configuration are present.
- No Ubuntu or managed reboot-required markers were present.
- Native OPX MPI and GPU-memory RDMA were already validated through both
  adapters, covering all twelve GPUs. No new benchmark was run for shipping.
- Encrypted configuration/accounting and controller workspace backups exist.
  Their integrity was verified; they exclude user/application datasets.

## Complete with the team before handing machines to the carrier

1. Confirm whether the Cornelis switch and the matching cables are shipping.
   Current topology uses one switch; a direct-connect design has not been
   configured or validated.
2. Have application owners save their work and back up required shared
   datasets/project/home contents to an external destination. Configuration
   snapshots do not contain them. NFS server root/project/home currently
   share one filesystem, observed at roughly 311 GiB used during this audit.
3. Keep a separate secure copy of the encrypted archives and their recovery
   passphrase, plus the existing working administrator SSH identity and
   BMC/console instructions. The old jump host will not be a reliable
   competition recovery dependency.
4. Agree on the competition management network: DHCP/reservations, gateway,
   DNS and NUC source IP/firewall access. A private MAC/address record is in
   the NUC handoff. Do not readdress the working lab remotely just to guess
   the competition arrangement.
5. Let the shipping operator stop jobs and perform the final clean shutdown
   once everyone is done. This task did not drain nodes, cancel jobs,
   reboot or shut down hardware.

## Work that remains before competition, but does not require a rebuild now

- All twelve GPU power limits were still 600 W (also their defaults).
  The proposed 450 W competition policy is not applied. CPU/GPU/wall-power
  budgeting and a measured PDU test remain required; GPU power alone is
  not a wall-power guarantee. No power cap was changed during this task.
- cxl-monitor/ndctl-monitor fail on cxl05/cxl09. The recorded reasons are
  cxl monitor built without libtracefs support and ndctl finding no DIMMs
  to monitor. These are monitoring gaps, not proof of failed CXL memory.
  No service/driver/memory reconfiguration was attempted to hide them.
- Prometheus/Grafana on the NUC needs deployment against the software the
  team plans to provide. Node/GPU/Slurm exporters are now installed and can
  be scraped once NUC networking/firewall access is configured.
- IPoIB addresses are not assigned. Native OPX MPI/RDMA already works;
  reserve addresses and confirm topology before enabling IPoIB.
- NCCL transport/application validation remains separate from the verified
  MPI path. Application owners should identify their runtime/container.
- OPA CPU registration-resource fallbacks and adapter-1 throughput remain
  performance follow-ups; no global hugepage tuning was applied.

The portable NUC handoff is under ignored `local/nuc-handoff/`; its README
contains setup commands. The NUC's address/account does not exist yet, so
no transfer or deployment to it has occurred. It preserves the current
working tree as well as main history. The recovery key and laptop private
SSH key are deliberately not inside the handoff archive.

See [monitoring/NUC preparation](17-cxl-monitoring.md) and
[rebuild/recovery](18-cxl-rebuild-and-recovery.md). Private observations and
logs are in `local/shipping-readiness-2026-11-04/` and
`local/datadog-retirement-2026-11-04/` on the workstation.
