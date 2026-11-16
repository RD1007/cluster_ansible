# Slurm 26.05.6 source deployment and recovery

Storage update: `/utilities` and `/projects` now come from the NUC; cxl09 is
offline and its old data is pending recovery. See [current storage recovery](30-nuc-shared-storage.md).

The source migration completed on November 16, 2026. Jobs use Slurm 26.05.6
from `/utilities/slurm/26.05.6`. The earlier 25.11 preparation notes describe
historical state, not work that still needs deploying. Do not repeat the one-time
migration or install the old Ubuntu Slurm packages over this deployment.

## Current placement

| Host | Services | Shared storage |
| --- | --- | --- |
| brainard-6, 10.0.0.1 | slurmctld, slurmdbd, MariaDB, MUNGE; login and monitoring | NFS client |
| cxl05, 10.0.0.5 | slurmd, MUNGE, NHC; existing Fabric Manager | NFS client |
| cxl07, 10.0.0.7 | slurmd, MUNGE, NHC | NFS client |
| cxl09, 10.0.0.9 | slurmd, MUNGE, NHC, NFS server | Shared software, homes and projects |

The retired bastion is not used. `inventories/cn5000` is the reviewed transport:
SSH enters gatech@10.0.0.1, then compute SSH uses the NUC's existing gatech key.
Its name does not cause fabric maintenance to run. All current inventories
identify the partner source installation as 26.05.6 and reject the legacy
package-based Slurm roles.

The NUC is the only active Slurm controller and accounting host. Old controller
and accounting units on cxl09 are inactive/masked. Its old MariaDB was already
stopped and disabled before the request to hold further legacy retirement; the
old database files, stopped-state backups and previous software prefix remain.
Do not restart the old controller/database as a second production control plane.
No additional legacy retirement or data deletion is authorized by maintenance
commands in this runbook.

## Configuration and startup

The public catalog is `vars/slurm-source.yml`. Matching public configurations
live under `/etc/slurm` on all four hosts and `/utilities/slurm/configs` for
shared clients. Private `/etc/slurm/slurmdbd.conf` is NUC-local, Slurm-owned,
mode 0600. Credentials and the existing competition MUNGE key are not in Git.
Slurm UID/GID remains 64030; local MUNGE service IDs are unchanged.

Units under `/etc/systemd/system` use absolute source executable paths and
`RequiresMountsFor`. No service depends on a user's `.bashrc`. The NUC controller
state is local at `/var/lib/slurmctld`. Compute slurmd uses configless mode
against `10.0.0.1:6817`. Controller, accounting, MUNGE and compute services are
enabled at boot. The readiness marker is `/etc/slurm/source-migration-ready`.
The boot settings have been inspected, but a full reboot test is deferred while
users are working.

The shared source executables make the NUC controller depend on cxl09 NFS.
During recovery, bring up NUC networking/DHCP/DNS, recover cxl09 NFS and required
client mounts, then verify NUC MUNGE, MariaDB, slurmdbd, slurmctld and compute
slurmd. Do not reboot the storage server while jobs or interactive users rely
on shared paths. Old unreachable `/export/scc26` fstab entries on cxl07/cxl09
were commented out; no directory data was deleted.

The validated topology uses CPU-bearing NUMA domains as Slurm sockets:

| Node | CPUs | Sockets x cores x threads | Configured RealMemory, MiB | GPUs |
| --- | --- | --- | --- | --- |
| cxl05 | 192 | 8 x 24 x 1 | 4407843 | 4 |
| cxl07 | 192 | 8 x 24 x 1 | 2446681 | 4 |
| cxl09 | 64 | 8 x 8 x 1 | 1190368 | 4 |

