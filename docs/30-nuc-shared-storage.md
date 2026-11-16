# Shared storage recovery on the NUC

Subsequent software update: GCC 13.4 aliases, OpenMPI 5.0.8 and CPU libfabric
have now been rebuilt/restored without old user data. See
[shared toolchains and SSH](31-shared-toolchains-and-ssh.md). The earlier
missing-toolchain notes below describe the initial storage recovery stage.

Following cxl09's loss of management connectivity on November 16, 2026, the
operator approved moving projects and shared software to brainard-6, in addition
to the earlier home move. Fresh project directories were explicitly approved.
Old project and home files remain on cxl09 and are not claimed as recovered.

`vars/competition-cluster.json` is authoritative. `storage` now names brainard-6;
`shared_storage` defines its two additional independent shares. Homes retain their
separate `home_storage` profile.

| Path | NUC backing directory | Compute mount |
| --- | --- | --- |
| `/shared/home` | `/srv/phoenix/home` | NFSv4, read/write |
| `/projects` | `/srv/phoenix/projects` | NFSv4, read/write |
| `/utilities` | `/srv/phoenix/utilities` | NFSv4, read-only |

All are local bind mounts on the NUC. Exports are restricted to `10.0.0.0/16`
with root squashing. The existing private-interface TCP 2049 allowance serves
NFSv4; no additional public-facing access was opened. `/projects/phoenix` and
`/projects/apps` use group phoenix (GID 20000), mode 2770 and inherited default
collaboration ACLs. `/apps` remains a link to `/projects/apps`.

## Recovery provenance and limits

Slurm 26.05.6 was recovered from the previously validated NUC-local extraction.
The original recovery archive SHA-256 is
`1d8b01fc1153530d143741de54233b3010f120d08852ed979c0ec183224861b5`.
Every file and symlink is verified against the tracked recovery manifest before
publication. No source rebuild, version change, MUNGE key replacement or database
import was performed. Shared public configurations came from the current NUC
`/etc/slurm`, including the updated memory declarations, not old archive copies.
Accounting credentials remain local and are not copied into the exported tree.

Original GCC, OpenMPI and other application software under the old `/projects/apps`
are not available from the offline server. A local OpenMPI 5.0.8 copy on cxl05
was examined and rejected as a replacement because it was configured
`--without-ofi --without-ucx --without-cuda`. It was not promoted or changed.
The new module search directory must not advertise those missing installations.
Restore application data and qualified toolchains from cxl09 or an accessible
teammate backup, staging and comparing with new work before merging.

## Commands

Use the current `inventories/cn5000` transport, excluding offline cxl09:

```bash
ansible-playbook -i inventories/cn5000 playbooks/nuc_storage_prepare.yml
ansible-playbook -i inventories/cn5000 playbooks/nuc_shared_storage.yml \
  --limit brainard-6,cxl05,cxl07 -e shared_storage_fresh=true
```

The old `slurm_utilities.yml` entry point imports these current procedures. The
original procedure is retained as `slurm_utilities_legacy.yml` with an architecture
guard. Do not run the historical CXL full-install/security workflow to recover
storage. The source retirement playbook explicitly targets cxl09 so changing the
storage group cannot accidentally retire the active NUC controller or database.

Only recognized old mounts are detached. Their data is not deleted. Existing
processes can retain stale old NFS handles even though new calls use the new
mounts. All applicable fstab copies and mount records are retained privately under
`/var/backups/phoenix-shared-storage` on changed hosts. Users should reconnect.

In a scheduler maintenance window, `slurm_storage_refresh.yml` drains cxl05/cxl07,
rejects active teammate jobs, and refreshes daemon mappings from the recovered
prefix. The only non-pending job it permits is the operator's cancelled
`storage-recovery-check` test still completing. Daemon workers stuck on the old
NFS mount may require termination; a thread stuck in shutdown can require a NUC
reboot. The reboot playbook is gated separately and verifies local bind mounts
and the absence of cxl09 dependencies from the NUC's fstab before rebooting.
Nodes remain drained until successful health checks and explicit resumption.

MariaDB 11.8 defaults snapshot isolation on, which SchedMD documents as
incompatible with slurmdbd. The preparation playbook persists snapshot isolation
off, a 900-second lock timeout and a 2 GiB buffer pool on the reviewed 32 GiB NUC.
Existing database contents and credentials are retained. Reference:
https://slurm.schedmd.com/accounting.html

## Return of cxl09 and backups

cxl09 has not been updated while offline. Once reachable, include the NUC with
cxl09 when applying the home and shared-storage playbooks. They recognize its old
local bind mounts and retain `/srv/cxl/*` for staged recovery. Then update its
exporter mount expectations, validate health and registration, and explicitly
resume it. Do not automatically copy its stale data over the new NUC stores.

A private pre-reboot storage archive and a separate transaction-consistent
accounting dump were saved under ignored `local/nuc-storage-backups/` on the
Ansible controller. This is separate from the earlier monitoring-only backups.
Future backups must include the NUC's new `/srv/phoenix` data. Never commit these
archives or accounting dumps.

## Completed validation after NUC recovery

The graceful NUC reboot stalled waiting for an old slurmctld thread in NFS
shutdown. The operator approved and performed a physical power cycle. The NUC
returned with boot ID `f1be132b-d528-40cf-b862-42d259c54155`. Applying its existing
Netplan configuration restored its saved interface addresses: private
10.0.0.1/16 and competition-facing 140.221.169.190/26.

A vendor NetworkManager configuration excluded Ethernet devices from management.
`nuc_network_boot.yml` now persists management exceptions for the two existing
interfaces and installs a bounded saved-profile readiness check before DHCP/DNS.
Those services are running, the laptop renewed its original DHCP lease, and the
temporary laptop recovery profile was removed. Effective configuration and unit
dependencies were validated; no second reboot was performed after this fix.

cxl05 and cxl07 passed NHC and shared-library checks and were resumed only from
the maintenance drain. Both now report idle with no reason. Validation job 196,
`storage-recovery-check`, completed with accounting exit code 0:0 on both nodes:
each obtained a GPU allocation and wrote/read temporary files in the private
home and shared project directory. Initial job 195 stalled on the retired NFS
references and did not succeed; it is not counted as passing validation.

Grafana health, PDU monitoring and all available host/GPU targets are healthy.
Only cxl09's monitoring targets remain down. The storage playbook repeats with
zero changes on all three available hosts; the network boot fix also repeats
with zero changes. The source version remains Slurm 26.05.6. Application code,
original GCC/OpenMPI installations and old personal files still require recovery
from cxl09 or teammate backups. This is not a claim of restored application data
or a completed MPI/fabric application test.

Evidence is under ignored `local/nic-change-review/`: `storage-job-validation.log`,
`final-services-validation.json`, `final-network-validation.json`,
`final-personal-account-validation.json`, `storage-final-idempotence.log`, and
`network-boot-idempotence.log`.
