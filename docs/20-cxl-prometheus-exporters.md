# CXL exporters for the NUC

Deploy/reapply with:

```bash
INV=cxl ENV_FILE=.env.cxl make exporters
```

Only cxl05/cxl07/cxl09 are targets. The NUC runs the future Prometheus/Grafana
server and Ansible controller; bigbang0 remains an unmanaged jump host.

## Installed endpoints and metrics

| Nodes | Endpoint | Collection |
|---|---|---|
| All three | http://NODE:9100/metrics | Node Exporter 1.10.2: CPU, memory, disk, filesystem, network and kernel/NFS counters where available |
| All three | http://NODE:9835/metrics | nvidia_gpu_exporter 1.17.0, native NVML: GPU utilization, used/free/total memory, temperature, watts and power limits |
| All three | Port 9100 textfiles | Expected /projects and /shared/home mounts, core service health, collection timestamp/success |
| cxl09 | Port 9100 textfiles | Slurm nodes, configured/allocated CPUs and GPUs, state flags, partitions and current queue counts |

The GPU exporter uses the installed NVIDIA library, with no driver/CUDA/DCGM
installation. Its fixed fields are collected every 30 seconds. Per-process
GPU collection, PCIe throughput sampling and compute diagnostics are not
enabled. It runs under the unprivileged local cxl-metrics service account.
The Node Exporter package uses its own unprivileged prometheus account.

The cxl-health-metrics timer runs every 60 seconds. It reads mountinfo to
check that the expected NFS/bind mounts exist, and checks systemd status.
On cxl09 it additionally runs bounded, read-only `scontrol show nodes
--json` and `squeue --json` commands as cxl-metrics. It does not connect
to MariaDB, expose database credentials or submit/cancel Slurm jobs.

Important metric names:

- `node_cpu_seconds_total`, `node_memory_MemAvailable_bytes`,
  `node_filesystem_avail_bytes`, and standard `node_network_*` metrics.
- `nvidia_smi_power_draw_watts`, `nvidia_smi_power_limit_watts`,
  `nvidia_smi_temperature_gpu`, `nvidia_smi_memory_used_bytes`,
  `nvidia_smi_memory_total_bytes`, `nvidia_smi_utilization_gpu_ratio`.
- `cxl_mount_present{mountpoint=...}` and `cxl_service_active{service=...}`.
- `cxl_health_collection_success` and
  `cxl_health_collection_timestamp_seconds`.
- `cxl_slurm_nodes_total`, `cxl_slurm_cpus_total`, `cxl_slurm_gpus_total`,
  `cxl_slurm_cpus_allocated`, `cxl_slurm_gpus_allocated`,
  `cxl_slurm_nodes{state=...}`, `cxl_slurm_partition_*`,
  `cxl_slurm_jobs_in_queue{state=...}`, `cxl_slurm_collection_success`,
  and `cxl_slurm_collection_timestamp_seconds` (cxl09 only).

Slurm state flags can overlap, and a physical node can belong to multiple
partitions. Cluster totals count unique nodes; partition totals must not be
summed as physical cluster capacity. Queue gauges describe the current
squeue response, not historical completed-job/accounting counters. The
service gauges include slurmctld, slurmdbd, MariaDB and NFS on cxl09.

## NUC access and scraping

Services listen on the management network and start at boot. Existing
firewall policy trusts the three cluster nodes and restricts other clients.
The deployment does not globally open exporter ports. When the NUC's actual
private address is assigned, add its /32 to inventory:

```yaml
cxl_exporters_scrape_sources:
  - NUC_PRIVATE_IP/32
```

Replace the placeholder with an actual IPv4 address; it is intentionally
not a runnable default. Reapply `make exporters`. The role adds only its
source-restricted TCP rules for ports 9100 and 9835 and removes rules for
sources previously recorded by this role when they leave the list. This
does not solve the separate NUC-to-node SSH/DHCP/gateway handoff; arrange
that first with the management-network owner.

Merge `monitoring/prometheus/cxl-scrape.yml.example` into the provided NUC
stack, updating lab addresses for the competition network. Use a 60-second
scrape interval and 15-second timeout initially. No cloud API key is needed.
Grafana must use the actual metric names above; DCGM-specific dashboards
will not automatically match the NVML exporter's nvidia_smi schema.

## Validation and limits

The playbook fetches each localhost endpoint and requires host metrics,
healthy expected mounts/services, and four power/temperature/memory series
per node. On cxl09 it requires successful Slurm collection with 3 nodes,
448 configured CPUs and 12 configured GPUs. Update those expectations if
the reviewed scheduler hardware layout changes.

Unit tests cover missing/wrong shared mounts, failed health commands,
corrupted download rejection, Slurm optional-number job fields, typed GRES
indices, overlapping partitions and invalid/duplicate node data. A Slurm
query/schema failure emits collection_success=0 and omits resource totals;
it does not report zero resources as a healthy result.

An upstream Slurm exporter 0.24 was evaluated but rejected after returning
zero nodes/CPUs and JSON decoding errors with this Slurm 25.11 installation.
Its service and binary were stopped/removed. Slurm metrics therefore come
from the tested textfile collector, not a separate port 9341 endpoint.

Alert on Prometheus `up=0`, missing expected metrics, collection_success=0,
health/Slurm timestamps older than two collection intervals, missing shared
mounts, inactive core services and an unexpected GPU count. Optional Node
Exporter collectors for unused hardware/filesystems may return no data;
CPU, memory, filesystem, netdev and textfile collectors are explicitly
validated. CPU-energy/RAPL and every optional collector are not guaranteed.

These mount checks detect presence/type, not hung NFS I/O. Service-active
checks do not prove database query performance or accounting completeness.
Disk filesystem metrics are not SMART health tests. GPU watts exclude CPU,
memory, networking, fans and PSU losses; add PDU wall-power monitoring when
hardware and its profile are available. This deployment does not fix CXL
monitor daemons, OPA performance, IPoIB or application/NCCL setup.

The [Node Exporter guide](https://prometheus.io/docs/guides/node-exporter/)
describes host metric collection. The GPU exporter's
[upstream configuration](https://github.com/utkuozdemir/nvidia_gpu_exporter/blob/v1.17.0/docs/CONFIGURE.md)
documents native NVML and collection settings. The GPU archive and extracted
binary are checksum-pinned and mirrored under ignored local/exporter-artifacts.
New encrypted controller snapshots preserve the GPU artifact/license so the
NUC can reapply the role without re-downloading it.
