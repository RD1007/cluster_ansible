# nvidia_hpc_sdk

NVIDIA HPC SDK (nvc/nvc++/nvfortran, HPC-X, NCCL/NVSHMEM) via NVIDIA's own
repo — same pattern as `nvidia_driver`'s CUDA repo. No-ops on any node
without a GPU.

Adds the SDK's own modulefile directory
(`/opt/nvidia/hpc_sdk/modulefiles`) to Lmod's search path rather than
hand-writing modulefiles for it — the SDK already ships correct ones.

## Known limit

The modulefile directory path is the one NVIDIA documents; not confirmed
against a real install (no GPU hardware in this session).

## Usage

```bash
make software
module avail    # after a real run — nvhpc should be listed
```
