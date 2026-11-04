# CXL rebuild and configuration recovery

This is the November 4, 2026 recovery guide for cxl05, cxl07 and cxl09.
It records the working Ubuntu setup and the order in which to reconstruct
it. It is not an instruction to reinstall the running nodes. No rebuild
or reboot was performed while preparing this guide.

## Current placement and software

cxl09 runs NFS, MariaDB, slurmdbd and slurmctld, and is also a compute node.
cxl05 and cxl07 are compute/NFS-client nodes. Every node has four NVIDIA
RTX PRO 6000 Blackwell Server Edition GPUs. bigbang0 remains an unmanaged
SSH jump host. The future NUC/controller/monitoring migration is separate.

The captured stack includes:

| Component | Observed version |
|---|---|
| OS / running kernel | Ubuntu 26.04.1 / 7.0.0-42-generic |
| NVIDIA open driver | 610.57.04; package 610.57.04-1ubuntu1 |
| CUDA Toolkit | 13.3; package cuda-toolkit-13-3 13.3.1-1 |
| Cornelis CUDA meta package | 12.4.0.0.16 |
| Cornelis DKMS package | opxs-modules-dkms-cuda 7.0.0-r624 |
| Running hfi1 version | 10.14, after the recorded DKMS version correction |
| Vendor CUDA libfabric | libfabric-cuda 2.0.0-2174 |
| GCC / G++ / GFortran | 13.4.0; Ubuntu packages 13.4.0-10ubuntu1 |
| Open MPI | 5.0.8, shared under /apps/openmpi/5.0.8 |
| PMIx | 5.0.9; package 6.0.0+really5.0.9-3build1 |
| Slurm | 25.11.2; Ubuntu packages 25.11.2-1ubuntu2 |
| MariaDB | 11.8.6; package 1:11.8.6-5ubuntu0.1 |
| Munge | 0.5.16-1.1 |
| Lmod | 8.7.60-1.1 |
| Apptainer | 1.4.5-1 |
| Chrony | 4.8-2ubuntu1 |

Per-node package lists, configuration-file hashes, mounts, user/group IDs,
service states and hardware mappings are inside the encrypted snapshot.
Version pins in the inventory are not a complete offline package mirror.

## Preserve before a rebuild

The private snapshot lives under `local/snapshots/<UTC timestamp>/`.
Generate a new one from the workstation with existing SSH and passwordless
sudo access:

```bash
python3 scripts/cxl-snapshot.py
```

The collector reads configuration and metadata, without deploying files,
running GPU workloads, reloading services or modifying networking. It
captures nodes sequentially. It uses `mariadb-dump --single-transaction
--quick --skip-lock-tables` for cxl09's accounting database, with a 128 MiB
size guard and timeout. It does not drain or cancel anyone's jobs.

Outputs include:

- `cxl05.tar.gz.gpg`, `cxl07.tar.gz.gpg`, `cxl09.tar.gz.gpg`: encrypted
  configuration, including protected Slurm/Munge/SSH files and runtime
  metadata. cxl09 also contains `recovery/slurm_acct_db.sql`.
- `controller-workspace.tar.gz.gpg`: current tracked/nonignored workspace,
  including uncommitted files, the private `.env.cxl`, and the captured
  Cornelis distribution. Raw shell histories are excluded.
- `main.bundle`: local main history, including the partner's MPI commit.
  Uncommitted work is preserved in the workspace archive, not the bundle.
- `INDEX.json` and `SHA256SUMS`: artifact inventory and integrity checks.

The November 4 snapshot additionally preserves the original installer
breadcrumb as `os-install-breadcrumb.txt.gpg`, copied privately from
bigbang0 before its retirement. Routine collection uses bigbang0 only as
a transport endpoint.

The script decrypts each archive without extracting it, verifies each
node's configuration hashes, checks that required recovery files and the
accounting dump exist, and compares the three Munge keys without printing
them. Optional failed metadata commands are listed in the index; they do
not mean required configuration capture failed.

The randomly generated recovery passphrase is saved with mode 0600 at:

```text
~/.local/share/cluster-ansible/recovery.passphrase
```

