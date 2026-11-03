# gcc_openmpi

For `INV=cxl`, `gcc_openmpi_use_packaged_compiler: true` installs Ubuntu's
GCC/G++/GFortran 13 packages on every node, checks GCC's upstream version,
and publishes binary aliases under `/apps/gcc-13.4.0/bin`. It does not build
GCC from source. OpenMPI is built once on cxl09 with the vendor libfabric,
external Ubuntu PMIx, and the existing CUDA 13.3 toolkit. Other inventories
retain the source-build backend described below.

Builds GCC and OpenMPI from source into `/apps`, matching
`build-a-cluster/README.md`'s exact process (Ubuntu's system GCC
bootstraps GCC 13; OpenMPI configures against that GCC plus
`slurm_build`'s pmix). Not one of the five roles PLAN.md names for Phase 8
by name — added because `group_vars/all/versions.yml` already pins exact
`gcc`/`openmpi` versions (committed in Phase 1) and `lmod`'s modulefiles
need real installed paths to point at. Builds once, on the head node, into
the NFS-shared `/apps` — every other node picks it up with no separate
distribution step. Ubuntu PMIx, UCX and Slurm development libraries are
installed on every node; later software roles still run on compute nodes.

**Ordering dependency, enforced by `playbooks/site.yml`'s phase order, not
this role:** OpenMPI's `--with-slurm` needs Slurm's headers/libs already
installed, which is `slurm_controller`/`slurm_compute` (Phase 7) — running
`make software` requires the earlier security/storage and Slurm phases.

GCC is checked out at the pinned **commit**
(`group_vars/all/versions.yml`'s `sw.gcc.commit`), not a branch — see that
file's comment for how it was resolved (`releases/gcc-13.4.0` turned out to
be a tag, not the `releases/gcc-13` branch the version number suggests).

## Known limit

Both builds are genuinely slow (GCC especially — hours, not minutes).
Patched GCC 13.4.0 has built and installed on pho-storage1, with C, C++,
Fortran, Go, AddressSanitizer and UndefinedBehaviorSanitizer compile/run
smoke tests passing. OpenMPI 5.0.8 has built and installed, with four-rank
C, C++ and Fortran MPI_Allreduce tests passing under both mpirun and
Slurm's PMIx launcher on the single node. Multiple-node fabric behavior
remains unverified. Prerequisites
are downloaded into the source tree; compilation uses a separate
versioned directory, `/tmp/gcc-build-<version>`. The pinned prerequisite
script's final `isl` link marks successful preparation, rather than the
mere existence of a build directory.

The role applies the recorded upstream GCC 13.4 glibc/termio compatibility
patch from patches/. The source checkout is managed and reset to its pinned
commit before reapplying the patch; keep manual source changes in recorded
patches. Build output is saved on the node as
`/tmp/gcc-build-<version>/build.log`. A failed build reports at most 20
matching error lines instead of dumping the entire compiler output.

OpenMPI uses `--with-pmix=external` and Ubuntu's `pmix.pc`, preserving both
PMIx include paths needed by bundled PRRTE. Passing the pmix2 directory
directly omits its internal header directory on Ubuntu. Configure output
is retained in `/tmp/openmpi-<version>/configure-output.log`, with a short
tail shown on failure. To run only the OpenMPI stage:

```bash
make software ANSIBLE_ARGS='--tags openmpi'
```

## Usage

```bash
make software
```

To check only GCC checkout, prerequisite downloads and configuration:

```bash
make software ANSIBLE_ARGS='--tags gcc-prepare'
```
