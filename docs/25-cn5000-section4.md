# CN5000 installation guide, section 4

Authority: `Fabric_Installation_CN5000_v5_1.pdf`, revision 5.1, November 2026,
section 4, pages 66–86. The controller copy is
`/home/ryan/Downloads/Fabric_Installation_CN5000_v5_1.pdf`.
Its SHA-256 is `1106924aa40da43789d675545bc6b8418d419487909df6f19b837841a1dbeadb`.
The guide supplies procedures and version placeholders. The libfabric 2.3.0
download on page 78 is an example, not a mandatory upgrade target.

## Reviewed inputs

| Component | Selected input |
| --- | --- |
| Hosts | cxl05 `10.0.0.5`, cxl07 `.7`, cxl09 `.9` |
| Management transport | gatech through NUC `10.0.0.1`; its key stays on the NUC |
| Fabric Manager | cxl05, preserving the existing placement |
| OS/kernel | Ubuntu 26.04, common running kernel; observed `7.0.0-42-generic` |
| NVIDIA/CUDA | Preserve working driver `610.57.04` and toolkit `13.3.1-1` |
| Cornelis target | `cn5000-pkgs-cuda-meta=12.4.1.0.2` |
| Cornelis kernel packages | `opxs-modules-dkms-cuda=7.0.0-r653` |
| Cornelis GPU libfabric package | `libfabric-cuda=2.0.0-2195` (vendor package version) |
| GDRCopy | NVIDIA 2.6-1 packages for CUDA 13.3 / Ubuntu 26.04 |
| NCCL | `2.31.2-1+cuda13.3`, avoiding the repository's newer CUDA 13.5 candidate |
| AWS OFI NCCL | Release 1.22.0, checksum-pinned |
| MPI | Existing `/apps/openmpi/5.0.8`; verified before use, not rebuilt |

The vendor libfabric API/runtime version can differ from its Debian package
version. Record both instead of assuming one identifies the other.

The Cornelis archive is ignored by Git at
`local/vendor-install-evidence/CN5000_OPXSoftware-UBUNTU26.04-12.4.1.0.2.tgz`.
SHA-256: `a47766503fbdfd96d41a2edf2d00c50d811d8f8d36a72bae2ec8ceb526226c83`.
Its GPG fingerprint is `539F117DA0526A46AEC48411129574B0BC75962E`.
Preserve the private artifact cache with the deployment environment.

## Scope and applicability

| Guide reference | Implementation / applicability |
| --- | --- |
| 4.1 / 4.1.1 | Matching OS/kernel checks, explicit maintenance gate, compiler/Tcl/Expect prerequisites, node descriptions and time checks |
| 4.1.1 privileged management | Ansible uses the established gatech + sudo model; direct root SSH remains disabled. FastFabric's root-SSH bulk workflows are not used |
| 4.1.1.1 hostname resolution | Existing management DNS remains. Operator explicitly excludes IPoIB addresses and `HOSTNAME-opa` mappings |
| 4.1.1.2 performance tuning | Firmware tuning remains separate; no speculative BIOS changes |
| 4.1.2 | Preserve GRUB parameters and append `iommu=pt`; activation requires reboot |
| 4.1.3 / RCCL | Not applicable: these hosts have NVIDIA GPUs |
| 4.1.4.1–2 | Preserve working packaged NVIDIA/CUDA, validate driver sources and built symbols, install Ubuntu prerequisites and complete GDRCopy before OPX |
| 4.1.4.3 | Install DKMS module, API library, tests, top-level GDRCopy package in the specified order; test GPU mappings after reboot |
| 4.1.4.4–5 | Persistent NVIDIA → GDRCopy → hfi1 load order; check kernel messages and the real running modules |
| 4.1.4.6 | Install NCCL and build OFI plugin against GPU libfabric/CUDA/existing MPI; require later NCCL logs showing OFI and OPX |
| 4.1.5 | RPM-only workaround not applicable; no dummy Ubuntu CUDA packages |
| 4.1.6 | Optional libfabric source-build procedure; the verified vendor GPU package is used here |
| 4.1.7 | RPM rebuild instructions not applicable to Ubuntu |
| 4.2 | Signed local repository, verified manifest, explicit CUDA meta package and controlled rolling reboots |

