# nvidia_driver

Installs the NVIDIA driver via the DNF module stream, not a raw `.run`
installer or a hand-picked RPM list — matches how NVIDIA documents RHEL9
installs and lets `dnf` handle kernel-module rebuilds on kernel updates
(DKMS). No-ops on any node without a GPU (`has_gpu` — see
`group_vars/gpu.yml`).

**Uses the open kernel modules (`open-dkms` stream), not the closed
driver.** RTX PRO 6000 Blackwell Server Edition needs them — NVIDIA
dropped closed-source driver support for Blackwell-generation GPUs. This
is a correctness requirement, not a preference.

Sets `reboot_required` on install/upgrade — driver changes need a reboot
and this must land before the pre-benchmark freeze (`make freeze`, Phase
10 gate).

## Known limit

The `@nvidia-driver:open-dkms` module-install syntax is written to match
NVIDIA's documented RHEL9 flow, but hasn't been exercised against a real
dnf/RPM environment (no RHEL9 box in this session) — confirm on first real
run.

## Usage

```bash
make gpu    # nvidia_driver -> nvidia_cuda -> power_management
```
