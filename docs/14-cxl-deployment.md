# 14 — CXL nodes through an unmanaged jump host

The administrators installed Ubuntu 26.04.1 Server on cxl05, cxl07 and
cxl09. This workflow configures the installed systems; it does not install
an OS, partition disks, flash firmware, or reboot machines automatically.

Datadog is retired for CXL. See [monitoring and NUC handoff](17-cxl-monitoring.md)
for the current plan; historical monitoring commands below are superseded.

For the current rebuild sequence, MPI workarounds and encrypted snapshots,
see [CXL rebuild and recovery](18-cxl-rebuild-and-recovery.md). The dated
handoff below records earlier observations; subsequent GPU/RDMA validation
is described in that recovery guide.

## November 2 handoff

The hardware teammate reports that Ubuntu installation, NVIDIA open driver
610, CUDA Toolkit 13.3, and Cornelis installation/link testing are complete.
These were handoff details and were subsequently checked on the live nodes. The CXL
inventory now disables driver, toolkit, HPC SDK and Cornelis installation
roles so subsequent deployment preserves that work. An explicit
`make vendor-stack` recipe now records the recovered working procedure;
see [vendor installation reconstruction](15-cxl-vendor-install.md).
HPC SDK installation
has not been reported; the CUDA Toolkit alone does not establish its presence.

Begin with `INV=cxl ENV_FILE=.env.cxl make cxl-audit`. This reads OS/kernel,
storage, PCI devices, installed packages, nvidia-smi, nvcc and libfabric
provider information without sudo or configuration changes. It does not
require the firewall's bastion source-IP setting. The combined CXL deployment
requires functioning GPU/compiler tools and an OPA provider before changes.
Provider enumeration is not a GPU-buffer or network throughput test.

Workstation key access through ProxyJump is now verified on all three
nodes. Sudo still requires interactive authentication. The observed bastion
source address is stored in the ignored local environment file.

The live audit confirms driver 610.57.04 and four RTX PRO 6000 Blackwell
Server Edition GPUs on each node (twelve total). All three are GPU scheduling
members. CUDA 13.3.73 works at `/usr/local/cuda-13.3/bin/nvcc`, while `nvcc`
on the default PATH selects Ubuntu's CUDA 12.4 compiler. Select the intended
toolchain explicitly for builds until module/PATH configuration is settled.
The installed Cornelis CUDA meta package is 12.4.0.0.16. Its missing
`libgdrapi.so.2` dependency was resolved by installing the pinned GDRCopy
userspace library. Both provider listing and `fi_info -p opx` now succeed
as gatech on all three nodes. GPU-buffer transfers remain untested.

The user approved directories on cxl09's existing mirrored root filesystem
for this bring-up. Home and projects remain separate paths, but share free
space with the OS. Independent-filesystem checks are disabled for this
inventory; no disks are repartitioned or formatted.

The install breadcrumb is `~/OS-INSTALL-PROCESS.txt` on bigbang0. Review
gatech/root shell history privately when reconstructing package setup;
history may contain credentials and must not be committed or dumped into
deployment logs. Capture sanitized, reproducible commands and package
versions when integrating the teammate's procedure later.

bigbang0 retains its current CentOS installation and is **only** an SSH
transport endpoint. It is not in any Ansible host group. No packages,
accounts, services, firewall rules or NFS mounts are managed on bigbang0.
The earlier TODO placing Slurm on bigbang0 is superseded by the team's
explicit decision to keep it unmanaged.

## Host placement

| Host | Services/configuration |
|---|---|
| cxl09 | slurmctld, slurmdbd, MariaDB, Munge, NFS home/projects, slurmd, NHC, OPA, four GPUs |
| cxl05 | slurmd, Munge, NHC, OPA, NVIDIA driver/CUDA/DCGM, NFS clients |
| cxl07 | Same roles as cxl05 |
| bigbang0 | SSH jump only; never a deployment target |

The `head`, `storage`, `compute` and `gpu` groups in inventories/cxl/hosts.yml
drive placement. cxl09 also serves as the submission/login node. Hardware
facts supply CPU/memory declarations; GPU counts are detected after the
driver works. The fixture values in tests/cxl-topology.yml are not claims
about the delivered machines.

## Information for the OS installers

- Install Ubuntu 26.04.1 Server on the three CXL nodes only. Configure their
  management networking/DNS so the existing names remain reachable from
  bigbang0. Record IP addresses, host-key fingerprints and recovery access.
