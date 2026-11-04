# common

Supports Ubuntu 26.04 LTS only. Enables universe/multiverse, installs apt
development tools and base packages, enables chrony and applies sysctl
tuning. Bootstrap never formats disks, upgrades the whole OS or reboots.

`common_netplan_optional_interfaces` adds an overlay for configured spare
Ethernet ports, while rejecting the default-route interface. It regenerates
Netplan/systemd boot-readiness output and tests the readiness service without
restarting networking. CXL marks only eno2np1 optional. Apply independently:

```bash
INV=cxl ENV_FILE=.env.cxl make network-boot
```
