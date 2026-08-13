# spack

Spack itself, plus the pre-staged long-tail scientific dependency set
PLAN.md names (NetCDF, HDF5, PnetCDF, FFTW, Boost, CMake) — the mystery app
lands Monday evening with no outside help, so these need to already be
there. Cloned at the pinned tag (`group_vars/all/versions.yml`'s
`sw.spack.commit`, a real tag — `v1.2.2` — not a branch), into the
NFS-shared `/apps/spack`, same build-once-on-head pattern as
`gcc_openmpi`/`slurm_build`.

Spack resolves the dependency graph between the pre-staged packages itself
(netcdf-fortran needs netcdf-c, etc.) — nothing here sequences that by
hand, which is the whole point of reaching for Spack instead of hand-rolled
build tasks for each one.

## Known limit

`spack install` for this whole set is genuinely slow (each package builds
from source, several are large) — not run for real this session.

## Usage

```bash
make software
spack find    # after a real run
```
