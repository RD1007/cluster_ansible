# Recorded CXL NVIDIA, CUDA and Cornelis installation

This document records the **original** 12.4.0.0.16 installation. The current
target and procedure are in [CN5000 guide section 4](25-cn5000-section4.md).
Use that workflow for maintenance; the old archive layout, package pins and
userspace-only GDRCopy instructions below are historical evidence.

This recipe was reconstructed from gatech/root shell histories and APT
logs on cxl05, cxl07 and cxl09, then checked against installed packages,
DKMS registrations and the actual Cornelis distribution. Raw histories are
private files under ignored `local/vendor-install-evidence/`; they are not
copied into this document or committed to Git.

## What the evidence establishes

All three nodes ended with the same stack:

| Component | Recorded package version |
|---|---|
| NVIDIA keyring | cuda-keyring 1.1-1 |
| NVIDIA branch selection | nvidia-driver-pinning-610 610-2ubuntu1 |
| NVIDIA open driver | nvidia-open / nvidia-driver-open / nvidia-dkms-open 610.57.04-1ubuntu1 |
| NVIDIA persistence daemon | nvidia-persistenced 610.57.04-1ubuntu1 |
| CUDA toolkit | cuda-toolkit-13-3 13.3.1-1; nvcc reports 13.3.73 |
| Cornelis CUDA stack | cn5000-pkgs-cuda-meta 12.4.0.0.16 |
| Cornelis CUDA kernel modules | opxs-modules-dkms-cuda 7.0.0-r624 |
| Cornelis CUDA libfabric | libfabric-cuda 2.0.0-2174 |

DKMS reports NVIDIA and Cornelis modules installed for kernels
7.0.0-31-generic and 7.0.0-42-generic. Secure Boot is currently disabled.
These observations record this installation; they are not vendor
qualification of other kernels or a Secure Boot enrollment procedure.

The histories show an initial 615 branch attempt, followed by branch 610
and explicit 610.57.04 packages. The automated recipe starts with 610.
It does not replay the failed branch attempt, full upgrades, autoremove,
fix-broken commands, ad hoc debug commands or shell history wholesale.

The successful sequence was:

1. Install NVIDIA's Ubuntu 26.04 `cuda-keyring_1.1-1_all.deb`.
2. Install the branch-610 pinning package before the open driver packages.
3. Install the versioned CUDA 13.3 toolkit.
4. Extract the Cornelis distribution, including its nested archive.
5. Register its local APT repository and install the CUDA meta package
   with `--no-install-recommends`.
6. Activate the drivers through module loading/reboot and inspect runtime
   readiness. The automation records a reboot requirement when kernel
   packages change; it does not reboot automatically.

The prior missing `libgdrapi.so.2` dependency is handled by the existing
`gdrcopy` role after vendor packages are installed.

## Captured distribution and verification

The actual 68,035,168-byte outer distribution was recovered from cxl09 and
saved on the controller at:

```text
local/vendor-install-evidence/CN5000_OPXSoftware-UBUNTU26.04-12.4.0.0.16.tgz
```

The archive is ignored by Git. Preserve it in the team's private deployment
backup. A fresh checkout alone does not contain the licensed vendor payload.
Set `cxl_vendor_archive_source` if restoring it from another local location.
The download's original Cornelis URL was not recoverable from the node
histories, so the playbook uses the captured artifact rather than guessing
a URL.

Outer SHA-256:

```text
a42be74f4f5884404d100fb0caacecc633eba7c904e9f9698b0266ac35970474
```

Nested payload SHA-256:

```text
6261937ac8979ff641ab983ef384d7496dda143f4b080e72b2c33ecfb5ad21cc
```

The role verifies 38 repository artifact hashes and the signed `Release`
file before vendor package changes. The signing key fingerprint is:

```text
539F117DA0526A46AEC48411129574B0BC75962E
```

The signature verified successfully with the public key supplied in the
captured distribution. Its fingerprint and artifact hashes are anchored
to that observed distribution, not an independent verification with
Cornelis support. Public key material and the checksum manifest are in
the role; vendor packages and raw histories remain outside Git.

The teammate used `[trusted=yes]` for the local repository. Because its
release signature verifies, the new recipe uses that public key with
`signed-by` instead. This repository-metadata change is planned but has
not been applied to the running nodes during reconstruction.

## Entry point

The explicit target is separate from the normal, already-working CXL
deployment. Generic driver/CUDA/OPA management flags remain disabled.

Review against installed nodes:

```bash
INV=cxl ENV_FILE=.env.cxl make vendor-stack ANSIBLE_ARGS='--check --diff'
```

Apply on a prepared Ubuntu node when intentionally installing this stack:

```bash
INV=cxl ENV_FILE=.env.cxl make vendor-stack
```

Run bootstrap first so Python, APT and GnuPG tools are available. On a
fresh installation the captured archive must be present on the controller.
The role restores its two distribution layers under `/opt/cornelis`,
verifies them, and enables the local APT repository. Check mode on a fresh
node cannot fully model extraction or package resolution before the
repository/keyring exists; normal check-mode review uses the installed
nodes' verified repositories.

Exact NVIDIA versions still depend on availability in NVIDIA's repository;
this task did not mirror the NVIDIA driver/toolkit DEBs. A changed driver
branch is not silently downgraded by fix-broken or allow-downgrades flags.
Review a maintenance migration separately when the installed state differs.

The OS installer's serial console/PXE/nouveau workaround is described in
the existing OS breadcrumb on bigbang0. This role starts after a working
Ubuntu installation and does not automate the OS installation, BMC,
Secure Boot enrollment, firmware flashing or changes on bigbang0.

## Verification scope

The captured archive's two layers were unpacked locally and all 38 hashes
and the repository signature verified. A modified-package fixture was
rejected by the verifier. Playbook lint/syntax checks and a check-mode
review against installed nodes are used to validate the reconstruction.
The check-mode run passed on cxl05 and cxl09: only the signing key and
repository configuration were proposed changes, with no vendor package
changes planned. cxl07's history/package evidence was collected successfully,
but its later SSH connections closed through both bigbang0 and a cxl09
relay, so its check-mode review could not finish. No package changes,
repository changes or reboots were applied during this reconstruction.
The recipe has not yet been tested by wiping and rebuilding a node.
Application and GPU-buffer communication validation remain deferred.

[NVIDIA Ubuntu installation guide](https://docs.nvidia.com/datacenter/tesla/driver-installation-guide/ubuntu.html)
documents the keyring, branch-pinning and open-driver installation order.

## November 4 recovery update

The package reconstruction above remains the vendor installation recipe.
The partner's later MPI fixes (DKMS version, RDMA naming, memlock, PMIx hash,
GDRCopy disable and CPU-only libfabric) are also required for the working
cluster. Native OPX MPI and direct GPU-memory transfers covering all twelve
GPUs have now passed. See [rebuild and recovery](18-cxl-rebuild-and-recovery.md)
for the staged order, reboot controls, validation scope and encrypted backups.
No wipe-and-rebuild rehearsal has been performed.