The guide's CUDA runfile example is not layered over the working APT/DKMS
driver installation. Equivalent prerequisites, source/symbol availability,
module load order and runtime behavior are checked for the installed stack.
The guide's `trusted=yes` example is replaced with its verified signing key
and a repository-scoped `signed-by` reference.

## Commands

Read-only audit, including while preparing maintenance:

```bash
ansible-playbook -i inventories/cn5000 playbooks/cn5000_audit.yml
```

Configure the NUC as time server, entering the NUC sudo password:

```bash
ansible-playbook -i inventories/cn5000 playbooks/cn5000_ntp.yml --ask-become-pass
```

The private NTP key is generated in ignored `local/nuc-secrets/chrony-cn5000.key`
with mode 0600 and installed as key 60026 in the existing Chrony key files.
This authenticates the private NUC source; otherwise Ubuntu's authenticated
NTS pools cause Chrony to exclude the unauthenticated source as untrusted.
Public NTS pools remain available as fallback, with their `prefer` flags
removed so that the authenticated NUC is the single preferred source.
Keep this controller key in the encrypted recovery workspace, not Git.

After the team pauses launchers and nodes are idle:

```bash
ansible-playbook -i inventories/cn5000 playbooks/cn5000_section4.yml \
  -e cn5000_host_apply=true -e cn5000_host_allow_reboot=true
```

The compute nodes use passwordless sudo. The SSH transport intentionally runs
the inner SSH from the NUC, without copying its private key or using agent
forwarding. It preserves host-key checking and uses piped Ansible transfers.
The retired jump host is not contacted.

If the retired firewalld daemon has reactivated, its old 10.22.x rules can
block DNS even while UFW is inactive. The maintenance preflight refuses that
state. The explicit cleanup preserves rule snapshots, stops/disables/masks
only firewalld, leaves UFW inactive, and verifies the NUC NAT rule:

```bash
ansible-playbook -i inventories/cn5000 playbooks/retire_firewalld.yml \
  -e cn5000_retire_firewalld=true --ask-become-pass
```

The kernel is checked across all nodes before mutation. Nodes are then updated
and rebooted in order cxl07, cxl09, cxl05, with acceptance checks before moving
on. The Fabric Manager host is last. Recovery inventories are under
`/var/backups/cn5000-section4-*`; repository originals are backed up separately.
The old local repository is retained for rollback. No Slurm installation,
firewall enablement, IPoIB assignment or firmware update is performed.

## Vendor compatibility exception

The signed r653 DKMS source still supplies `MVERSION=0scm`; the signed CUDA
libfabric source still checks for a driver label of at least `10.14` before
opening GPU-memory endpoints. The workflow retains the team's workaround as
an explicit `/etc/dkms/opxs-modules-dkms-cuda.conf` build override. This is a
local compatibility label, **not** a Cornelis release/version claim. Source
packages remain unchanged. NVIDIA headers are selected explicitly from the
installed driver source. Package versions, manifests, kernel messages,
GDRCopy tests and runtime provider behavior establish readiness.

The old package-source editing workaround in `roles/opa` is now opt-in, and
the legacy inventory no longer enables automatic reboots. Future work should
replace the compatibility override when Cornelis fixes the label/check.

## Runtime acceptance

After each reboot require: `iommu=pt`, the same four working GPUs and driver,
loaded gdrdrv, all three hfi1 NVIDIA support messages, GDRCopy sanity on each
GPU, an OPX FI_HMEM provider with GDRCopy enabled, and restored home/project
mounts. Chrony must synchronize; the NUC is preferred with upstream fallback.

The opt-in `nccl-opx/1.22.0` module selects the shared OFI plugin and GDRCopy.
NCCL acceptance additionally requires a real multi-node transfer whose logs
identify AWS OFI and provider OPX. A successful build or `ldd` is insufficient.
Host-built plugins need separate validation inside application containers;
the HPL/MFC recipes are owned by the application teammates.

Sources for details not pinned by the guide:
[NVIDIA GDRCopy CUDA 13.3 packages](https://developer.nvidia.com/w/compute/redist/gdrcopy/CUDA%2013.3/ubuntu26_04/x64/),
[NVIDIA GDRCopy](https://github.com/NVIDIA/gdrcopy),
[AWS OFI NCCL 1.22.0](https://github.com/aws/aws-ofi-nccl/releases/tag/v1.22.0).
