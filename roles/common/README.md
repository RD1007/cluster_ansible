# common

Baseline packages and OS tuning every node needs regardless of its role in
the cluster: CRB + EPEL enablement, the Development Tools group (needed to
bootstrap GCC and build everything else later), chrony, and a starting-point
sysctl profile for network buffers and swappiness.

Idempotent, no reboot required. Runs after `preflight` and before every
role-specific concern (`security`, `network_fabric`, `gpu`, ...).

## Usage

```bash
make bootstrap      # preflight + common
make site            # runs early, as part of bootstrap
```
