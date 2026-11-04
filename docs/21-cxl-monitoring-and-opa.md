# CXL monitor repair and passive OPA investigation

Verified November 4, 2026 on the existing Ubuntu 26.04 nodes. OPA work remained
read-only at Ryan's request: no new bandwidth/latency jobs, registration tests,
driver parameters, network settings or reboots were used for this follow-up.

## CXL monitoring

The packaged ndctl 81 CXL monitor on cxl05/cxl09 exited with
`unavailable, rebuild with '-Dlibtracefs=enabled'`. Installing the tracefs runtime
library alone does not enable a feature omitted at compile time. Separately,
`ndctl monitor` exited because these hosts have no NVDIMMs. CXL memory devices
are present; the two failures did not establish a memory hardware failure.

The new `cxl_monitor` role and `playbooks/cxl_monitoring.yml`:

- Install upstream ndctl v81 with tracefs enabled under `/opt/cxl-monitor/81-tracefs`.
- Override only cxl-monitor.service's executable and private library search path.
  Package-owned `/usr/bin/cxl` and global library configuration remain unchanged.
- Enable the service at boot with restart-on-failure. The daemon consumes CXL
  events from its own tracefs instance and sends output to the journal.
- Add an NVDIMM hardware condition to ndctl-monitor.service. It remains enabled
  but is correctly skipped/inactive when `/sys/bus/nd/devices/nmem*` is absent.
- Refuse to take over a preexisting trace instance without this role's marker.

Deployment (requires the saved artifact; no memory configuration role is run):

```bash
INV=cxl ENV_FILE=.env.cxl make cxl-monitors
```

Validation passed on both hosts: CXL service active/enabled, stable PID, private
CXL trace events enabled, trace_pipe held open by the expected executable, and
NVDIMM service skipped by its hardware condition. Both hosts had zero failed
systemd units afterward. Slurmd and Munge remained active.

Before/after comparisons confirmed identical packaged cxl binary hashes, CXL
memory device inventory/capacities, NUMA memory totals and global tracing state.
cxl05 has eight 384 GiB CXL devices; cxl09 has four 128 GiB devices. No memory
regions, devdax mode, tiering, drivers or firmware were changed. No fault was
injected: actual hardware-error delivery and reboot behavior have not been
exercise-tested; boot enablement and the live event subscription were verified.

Useful read-only checks:

```bash
sudo systemctl status cxl-monitor ndctl-monitor --no-pager
sudo journalctl -u cxl-monitor --no-pager -n 30
sudo cat /sys/kernel/tracing/instances/cxl_monitor/events/cxl/enable
sudo cat /etc/cxl-monitor/build.json
```

Do not start a second `cxl monitor` process while the service is running: upstream
uses a fixed private trace-instance name. Do not use `make cxl` to repair this
monitor; that target can reconfigure CXL memory.

### Build and recovery

Source: [upstream ndctl v81](https://github.com/pmem/ndctl/tree/v81), source archive
SHA256 `e40784687ac2d0c176748c9ffb8bde541a12301b6fedb607a9a70c8fd1f94929`.
The private runtime archive SHA256 is
`95a46e04ea0b69233af777556b14cea878fae38f6255c858ebd44f69a8e124a8`.
Source, runtime archive and build options live under ignored
`local/cxl-monitor-artifacts/` and are included in the encrypted recovery workspace.
The deployed prefix and `/etc/cxl-monitor` are included in node snapshots.
Licenses are included in the runtime archive. A fresh Git checkout needs these
artifacts restored; the role fails explicitly if the pinned archive is missing.

`roles/cxl_monitor/files/build-private-monitor.sh NEW_WORKSPACE` records the
unprivileged build recipe. It requires gcc/build-essential, meson, ninja-build,
pkg-config, libtracefs-dev, libtraceevent-dev, libjson-c-dev, libkmod-dev,
libudev-dev, libiniparser-dev and libkeyutils-dev. Use development packages
matching the installed runtime versions, especially libudev; review APT's
simulation before installation rather than upgrading system libraries for this.

The deployed artifact was built on cxl07 with two build CPUs and no hardware
tests. Build dependency installation made no upgrades or removals. The script
uses DESTDIR staging only; it does not install globally or configure memory.
A new build can have a different archive hash due to timestamps/build paths:
review the artifact, record its hash and update the role pin before deploying it.
This is a private upstream build, not a replacement Ubuntu package.

## OPA registration fallbacks

Analysis of the existing saved registration audit, without running new tests,
shows resource exhaustion while registering one 16 MiB receive buffer on cxl09:

| Saved case | Successful TID entries | Bytes registered before failure |
| --- | ---: | ---: |
| HFI 0, original buffer | 1,712 | 14,565,376 |
| HFI 1, original buffer | 1,712 | 12,808,192 |

Both then returned ENOSPC while attempting further registration. This is an
expected-receive translation/resource limit in this test context, not filesystem
space exhaustion. The observed 1,712 entries are not asserted to be a universal
hardware limit. Buffer/page layout affects how many TID entries are consumed.

In saved aligned hugepage cases, both adapters registered the entire 16 MiB
buffer with 15 entries and no registration failures. An aligned base-page case
also succeeded, but consumed 15 entries on HFI 0 versus 1,030 on HFI 1. This
supports page layout/physical grouping as a cause of resource pressure; it does
not establish that alignment alone always solves it or justify global hugepage
changes. No such policy was applied.

## Slower adapter 1

Passive checks found both adapters and upstream bridges at PCIe 5, 32 GT/s x16
on all nodes. Endpoint maximum payload/read requests match at 512/256 bytes;
upstream bridges match at 512/512. ASPM and upstream ACS redirection are disabled.
Both adapters have active 400 Gb/s links through the same Cornelis switch, with
matching data-VL MTU 10240. HFI 0 reports NUMA 0; HFI 1 reports NUMA 1.
These checks rule out an obvious downtrained link or those configuration
mismatches as the explanation.

The existing low-TID hugepage case still measured roughly 23.4 GB/s on adapter 0
versus 17.0 GB/s on adapter 1, with audit overhead. Therefore registration
fallback alone does not explain the throughput difference. Its cause remains
unconfirmed; no performance fix is claimed.

At a future approved quiet window, record actual post-MPI_Init CPU affinity and
memory placement, then compare directions and mixed-adapter paths to separate
CPU/memory locality from adapter/path effects. Earlier test intent/environment
is insufficient proof of actual placement. Do not run these tests while
teammates are working without coordinating the window.

Detailed local evidence: `local/cxl-opa-followup-2026-11-04/` and the earlier
`local/opa-diagnostics-2026-11-04/`. These logs are ignored, not public source
files. This investigation did not change the team's MPI/OPX configuration.
