# gcc_openmpi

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

Both builds are genuinely slow (GCC especially — hours, not minutes) and
neither has been run for real; no hardware exists yet to build on.

## Usage

```bash
make software
```