Keep a separate secure copy of that file and of the snapshot directory.
Neither belongs in Git. The archives contain credentials even though they
are encrypted. Do not paste decrypted configurations or database dumps
into chat or public issues. The index records the exact key-file path.
Workstation Python 3, SSH and GnuPG are required; no extra node packages
are installed by collection.

### Snapshot limits

This is a configuration/accounting snapshot, not a bootable image or a
backup of `/shared/home`, `/projects`, application containers, datasets or
shared software binaries. It does not capture running-job checkpoint state,
`/etc/shadow`, MariaDB system-account tables, or laptop/private user SSH
keys. Back up NFS application/user data separately before any disk changes.
The database transaction is not an atomic snapshot of the whole cluster.

NVIDIA/Ubuntu package downloads and source builds may still require
external repositories. The captured Cornelis payload is included, but its
presence does not make the entire rebuild offline. This recipe has not
been validated by wiping and rebuilding a node.

## Rebuild order on freshly installed nodes

Use this sequence only for a planned rebuild with jobs drained, data
preserved and a verified BMC/console recovery path. Keep the current disks
and mirror layout unless a separate storage change is approved.

1. Install Ubuntu 26.04.1 on the three CXL nodes. The installer previously
   needed serial-over-LAN, PXE and a nouveau blacklist workaround; the
   original `OS-INSTALL-PROCESS.txt` breadcrumb on bigbang0 contains the
   installer-specific procedure. It is not automated by these playbooks.
2. Recover the repository, private `.env.cxl` and Cornelis archive to the
   workstation. Set the actual jump host and management addresses; verify
   replacement SSH host fingerprints through the installer/console. Seed
   the administrator's public key on each rebuilt node using ProxyJump.
3. Install Ansible collections with `make deps`, then run `make check`.
   Select `INV=cxl` and `ENV_FILE=.env.cxl` explicitly for every deployment.
4. Bootstrap Python/development tools/time synchronization, then configure
   security, identities and NFS. Initially supply `--ask-become-pass` when
   the freshly installed administrator still needs a sudo password.
5. Apply the vendor-stack recipe from [the installation reconstruction](15-cxl-vendor-install.md).
   It installs pinned NVIDIA/CUDA packages and the checksum-verified
   Cornelis CUDA distribution. It does not install the OS or flash firmware.
6. Apply the partner's OPA fabric fixes with automatic reboots disabled,
   then review any pending reboot and perform it in the planned maintenance
   window. Verify the loaded driver before scheduling workloads.
7. Build/publish the shared compiler/MPI modules and CPU-only libfabric.
   Bring up Slurm, NHC, cgroups, namespaces and PAM integration, then enroll
   user accounting associations. Recover old keys/accounting first if the
   intent is continuity rather than an empty cluster; see the recovery
   section below.

The deployment commands for steps 4–7 are:

```bash
export INV=cxl
export ENV_FILE=.env.cxl
make ping
make bootstrap ANSIBLE_ARGS='--ask-become-pass'
make security ANSIBLE_ARGS='--ask-become-pass'
make vendor-stack
make opa ANSIBLE_ARGS='-e opa_allow_reboot=false'
# Review driver activation/reboot requirements here before continuing.
make software
make slurm
make accounts
make exporters
```

Do not use these as a one-shot live-cluster update. In particular,
`opa_allow_reboot` is currently true in inventory, and the combined CXL
site playbook includes the OPA role. Use staged commands and an explicit
false override when a reboot has not been scheduled. Fresh-node vendor
installation check mode has limitations before its repository exists.

## MPI details that must survive reconstruction

The authoritative partner MPI-only change is original commit
`addaa2263840cac1cad5301a07c383ac03ad153b`, imported into local main as
`8491093`. Later HPL commits were excluded from that import.

Preserve all of the following:

- Patch the vendor DKMS placeholder `MVERSION=0scm` to `10.14`, rebuild for
  the running kernel and activate the corrected module. This is a recorded
  workaround, not an upstream package-version upgrade.
- Keep kernel RDMA names `hfi1_0` and `hfi1_1` through the managed udev rule.
- Keep unlimited locked memory for RDMA sessions and the Slurm daemon.
- Keep `gds = hash` in the system PMIx MCA configuration so Slurm's private
  mount namespaces do not break MPI startup.