- Provide an administrator account with sudo on each node. The example
  uses gatech; change CXL_SSH_USER if the installed account differs.
- Keep the installed mirrors. On cxl09 the approved initial layout uses
  `/srv/cxl/home` and `/srv/cxl/projects` as directories on the existing root
  filesystem. Independent filesystems can be planned separately later.
- Preserve a working console/recovery path for driver and PAM changes.

The NFS role supports mount-point and distinct-filesystem guards for future
storage layouts. They are disabled for the approved shared-root directory
layout. Monitor free space because OS, home and project data share capacity.

## Local settings and SSH

### Temporary team password access from bigbang0

At the user's request, `security_sshd_password_exception_enabled: true`
temporarily allows the shared gatech account to authenticate by password
from bigbang0's observed internal source address. The users and source /32
are explicit inventory settings. Key authentication remains available;
root login and password authentication for other users/sources retain
the baseline policy.

The exception is an EOF Match block in `/etc/ssh/sshd_config`, validated
before writing and activated by an SSH reload. `make ssh-access` applies
only SSH policy and checks positive/negative effective configurations.

**TODO: disable this exception after teammates' keys are enrolled.** Set
`security_sshd_password_exception_enabled: false` in
`inventories/cxl/group_vars/all/site.yml`, then run:

```bash
INV=cxl ENV_FILE=.env.cxl make ssh-access
```

Changing the inventory toggle is necessary so subsequent security runs
keep the exception disabled. No automatic expiry date has been set.

Copy `.env.cxl.example` to `.env.cxl` and keep mode 0600. The existing
`.gitignore` excludes the real file. Set the bastion address, node addresses,
administrator username, local private-key path and database password.

`CXL_BASTION_PRIVATE_IP` is the source address a node sees when bigbang0
opens the forwarded SSH connection. It may differ from the public bastion
address. After verifying the node fingerprint, this read-only command can
show it:

```bash
ssh -J gatech@BASTION_ADDRESS gatech@cxl09 'printf "%s\n" "$SSH_CONNECTION"'
```

The first address is the SSH client's source. Confirm it with the network
administrators before using it in firewall rules. Use your own installed
username when it differs from gatech.

Test SSH and install your public key on each node through ProxyJump. Your
key being installed on bigbang0 alone does not grant access to the nodes.
Verify replacement host-key fingerprints through the installers/console
after reimaging; do not bypass verification. No agent forwarding or copying
of private keys onto the jump host is required by this workflow.

Then select the dedicated environment in the workstation shell:

```bash
export INV=cxl
export ENV_FILE=.env.cxl
make ping
```

All make targets that touch nodes run an additional CXL inventory/preflight
guard. It requires exactly the three reviewed managed hosts and the local
address settings. The SSH-hardening key-login test also follows ProxyJump.
The bastion is never part of `hosts: all`.

## Staged deployment

Use the same Ansible environment/collections as the Ubuntu lab:

```bash
make bootstrap ANSIBLE_ARGS='--ask-become-pass'
make security ANSIBLE_ARGS='--ask-become-pass'
make slurm
make nhc
```

Security/storage creates the project group `phoenix` with GID 20000 and a
group-collaborative `/projects/phoenix` directory. sudo-group policy matches
the earlier lab setup; the OS administrator must be in that group.

The same paths are provided everywhere:

| Path | cxl09 | cxl05/cxl07 |
|---|---|---|
| /shared/home | Bind mount of /srv/cxl/home | NFS from cxl09 |
| /projects | Bind mount of /srv/cxl/projects | NFS from cxl09 |
| /apps | Symlink to /projects/apps | Same symlink into shared storage |

Existing administrator homes remain local. New cluster users can have
shared homes; explicit, identical numeric UIDs/GIDs are required. Shared
authorized_keys and home directories are modified on the NFS server only,
so clients do not need root access through a root-squashed export.

GPU inventory members are cxl05, cxl07 and cxl09. Existing vendor installations
are preserved, including when running `make gpu` or `make software` with
the CXL inventory. Inspect reboot markers and arrange
any required reboot with console access. The initial CXL inventory does not
invent or apply GPU power caps or CPU-governor policy. VBIOS, NIC firmware,
and BMC updates require hardware-specific procedures; no firmware flashing
is implemented by this workflow.

## Cornelis OPA packages require a qualified release

