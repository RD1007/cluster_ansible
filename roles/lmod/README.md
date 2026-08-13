# lmod

"Skip for now" in `build-a-cluster/README.md` — with four coexisting
toolchains (`gcc_openmpi`, `nvidia_hpc_sdk`, `amd_toolchain`, `spack`) and
software-environment-management on the CORE rubric, it stops being
optional. Installs Lmod itself, points its `MODULEPATH` at
`/apps/modulefiles` (shared over NFS, so every node sees the same modules),
and deploys hand-written modulefiles for the two toolchains this repo
builds from source (`gcc_openmpi`, Phase 8). `nvidia_hpc_sdk` and `spack`
ship their own modulefiles and just need their directories added to the
search path — see those roles.

## Usage

```bash
make software
module avail    # after a real run
```
