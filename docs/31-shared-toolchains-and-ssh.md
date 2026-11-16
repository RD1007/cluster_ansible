# Shared toolchains and personal SSH keys

The original per-user laptop public keys in `vars/team-identities.json` remain
authorized. New shared-home inter-node keypairs were generated for five users;
sshi77's existing keypair was preserved. Private keys stay in their respective
`/shared/home/<user>/.ssh/id_ed25519`, owned by that user with mode 0600. Laptop
private keys were not copied. Public host keys for the available machines were
read through the authenticated administrative transport, not blindly accepted
from a network scan. Each inter-node public key is authorized only for its own
account, alongside that user's existing laptop key.

All six accounts passed real private-key authentication to the NUC. rdillon9 also
passed NUC-to-cxl07 SSH inside an owned Slurm allocation. PAM adoption restrictions
remain in force, so a working SSH key does not bypass the job requirement on a
compute node. NUC permissions and existing compute sudo policy were retained.

```bash
ansible-playbook -i inventories/cn5000 playbooks/shared_home_ssh.yml \
  --limit brainard-6,cxl05,cxl07
```

## Versions and placement

| Component | State |
| --- | --- |
| GCC/G++/GFortran 13.4.0 | Original Ubuntu package build 13.4.0-10ubuntu1, already present on cxl05/cxl07; matching packages added on the NUC |
| GCC aliases | `/apps/gcc-13.4.0/bin`, pointing to the versioned `/usr/bin/*-13` binaries on each host |
| OpenMPI 5.0.8 | Rebuilt with OFI and CUDA at `/apps/openmpi/5.0.8` |
| CPU-only libfabric | Vendor source 2.6.0a1 from `/usr/src/libfabric-2.0.0-2195`, OPX enabled and CUDA disabled, at `/apps/libfabric-nocuda` |
| Lmod | Existing OS installation retained; shared modules republished under `/apps/modulefiles` |
| CUDA 13.3 | Existing compute installations retained; compiler build 13.3.73 |
| Slurm 26.05.6 | Existing source version retained; module available |
| Apptainer 1.4.5 | Existing local installation retained |

The unqualified OS `/usr/bin/gcc` remains 15.2.0. Loading `gcc/13.4.0` selects
13.4.0 through the restored shared aliases. No GCC 15 module was substituted
for the original compiler. GCC, C++ and Fortran versions were verified on the
available machines; a Fortran program compiled and ran on the NUC.

For CPU-only MPI jobs, request no GPU and load modules in this order:

```bash
module load openmpi/5.0.8 libfabric-cpu
```

For GPU MPI jobs, use a clean module environment and request GPU resources:

```bash
module purge
module load openmpi/5.0.8
```

The OpenMPI module also loads GCC 13.4.0 and CUDA 13.3. Do not load
`libfabric-cpu` for GPU jobs. The NUC has a local loader-cache fallback to the
CPU library for client tools; that setting is not exported to compute-node GPU
jobs. Their installed vendor CUDA libfabric is retained. The existing workload
GDRCopy selection and site PMIx hash setting are retained.

## Build and publication

`nuc_mpi_rebuild.yml` stages a new explicit rebuild. It uses the existing software
catalog versions/checksums, CXL OpenMPI transport arguments, and CPU-libfabric
configure arguments. Compilation runs as rdillon9 in a bounded Slurm allocation
on cxl07 (eight CPUs, no GPUs), using its qualified vendor headers and source.
The outputs are staged on the NUC share, never installed as root on the compute
node. The OpenMPI archive checksum is verified before extraction.

```bash
ansible-playbook -i inventories/cn5000 playbooks/available_toolchains.yml \
  --limit brainard-6,cxl05,cxl07
ansible-playbook -i inventories/cn5000 playbooks/nuc_mpi_rebuild.yml \
  --limit brainard-6,cxl07
```

The completed build is under
`/srv/phoenix/projects/phoenix/.software-builds/mpi-mmyd0ebs`, job 203.
`READY.json`, `manifest.json`, `build.log`, `cpu-provider-list.txt` and
`openmpi-components.txt` record provenance and checks. All files and symlinks are
verified before publication. Conflicting live installations are refused rather
than silently overwritten.

```bash
ansible-playbook -i inventories/cn5000 playbooks/nuc_mpi_publish.yml \
  -e mpi_publish_stage=/srv/phoenix/projects/phoenix/.software-builds/mpi-mmyd0ebs
ansible-playbook -i inventories/cn5000 playbooks/nuc_mpi_modules.yml
```

The original full CXL installation workflow remains historical. Do not run it to
reinstall packaged Slurm, drivers or firewalls while restoring software.

## Validation and remaining work

A three-rank, two-node CPU MPI Allreduce passed on cxl05/cxl07 with the CPU OPX
library. A two-rank, two-node GPU test used CUDA kernels and device-memory MPI
Allreduce buffers; both ranks returned the expected result. It was compiled with
GCC 13.4 and CUDA 13.3 for the installed Blackwell compute capability 12.0.
These are functional tests, not a bandwidth benchmark or proof of a particular
zero-copy/GPUDirect path.

Evidence is under ignored `local/nic-change-review/`: `mpi-cpu-validation.log`,
`mpi-gpu-validation.log`, `fortran-validation.log`, `shared-home-ssh.log`, and
compiler/MPI publication repeat-run logs. No application source, datasets, old
home contents or competition application results were recovered. Those remain on
cxl09 or teammate backups. cxl09 itself is still offline and has not been updated.
