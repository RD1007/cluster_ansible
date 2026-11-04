# CXL Prometheus exporters

Run `INV=cxl ENV_FILE=.env.cxl make exporters` against the three installed
Ubuntu 26.04 nodes. This does not deploy a Prometheus server or Grafana.

- Ubuntu Node Exporter 1.10.2-1 exposes host CPU/memory/filesystem/network
  metrics on port 9100.
- Upstream nvidia_gpu_exporter v1.17.0 uses the existing NVML library on
  port 9835, with an explicit small field list and a 30-second collection
  interval. It does not install DCGM, change drivers, run diagnostics or
  profile CUDA kernels.
- An unprivileged 60-second systemd timer publishes expected shared-mount
  and core-service health into Node Exporter's textfile directory. It reads
  mountinfo instead of stat'ing a potentially hung NFS path.
- On cxl09 the same timer reads `scontrol show nodes --json` and
  `squeue --json` and publishes `cxl_slurm_*` metrics on port 9100.
  Counts use unique physical nodes and current queue states, not historical
  accounting totals. MariaDB/slurmdbd availability is a separate service
  health gauge; this does not expose credentials or issue SQL queries.

Listeners use the existing firewall. No global port is opened. Once the
NUC's private address is known, set `cxl_exporters_scrape_sources` to its
explicit IPv4 /32 and rerun the target. Only source rules recorded by this
role are added/removed; SSH and cluster trust policy are not changed.
Existing trusted cluster nodes can already scrape one another.

The controller staging script downloads the fixed GPU release and verifies
its pinned SHA-256; the role separately verifies the extracted binary hash
before copying it. Artifacts/licenses are cached under ignored
`local/exporter-artifacts` and included in new encrypted controller snapshots.
The node package uses APT with no recommendations or general upgrades.

All exporters/timers are enabled at boot and run without sudo. Only their
own services are restarted. Core Slurm/NFS/Munge/NVIDIA/OPA services are not
reconfigured. Required host collectors and four GPU power/temperature/memory
series are checked locally; cxl09 additionally requires 3 nodes, 448 CPUs
and 12 GPUs from Slurm. Optional unsupported kernel collectors may report
no data; validation checks the required collectors rather than treating
unused hardware/filesystems as a platform failure.

An initially evaluated upstream Slurm exporter 0.24 did not handle the
installed Slurm 25.11 JSON schema: node totals were zero and populated
queues caused numeric-object decoding errors. That endpoint was rejected,
stopped and removed. The small collector here has tests for the observed
schema, typed GRES, overlapping partitions, and failure paths. On collection
failure it emits `cxl_slurm_collection_success 0` and omits resource counts
instead of claiming an empty healthy cluster.

Collector health timestamps must remain fresh; alert on missing series,
collection_success=0 and timestamps older than the expected interval. Do
not interpret GPU watts as complete wall power. OPA performance counters,
PDU monitoring, job history, application metrics and dashboards are separate
from this initial exporter deployment.

See `monitoring/prometheus/cxl-scrape.yml.example` and
`docs/20-cxl-prometheus-exporters.md` for the NUC scrape handoff.