The teammate-installed fabric is preserved; `opa_enabled` is false for CXL.
The following package-management procedure is for later integration after
reviewing their working installation, not part of the current bring-up.
This fabric uses the OPA role, not the old ConnectX/RoCE triangle role.

Although the vendor packages are preserved as-is, the installed stack needed
four corrections before MPI would run over `opx` (driver version, IB device
names, locked memory, PMIx). These are applied idempotently by `make opa` with
`opa_fabric_fixes_enabled: true` and verified across all three nodes. For how to
run GPU vs CPU-only MPI jobs over the fabric, and the full fix list, see
[MPI over the Omni-Path fabric](16-mpi-fabric.md).
Provide a Cornelis release appropriate for the exact adapter model, Ubuntu
26.04 kernel, and CUDA version. A generic Ubuntu filter in the vendor
download library is not proof that any particular package supports this
adapter/kernel combination. This must be checked with the release notes
or vendor before installation.

Use an ignored file such as `local/cxl-opa.yml`:

```yaml
opa_release: REPLACE_WITH_VALIDATED_RELEASE
opa_provider: opx  # or psm2, as required by the actual hardware/release
opa_packages:
  - url: https://YOUR_PACKAGE_MIRROR/VALIDATED_PACKAGE.deb
    sha256: REPLACE_WITH_64_HEX_DIGIT_HASH
    filename: VALIDATED_PACKAGE.deb
```

List the complete, dependency-ordered CUDA-enabled DEB set, including its
development libraries and tools. The role checks provenance, installs the
packages, records reboot requirements and checks the selected provider.
It does not guess a release or firmware image. Different host-specific
package lists may be provided when necessary.

```bash
make opa ANSIBLE_ARGS='-e @local/cxl-opa.yml -e opa_enabled=true'
# Inspect reboot requirements and perform the approved reboots first.
make slurm
make nhc
make software
make validate
```

`make software` uses `playbooks/cxl_software.yml` for this inventory. It
builds the pinned GDRCopy userspace library to resolve `libgdrapi.so.2`,
uses Ubuntu GCC/G++/GFortran 13.4 packages, builds OpenMPI 5.0.8 with the
Cornelis OFI transport and CUDA 13.3, installs Lmod, and installs Apptainer
1.4.5-1 from Ubuntu's signed archive. The upstream 1.5.3 DEB requires
`libfuse3-3`, while this OS supplies `libfuse3-4`; the native package avoids
that dependency mismatch. It preserves the hardware team's
driver and Cornelis packages. Spack, AMD toolchains and HPC SDK are not
part of this focused stage.

Select the software in a fresh login shell with:

```bash
module load openmpi/5.0.8
# Also loads gcc/13.4.0 and cuda/13.3.
module list
nvcc --version
mpirun --version
apptainer --version
```

The OpenMPI module selects FI_PROVIDER=opx, the cm PML and OFI MTL. Transport
settings belong to that module rather than being forced on every login or
container. Application jobs, GPU-buffer transfers, communication performance
and benchmarks are deferred at the user's request. Provider enumeration and
component/version checks do not establish application readiness.

The software stage was applied successfully to all three live nodes.
Fresh login-shell checks confirmed GCC/GFortran 13.4.0, CUDA 13.3.73,
OpenMPI 5.0.8 with its CUDA-support flag and OFI component, and Apptainer
1.4.5 on every node. `module load openmpi/5.0.8` loads the matching compiler
and CUDA modules. No application jobs or benchmarks were run for this stage.

`make cxl-site` chains vendor-runtime inspection → bootstrap → security/storage → Slurm,
and `make site` selects that sequence when INV=cxl. A first bring-up should
use the individual stages above, since driver/fabric changes may require
reboots before Slurm can start. Existing CXL memory-tier configuration is
not applied automatically by this sequence.

## Isolation, health and network policy

- Slurm configures cgroup v2 limits, NVML GPU resources on GPU members,
  process tracking and per-job mount namespaces for /tmp and /dev/shm.
  This is mount isolation, not a promise of full user/PID namespace isolation.
- cxl05/cxl07 use pam_slurm_adopt. Administrator group membership is checked
  before installing restrictions. Ordinary SSH access requires a running
  allocation. cxl09 retains ordinary login/submission access; it does not
  require a job merely to log in and submit one.
- A separate generated SSH session stack excludes pam_systemd for adopted
  compute sessions, preserving the other normal session modules. Review
  this if PAM is customized after installation.
