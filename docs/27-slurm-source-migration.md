# Slurm 26.05.6 source migration

The destination is brainard-6 (10.0.0.1) for slurmctld, slurmdbd and local
MariaDB. cxl05, cxl07 and cxl09 are compute nodes. cxl09 remains the NFS server
for `/utilities`, shared homes and projects. The software prefix remains
`/utilities/slurm/26.05.6`. No retired bastion or VM participates.

This supersedes the historical 25.11 staging procedure in doc 22. The preparation
implemented here does not perform cutover. It creates a concrete review bundle
and a read-only NUC preflight; no live Slurm units or configuration are installed.

## Work possible while cxl09/cxl05 are offline

From the laptop repository:

```bash
make slurm-source-prepare
make slurm-source-preflight ANSIBLE_ARGS='--ask-become-pass'
python tests/test_slurm_source_plan.py
```

Preparation contacts localhost only and writes the ignored, mode-restricted
`local/slurm-source-prepared/26.05.6/` bundle. The preflight contacts only the NUC,
reads its local service/database/network metadata and checks protected state
before/after. It reads mount metadata from `/proc`; it never traverses `/utilities`,
`/projects` or `/shared/home`, so a hard NFS outage does not block its file checks.
It executes no package installation, mount, daemon startup or database write.

The prepared source units use absolute executable/configuration paths and mount
ordering. They cannot start without `/etc/slurm/source-migration-ready`. This is
an activation condition, not a substitute for completing the gates below; no
preparation command creates that file or installs these units.

