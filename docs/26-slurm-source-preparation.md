# Slurm 26.05.6 build preparation

The source migration is complete. See [the current source deployment runbook](27-slurm-source-migration.md)
for current placement, validation and recovery. This document retains the
historical build-prerequisite procedure; do not repeat preparation or package
removal against the running cluster merely because it appears below.

The partner supplied the initial source build. These preparation
commands add development dependencies, configure shared software mounts, and
capture recovery data. They do not remove/install Slurm, replace PAM modules,
change authentication keys, start the NUC control plane, or reboot hosts.

Use `inventories/cn5000` for the reviewed transport: the laptop connects to
`gatech@10.0.0.1`; compute SSH runs from that NUC using its existing key.
The retired jump host is not contacted. The inventory name describes the
transport and does not invoke any fabric installation role.

## Development dependencies

Preview (the default makes no changes):

```bash
ansible-playbook -i inventories/cn5000 playbooks/slurm_build_prereqs.yml
```

Apply:

```bash
ansible-playbook -i inventories/cn5000 playbooks/slurm_build_prereqs.yml \
  -e slurm_build_prereqs_apply=true --ask-become-pass
```

Enter the NUC sudo password; compute sudo is passwordless. Coordinate with the
build owner before running while configure, compilation or package installation
is in progress. The package list is a common build superset, including accounting
client headers, while the final distribution method remains the partner's choice.

The playbook simulates the transaction, refuses removals and upgrades of installed
packages, refuses Slurm packages, and pins new packages to the simulated versions.
It suppresses package service starts and verifies that pre-existing package
versions, protected configuration and selected daemon states/PIDs remain unchanged.
It does not update APT indexes or install NVIDIA software on the NUC.

The accepted run added the missing headers on all four hosts. A separate C link
probe succeeded against MUNGE, PMIx, hwloc, libevent, D-Bus, PAM, JSON, YAML, NUMA
and MariaDB on every host. NVML header/stub link probes succeeded on all three
GPU nodes. These probes do not prove the finished Slurm plugins work; inspect
the actual configure summary and validate the partner's completed build.

## Shared software

```bash
ansible-playbook -i inventories/cn5000 playbooks/slurm_utilities.yml --ask-become-pass
```

- cxl09 binds `/srv/cxl/utilities` at `/utilities` locally.
- brainard-6, cxl05 and cxl07 mount `10.0.0.9:/srv/cxl/utilities` at `/utilities`
  with `ro,hard,_netdev`.
- Only the specific mount is applied; `mount -a` is not used.
- Existing conflicting mounts, fstab entries, hidden files and ambiguous export
  entries cause a failure rather than being replaced.
- An existing restricted utilities export is preserved. In this deployment the
  entry was already in `/etc/exports.d/cxl.exports`, with root-squashed read/write
  access for the four cluster addresses, but had not been published. That entry
  was published without changing the home/project exports. The client mounts
  enforce read-only access. Privileged administrators can remount according to
  server policy, so this is not an isolation boundary against client root.
- If no export entry exists, a dedicated export file grants read-only access
  to the three intended clients. No NFS server restart is requested.
- Each run stores a private fstab recovery copy under
  `/var/backups/slurm-utilities-*/fstab` and refreshes generated mount units.

A temporary file written through the server was read successfully from all four
mounts; attempted writes on all three NFS clients returned read-only filesystem
errors. The test files were removed. Reboot recovery was not tested during this
preparation. Future Slurm units must order themselves after the required mount.
The NUC control plane will depend on cxl09 NFS if its executables/configuration
are kept on this share; discuss local controller copies with the build owner.

## Encrypted recovery copies

```bash
python3 scripts/slurm-prebuild-backup.py
```

The script requires the existing mode-0600 recovery passphrase at
`~/.local/share/cluster-ansible/recovery.passphrase`. Keep a separate secure copy
of that passphrase. Archives are streamed through SSH and encrypted locally;
no plaintext database dump or key archive is written on the remote hosts.
Each encrypted archive is decrypted and every regular-file hash is checked.

Protected configuration is captured from all four hosts. cxl09 additionally
includes `/var/spool/slurmctld` and a transactional dump of `slurm_acct_db`.
This is a live controller-state copy. A final coordinated stopped-state backup
is still required at cutover; the script does not stop the controller.
The script is specific to the pre-migration placement of accounting on cxl09.

Accepted recovery artifacts are under ignored
`local/slurm-prebuild-backups/20261116T052250Z/`, with `INDEX.json` describing
verification. That directory also contains an encrypted NUC monitoring backup,
including its Discord configuration and a consistent Grafana SQLite backup.
Grafana's database integrity check passed. Evidence and installation logs are
under ignored `local/slurm-migration-audit/`. Do not commit these private backups.

## Handoff boundaries

The source owner should explicitly request PMIx and cgroup v2 and verify NVML
against the working CUDA installation. Compute PMIx is at
`/usr/lib/x86_64-linux-gnu/pmix2`; CUDA is `/usr/local/cuda-13.3`.
Do not use the distribution's `libnvidia-ml-dev` installation to add unnecessary
NVIDIA 595 components on the NUC. All existing NVIDIA drivers remain 610.57.04.

Outstanding cutover coordination includes:

- A consistent controller name/address: the NUC's local resolver currently uses
  upstream DNS, while compute nodes resolve `cxl-admin.scc.gatech.edu` privately.
  Do not advertise the NUC's loopback hostname address to remote nodes.
- Matching MUNGE keys. The NUC key differs from the compute keys; it was preserved.
- NUC control-plane service masks, database/state migration and configuration.
- Matching local PAM adoption modules on cxl05/cxl07 with tested admin access.
- Correct Slurm systemd executable paths, controller addresses and mount ordering.
- Runtime PMIx/MPI, NVML, GPU/core affinity, cgroup, accounting and JSON-exporter
  tests against the actual 26.05.6 installation.

Do not run legacy package-based scheduler roles or assume `make software` is safe
for the new source installation: the MPI dependency lists still contain Ubuntu's
`libslurm-dev`. These preparation playbooks do not invoke those roles.