- NHC 1.4.3 is pinned by commit. Baseline checks cover shared mounts, a
  physical-memory range of 95–105% of RAM detected at configuration time,
  and slurmd. Slurm invokes it every 300 seconds. `make nhc`
  checks in a mode that does not drain nodes; expand hardware-specific
  checks only after the machines' actual resources are verified.
- Each managed node trusts the three compute-node IPv4 addresses for
  intra-cluster traffic. Public/global NFS and Slurm port openings are
  removed; SSH from bigbang0 is allowed only from its internal source IP.
  No firewall changes are made on bigbang0. Other pre-existing firewall
  exceptions are not silently erased and must be reviewed separately.
- The Slurm step callback range is 60001–61000. MariaDB binds to loopback;
  scheduler/accounting RPCs stay within the trusted cluster sources.

For a new user's extra-vars file, provide target_uid, target_gid,
target_groups (e.g. `[phoenix]`) and target_pubkey, then use
`make adduser USER=NAME ANSIBLE_ARGS='-e @local/new-user.yml'`. Local groups
are the initial identity approach; LDAP is not installed.

### Enrolled individual accounts

| Account | UID / primary GID | Shared home | Groups |
|---|---|---|---|
| rdillon9 | 20001 / 20001 | /shared/home/rdillon9 | sudo, phoenix |
| ddiaz66 | 20002 / 20002 | /shared/home/ddiaz66 | sudo, phoenix |
| otasci3 | 20003 / 20003 | /shared/home/otasci3 | sudo, phoenix |
| sshi77 | 20004 / 20004 | /shared/home/sshi77 | sudo, phoenix |
| mdong72 | 20005 / 20005 | /shared/home/mdong72 | sudo, phoenix |
| alambert48 | 20006 / 20006 | /shared/home/alambert48 | sudo, phoenix |

These accounts are configured on all three nodes and associated with the
Slurm `phoenix` account in cluster `cxl`. Home directories are mode 0700.
All enrolled users receive passwordless sudo and the administrator SSH-adoption bypass
under the existing sudo-group policy. Personal login uses the enrolled
public keys; no personal passwords were assigned. Temporary gatech access
from bigbang0 remains available.

The source of truth is `inventories/cxl/group_vars/all/users.yml`. All six
team accounts are enrolled. Apply future account/key updates with:

```bash
INV=cxl ENV_FILE=.env.cxl make accounts
```

From the appropriate person's laptop:

```bash
ssh -J gatech@BASTION_ADDRESS rdillon9@cxl09
# Or: ssh -J gatech@BASTION_ADDRESS alambert48@cxl09
```

The jump-host login stays gatech; the destination username is personal.
Private laptop keys are not copied to bigbang0 or the nodes.
Enrollment verification passed for UID/GID consistency, home/key-file
permissions, passwordless sudo, project-file creation and Slurm associations
on all three nodes. rdillon9's actual laptop-key SSH login also passed on
all three. alambert48's authorized key was checked against the supplied
public key; Aiden should confirm login using his own private key.

## Optional spare Ethernet port at boot

The disconnected `eno2np1` port is optional on all three CXL nodes. The
management interface `eno1np0` remains required. This prevents the
installer's network-online check from waiting 120 seconds for an unused
port before NFS and Slurm startup.

```bash
INV=cxl ENV_FILE=.env.cxl make network-boot
```

The focused play runs one node at a time. The common role writes
`/etc/netplan/90-cluster-optional-interfaces.yaml`, verifies that the merged
configuration changes only the requested optional flags, runs
`netplan generate`, reloads systemd unit definitions and tests the corrected
wait-online service. It does not apply/restart networking or reboot nodes.
The same policy is included in subsequent bootstrap runs. A full reboot
acceptance test is a separate coordinated operation.

## Verification scope and references

Local checks cover role placement, exclusion of the jump host, ProxyJump
settings, heterogeneous Slurm template rendering, export formatting and
disabled power-cap behavior. No CXL nodes have been provisioned or
benchmarked by these tests. After OS installation, verify access/storage,
driver reboots, OPA/CUDA transfers, jobs, SSH adoption/cleanup, namespaces,
NFS permissions and failure handling on the actual systems.

[Slurm PAM adoption](https://slurm.schedmd.com/pam_slurm_adopt.html),
[Slurm namespace plugins](https://slurm.schedmd.com/namespace.html),
[NHC upstream](https://github.com/mej/nhc),
[Cornelis download library](https://customercenter.cornelis.com/).
