# nvidia_driver

GPU hosts only: installs headers for the running Ubuntu 26.04 kernel,
DKMS, NVIDIA's signed ubuntu2604 apt repository, nvidia-open and the
persistence daemon. Uses open kernel modules for Blackwell. A driver
change records the repository's reboot-required marker. It never reboots.
Secure Boot/MOK enrollment, driver/kernel compatibility and GPU behavior
must be verified on hardware. CPU-only hosts skip this role's tasks.