After the November 16 memory swap, Linux reported 4,639,835 MiB on cxl05 and
1,253,019 MiB on cxl09, with no offline memory blocks. Their Slurm declarations
were refreshed to 95% of reported memory, and NHC bounds to 95–105%. cxl07's
allocation remains unchanged. `playbooks/slurm_memory_refresh.yml` validates
current topology, updates only RealMemory entries and affected NHC memory bounds,
and reloads the controller without restarting daemons. After healthy NHC results,
the affected nodes were resumed; ordinary-user storage/job and three-node MPI
checks passed. Resume is deliberately a separate operator action after checking
why a node is down; the playbook does not clear arbitrary administrative holds.

`Parameters=numa_node_as_socket` matches the new `slurmd -C` and NVML GPU core
affinity. Memory-only CXL NUMA nodes are not counted as CPU sockets. Conservative
RealMemory values are below measured hardware capacity. Registration is valid:
3 nodes, 448 CPUs, 12 GPUs.

The staged rebuild added the missing PMIx v5 plugin while retaining PMI-2,
NVML, cgroup v2 and namespace/tmpfs. Open MPI 5 direct launch uses
`srun --mpi=pmix`; PMI-2 does not replace PMIx for this launcher. Existing GCC,
Open MPI, CUDA, NVIDIA and Cornelis installations and `gds = hash` were preserved.

## User operation and administrator separation

Team account: `phoenix`. Partition: `compute`. Submit from personal NUC logins.
The six existing users are rdillon9, ddiaz66, otasci3, sshi77, mdong72 and
alambert48. Their UID/GID, private shared homes, keys and phoenix group are
consistent on all hosts. Team per-user job, submission, TRES and wall limits
remain unset; guests retain a separate opt-in enrollment/limits workflow.

```bash
srun --version
scontrol ping
sinfo -Nel
sinfo -R
srun --account=phoenix --partition=compute --ntasks=4 --mem=1G hostname
srun --account=phoenix --partition=compute --gres=gpu:1 --mem=2G nvidia-smi
```

Fresh login shells use the source prefix through `/etc/profile.d/slurm-source.sh`.
Shared modules are available from `/apps/modulefiles`; `/apps` resolves to
`/projects/apps`, including on the NUC. A GPU request must be explicit.

Normal compute SSH requires an allocation and is adopted into its extern step.
The dedicated `slurm-admin` group provides gatech's bypass; NUC logins do not
require an allocation. Matching PAM 26.05.6 and libslurm.so.45 are local under
`/usr/local/lib/slurm/26.05.6/security`, with local `$ORIGIN` library lookup, so
loading the PAM module itself does not depend on NFS. Shared homes and jobs
still depend on working NFS.

Team accounts no longer belong to sudo and have no effective sudo grants on
any host; gatech retains administration. Membership cleanup did not terminate
sessions, replace unrelated groups, or restart Slurm/MUNGE. Existing processes
can retain their original supplementary groups until they end naturally;
reconnect old sessions when convenient. Fresh acceptance jobs verified the
non-admin identities. The users_ssh role now removes stale sudo membership
when the CXL catalog explicitly marks a user `admin: false`.

## Validated acceptance

- Every host uses source Slurm 26.05.6; no active 25.11 Slurm daemon remains.
- Controller and accounting run on the NUC, with matching MUNGE credentials,
  migrated history/associations and a converted accounting database.
- CPU job 135, resource-isolation job 136, CUDA job 137, GPU-device isolation
  job 138 and three-node PMIx/MPI job 139 completed with exit 0:0.
- CPU affinity, a 256 MiB memory cgroup, unlimited RDMA memlock and private
  job `/tmp` were checked on all three nodes. Clearing CUDA_VISIBLE_DEVICES
  still exposed only the allocated GPU.
- PAM test 141 confirmed all three SSH sessions joined its extern step.
  Cancelling that test job terminated its adopted SSH process. No-allocation
  team SSH was denied while gatech remained able to log in.
- Jobs 149–154 checked all six team identities, real submission/execution,
  and temporary writes to each private home and shared project directory.
  Temporary test files were removed automatically.
- Shared mounts, NHC, Chrony synchronization, consistent public configuration
  and runtime library resolution passed. Prometheus collects source Slurm
  metrics on the NUC, reporting 3 nodes, 448 CPUs and 12 GPUs.
