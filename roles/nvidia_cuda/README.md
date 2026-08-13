# nvidia_cuda

CUDA toolkit, NCCL, and DCGM from the same NVIDIA CUDA repo `nvidia_driver`
adds — runs after it (see `playbooks/gpu.yml`), since it depends on that
repo existing. No-ops on any node without a GPU.

DCGM is enabled here for two consumers: `roles/datadog_gpu` (Phase 9) can
run the optional DCGM exporter backend instead of/alongside native GPU
Monitoring, and it's the same tool a judge would reach for to ask "prove
your GPUs are healthy."

No reboot needed — unlike the driver itself, none of this touches a kernel
module.

## Usage

```bash
make gpu    # nvidia_driver -> nvidia_cuda -> power_management
```
