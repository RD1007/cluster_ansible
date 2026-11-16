# cxl_vendor

Installs the signed Cornelis CN5000 CUDA release **12.4.1.0.2** as part of
[the installation-guide section 4 workflow](../../docs/25-cn5000-section4.md).
The current archive is flat, unlike the original 12.4.0.0.16 wrapper. Its
SHA-256 and 40-file manifest were recorded from the operator's download and
its Release signature verified with the included public key.

The default preserves the installed NVIDIA driver and CUDA toolkit. GPU stack
installation is a separate explicit option; the old 610/CUDA 13.3 pins are
historical reproduction settings, not a reason to downgrade a working stack.
Full installation requires an explicit maintenance flag and a package-install
simulation. It is separate from the normal site deployment and key-only repair.

See [the evidence and deployment notes](../../docs/15-cxl-vendor-install.md)
for captured artifacts, signature verification, package versions and the
limits of the reconstruction. Histories, archives, credentials and vendor
DEBs are excluded from version control. The included GPG key is public.

## Repair repository authentication only

For the current competition cluster, run from the laptop:

```bash
ansible-playbook -i inventories/nuc playbooks/cornelis_repository.yml --check
ansible-playbook -i inventories/nuc playbooks/cornelis_repository.yml
```

This uses `gatech@10.0.0.1` and its existing SSH keys to reach cxl05/cxl07/cxl09.
Compute-node passwordless sudo is required; no sudo is needed on the NUC.
Bigbang is not contacted. This path does not invoke the full vendor installation.

The repair preserves the active local repository URI and version. It checks the
included public key's full fingerprint and verifies that repository's Release
signature before installing the key and replacing `trusted=yes` with `signed-by`.
Private originals are saved under `/var/backups/phoenix-cornelis-key-*`.
`apt-get update` must complete without signature warnings, and the helper checks
that installed vendor package versions remain unchanged. It does not install
packages, load drivers, restart services or reboot. Check mode validates and
reports planned changes without writing APT configuration or refreshing indexes.

The full installation role reuses this same signing repair. Its separate version
assertions and package pins still apply only to the full installation workflow.
