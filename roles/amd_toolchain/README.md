# amd_toolchain

AOCC (AMD Optimizing C/C++/Fortran Compiler) and AOCL (AMD Optimizing CPU
Libraries) — AMD's own toolchain, tuned for the EPYC 9335 CPUs in every
scc26 node. Each half is independent and no-ops on its own while its
`group_vars/all/versions.yml` entry is still `TBD`.

## Known limit

**Both are `TBD` — the only two entries in `versions.yml` that stayed that
way while everything else (gcc, spack, apptainer) got resolved to a real
version.** Unlike those, AOCC/AOCL are direct downloads from AMD's
developer portal with no public git repo or release API to check a version
against — there's nothing to resolve without a browser and AMD's own site.
Fill in `sw.aocc`/`sw.aocl`'s `url` (and `version`) from
<https://www.amd.com/en/developer/aocc.html> and
<https://www.amd.com/en/developer/aocl.html> before this role does
anything.

The install logic itself (download, extract with `--strip-components=1`
into `/apps/aocc-<version>` / `/apps/aocl-<version>`) assumes a plain
tarball — AMD's actual packaging (tarball vs. self-extracting installer)
isn't confirmed.

## Usage

```bash
make software
```