- Keep `FI_HMEM_CUDA_USE_GDRCOPY=0`, `FI_PROVIDER=opx`, `pml=cm` and `mtl=ofi`
  as supplied by the OPA/Open MPI environment.
- GPU jobs use `module load openmpi/5.0.8` and must explicitly allocate GPUs
  to the MPI step. CPU-only jobs additionally load `libfabric-cpu`, which
  selects `/apps/libfabric-nocuda` rather than the vendor CUDA library.

Both adapters use port 2 in the current lab cabling. The IPoIB interface
names are `ibp49s0d1` and `ibp193s0d1`. All six active ports currently connect
to one Cornelis switch. IPoIB addresses and NCCL transport have not been
configured/validated. Do not apply the older ConnectX triangle recipe to
these nodes. Confirm the shipped cabling before carrying this mapping to
the competition.

## Inspect and recover a snapshot

Work in a private directory on the workstation, not directly over a live
node. Replace the snapshot timestamp with the one in your `INDEX.json`.

```bash
snapshot_dir="$PWD/local/snapshots/<UTC timestamp>"
recovery_key="$HOME/.local/share/cluster-ansible/recovery.passphrase"
(cd "$snapshot_dir" && sha256sum -c SHA256SUMS)

# List an archive without printing its contents.
gpg --batch --pinentry-mode loopback --passphrase-file "$recovery_key" \
  --decrypt "$snapshot_dir/cxl09.tar.gz.gpg" | tar -tzf -

# Recover the repository and the exact saved workspace into a new directory.
git clone "$snapshot_dir/main.bundle" recovered-cluster
chmod 700 recovered-cluster
umask 077
gpg --batch --pinentry-mode loopback --passphrase-file "$recovery_key" \
  --decrypt "$snapshot_dir/controller-workspace.tar.gz.gpg" \
  | tar -xzf - -C recovered-cluster
```

Extract a node archive to a separate mode-0700 staging directory if needed;
review its metadata and files before selecting anything to restore. Never
untar it onto `/` wholesale. Network addressing, host identity, UUIDs,
PAM rules and SSH host keys need node-specific review. Preserve numeric
ownership for the recorded Munge and shared-user identities.

For a rebuilt compute node joining the surviving controller, the Munge
role distributes the controller's existing key. For a rebuilt cxl09 that
must retain the old cluster identity, restore its saved Munge key before
starting the cluster's Munge services; the role preserves an existing head
key and would otherwise generate a new one. The recorded Munge UID/GID
are 981; confirm against the recovered inventory before restoring ownership.

To retain accounting history, install matching MariaDB/Slurm versions and
restore `recovery/slurm_acct_db.sql` into MariaDB while slurmdbd and
slurmctld are stopped in the recovery environment. The dump includes the
accounting database, not MariaDB's user/grant tables; the Ansible role must
recreate the `slurm@localhost` database user with the recovered private
`SLURM_DB_PASSWORD`. Review the SQL before import. This snapshot does not
provide a safe resume of jobs that were running at capture time.

## Acceptance after reconstruction

First inspect SSH/sudo, numeric user/group IDs, NFS mounts, free space,
Chrony synchronization, Munge, Slurm services and NHC configuration. Check
pending reboot markers and confirm four GPUs per node with the intended
CUDA compiler/module selected. Datadog has been retired and removed; do not restore it from historical
snapshots. Run the explicit removal target after a historical restore if
needed. Prometheus/Grafana on the future NUC is planned separately; see
[monitoring and NUC handoff](17-cxl-monitoring.md).

When the nodes are idle, use exclusive Slurm allocations to validate
CPU-only and GPU-allocated MPI separately. November 4 testing already
verified both adapters on every node pair and direct GPU-memory transfers
covering all 12 GPUs. Private raw evidence is under
`local/opa-measurements-2026-11-04/` and `local/opa-diagnostics-2026-11-04/`.
CPU registration-resource fallbacks and adapter-1 throughput remain open
performance investigations; do not change global hugepage policy solely
on the basis of those short tests.