- Apptainer's AppArmor startup blocker was reproduced and corrected separately;
  see [the container-startup note](28-apptainer-userns.md).

These are infrastructure checks. They do not validate MLPerf model accuracy,
HPL tuning, NCCL performance, OPA bandwidth, GPUDirect performance or CXL
application placement. Application owners retain those tasks.

## Safe maintenance commands

Read-only NUC-local preflight, even if shared storage is unavailable:

```bash
make slurm-source-preflight
```

It reads local metadata and mount tables without traversing NFS. Once activated,
it reports current source state rather than the old pre-cutover todo list.

Account checks and the approved supplementary-group policy:

```bash
make slurm-source-accounts
make slurm-source-account-test
```

The account test submits six tiny nonexclusive CPU jobs. It does not use GPUs,
drain nodes or stop other jobs. Schedule it when those small probes are suitable.
The full `slurm_source_acceptance.yml` GPU/MPI test is separate and should be
coordinated with users because it reserves resources on all three nodes.

Public source configuration updates use
`playbooks/slurm_source_reconfigure.yml`. Review the change and `--check --diff`
first; that playbook invokes controller reconfiguration and is not a passive audit.
Do not run it merely to verify a healthy running cluster.

`slurm_source_migrate.yml`, `slurm_source_finish.yml` and
`slurm_source_activate.yml` are historical cutover/recovery entry points, not
routine maintenance. Migration refuses already activated hosts; activation
refuses an active controller and avoids restoring old state over an existing
readiness marker. Never restore old controller state over live jobs.

The preparation role only renders an ignored local bundle. Its
`live_changes_applied: false` means that preparation invocation deploys nothing;
it does not mean the cluster is still waiting for migration. The disabled cutover
gate intentionally remains false.

## Backups and recovery

```bash
make slurm-source-backup
```

This makes AES-256 encrypted online backups for all four hosts beneath ignored
`local/slurm-prebuild-backups/<UTC timestamp>/`. Every archive is decrypted and
every file checked against its SHA-256 manifest before INDEX.json is written.
It captures private configuration, accounts/groups, keys, units, local PAM,
AppArmor, monitoring collectors, the NUC transactional accounting dump and
preserved database-user definition. The NUC Grafana database uses SQLite's online
backup API, not a raw live-file copy. Services and jobs remain running.

The recovery passphrase stays in the private local recovery.passphrase file;
keep it separately from archives and do not commit it. Retain the old 25.11
stopped-state checkpoint (`20261116T082434Z`) and the package rollback archive.
An online controller-state copy is useful recovery material, not a coordinated
stopped-state checkpoint; take a fresh stopped checkpoint before any future
state-format upgrade. A database restore has not been rehearsed against the
production database and must not overwrite it for testing.

Keep these ignored source artifacts with recovery copies:

- `local/slurm-install-audit/slurm-26.05.6-staged.tar.gz`, SHA-256
  `1d8b01fc1153530d143741de54233b3010f120d08852ed979c0ec183224861b5`.
- `local/slurm-install-audit/pam-local-26.05.6.tar.gz`, SHA-256
  `f699e359d53ad966fe98ef02620740ec1e637fe52b969c6f66434c4f81f76151`.
- `local/slurm-install-audit/rollback-slurm-25.11.2-debs.tar.gz`, SHA-256
  `1e045f2e347d04d987b11c4956f02daa2d3217b74638db46f22d0b9af1c112c8`.

Recover into a stopped, isolated target, verify checksums and paths, install the
matching software/local PAM, and restore the matching state/database/configuration
as one generation. Preserve ownership and private modes. Start MUNGE, MariaDB,
slurmdbd, slurmctld and compute services in that order after mounts are ready.
A rollback to 25.11 requires the old database/state checkpoint as well as old
binaries; new state formats cannot be assumed backward compatible.

The remaining disruptive acceptance item is a coordinated reboot-recovery test.
It is explicitly on hold while users are working. Legacy retirement and further
power/security policy changes are not part of that test.