The public configuration goes to both `/utilities/slurm/configs` for clients and
local `/etc/slurm` copies on the NUC. Keep checksums identical. The private
`slurmdbd.conf` remains NUC-local, owned by the Slurm identity with mode 0600.
The service sets `SLURM_CONF=/etc/slurm/slurm.conf`, which also selects the
directory for slurmdbd.conf. Slurm 26.05.6 slurmdbd does not accept `-f`; do not
copy slurmctld's command-line options to it. This was checked in the local source
archive and the [slurmdbd manual](https://slurm.schedmd.com/slurmdbd.html).

## Findings and remaining validation

Read-only inspection found the source installation, PMI-2, NVML, cgroup v2,
MUNGE, accounting and namespace plugins. New binaries resolve their own Slurm
libraries through RUNPATH. The absence of a global ld.so file on a compute node
does not by itself mean these executables have broken library resolution.

The source build used only prefix/sysconfdir configure arguments and contains no
PMIx plugin. The new PAM module was built/installed locally on cxl09 under
`/lib/security`; cxl05/cxl07 still have the 25.11 module in Ubuntu's multiarch
PAM directory. New source staging explicitly selects that multiarch directory.

The existing namespace settings already include `PrologFlags=Contain` and
`NamespaceType=namespace/tmpfs`; retain their working behavior. The PMIx MCA
`gds = hash` setting is partner-owned and must be preserved. Do not replace the
MPI installation or other MCA settings as part of this migration.

The old 25.11 controller/accounting services still run on cxl09, with old compute
daemons and old 10.22.51.x NodeAddr values. Registered GPUs are rejected because
their affinity does not match physical socket boundaries. cxl05/cxl07 have 192
CPU threads each (SMT disabled), cxl09 has 64, and all have four GPUs. Collected
CPU maps show eight CPU-bearing NUMA domains per host; the extra CXL NUMA domains
are memory-only. Candidate topology uses 8x24 cores on cxl05/cxl07 and 8x8 on cxl09.

This topology is NOT validated until the new Slurm probes succeed. The earlier
probes were interrupted by loss of cxl09 storage; no result is fabricated. Compare
both candidate modes against `nvidia-smi topo -m`:

```bash
/utilities/slurm/26.05.6/sbin/slurmd -C
/utilities/slurm/26.05.6/sbin/slurmd -C --parameters=numa_node_as_socket
/utilities/slurm/26.05.6/sbin/slurmd -C --parameters=l3cache_as_socket
```

Update SocketsPerBoard/CoresPerSocket/ThreadsPerCore to exactly match the chosen
probe, while preserving physical CPU totals. Keep RealMemory below detected
capacity; the candidates preserve existing conservative declarations pending
that check. [Slurm GPU-affinity guidance](https://slurm.schedmd.com/gres.html#Socket_Affinity).

cxl07 and cxl09 also have `scc26-n1:/export/scc26` in fstab. Its purpose/server
must be resolved on return. Check resolution, the specific mount unit/logs and
application references. Replace/remove only the obsolete entry after verifying
its consumers; do not delete directory contents. Use targeted mounts, not a
global `mount -a`. Keep `/utilities`, `/shared/home` and `/projects` intact.

NUC-local preflight confirmed MariaDB active with no Slurm database/user yet,
MUNGE/accounting masked and controller absent. The Slurm UID/GID is 64030 on all
four hosts. Earlier protected comparison showed the NUC MUNGE key differs from
the matching compute keys; copy the existing competition key privately, do not
regenerate the cluster key. Munged's local service UID need not be changed merely
to match other hosts; validate actual credentials and service/socket permissions.

The NUC's hostname resolves locally to 127.0.1.1, while computes resolve the
private cxl-admin alias to 10.0.0.1. Make brainard-6 resolve consistently to its
cluster address on all hosts and retain explicit controller/node addresses.

## Finish the build after storage returns

Review the staged script first:

```bash
bash local/slurm-source-prepared/26.05.6/scripts/stage-build.sh --plan
```

Later copy it to cxl09's local disk and run its explicit `--stage` mode as gatech.
It checks source META version 26.05.6, copies the source into a private local
build directory, requests the existing PMIx and CUDA/NVML paths, builds PMI-2/PAM
and installs only through DESTDIR. It does not publish into the shared prefix.
Review logs and staged binaries before any promotion. Run library checks with
the staged library paths and verify there are no build-directory runtime paths.
Confirm all plugins including mpi_pmix_v5, NVML, cgroup v2 and namespace/tmpfs.

PMI-2 is not a replacement for Open MPI 5 direct-launch PMIx support. Validate
`srun --mpi=list` with the final configuration before testing MPI jobs.
[Open MPI 5 launch documentation](https://docs.open-mpi.org/en/v5.0.x/launching-apps/slurm.html).

## Coordinated cutover order — not executed by preparation

1. Restore all hosts/storage, verify actual state, pause new submissions and
   confirm no running/queued jobs or relevant partner work. Save protected
   configuration, package versions and service definitions. Verify gatech SSH,
   sudo and compute administrative PAM bypass before touching packages/PAM.
2. Complete and validate the staged source build, topology and candidate config.
   Review NHC/job-hook paths and inherited PATH, preserving their existing policy.
3. Stop the old Slurm control/compute daemons in the agreed maintenance window;
   allow accounting rollups to finish. Keep NFS, networking and existing compute
   MUNGE available. Disable the old controller/accounting startup on cxl09.
4. Capture a final stopped controller-state copy and transactional database dump
   from cxl09. Encrypt, checksum and verify the recovery copies. Include matching
   configuration, credentials and MUNGE key without printing them. The earlier
   live backup is not a substitute for this final checkpoint.
5. Restore the database onto the NUC only after confirming the destination is
   empty or explicitly reconciled. Create the matching local Slurm database grant
   privately. Preserve cluster cxl, users, associations, QOS and history. Restore
   controller state into NUC-local `/var/lib/slurmctld`, with Slurm ownership.
6. Promote the validated staged software into the shared prefix while no daemon
   uses it. Install matching local PAM artifacts on compute nodes, but activate
   the restrictive account stack only after job/adoption testing. Remove old
   Slurm packages only after reviewing apt simulation and the active PAM paths;
   no purge, autoremove, NVIDIA changes or general OS upgrade.
7. Deploy matching public configuration, private NUC accounting config, local
   state/log directories and source-based units. Fix name resolution. Deploy the
   competition MUNGE key to the NUC with correct ownership/mode; start and test
   authentication. Existing matching compute keys need no replacement/restart.
8. Verify units/configuration/library paths and all gates, then create the local
   readiness markers during cutover. Start NUC slurmdbd first, wait for database
   conversion/health, then start its controller. Confirm no old controller/dbd
   is active before proceeding. Start the new compute daemons against 10.0.0.1.
9. Verify runtime version/configuration on every host, ports, node registration,
   PMIx/NVML, small CPU/GPU/MPI jobs, accounting, cgroup enforcement and namespace
   cleanup. Then test compute PAM adoption with a real user allocation and the
   gatech bypass before enforcement. NUC logins must not require an allocation.
10. Preserve the team's unrestricted per-user scheduling policy from accounting.
    Verify team associations and separate configurable limits for added users;
    no blanket resource caps are introduced by this preparation. Connect the
    monitoring collector to the new source paths/controller after validation.
11. Schedule a reboot-recovery test with the team, checking cxl09 NFS before NUC
    controller and client services. Shared executables make controller availability
    depend on cxl09 storage; document that recovery order.

Start/upgrade order is accounting, controller, compute daemons, clients/plugins.
New daemons can convert state/database formats. A rollback needs the pre-upgrade
database and state backups, not just restarting old binaries.
[Slurm upgrade guide](https://slurm.schedmd.com/upgrades.html).

## Checks already performed versus deferred

Preparation: local Ansible syntax/lint, candidate resource consistency, shell
syntax, refusal of live-install/wrong-host staging, and offline systemd parsing
with dependency/executable fixtures. NUC preflight reported no protected-state
changes. None of these checks is a live Slurm parser or job test.

Deferred until storage/hosts return: staged compilation, actual Slurm option and
topology/plugin validation, fresh final backups, migration, credentials, PAM
adoption and CPU/GPU/MPI/accounting acceptance. No activation workflow is implied
by the review bundle. Never run the legacy packaged-Slurm roles against this
source deployment; legacy software roles can also pull libslurm-dev packages.
