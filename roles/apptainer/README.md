# apptainer

Installs from the official release RPM
(`group_vars/all/versions.yml`'s `sw.apptainer.url`) rather than assuming
EPEL9 carries a current package — confirmed the exact asset name exists on
GitHub before pinning it, rather than guessing.

This is what `newapp`-scaffolded builds and `benchmarks` (Phase 10) run
containers through — Apptainer + NGC images for HPL/HPL-MxP/MLPerf per
PLAN.md's rules-driven rationale (those come from vendor channels, not
source).

## Usage

```bash
make software
apptainer --version    # after a real run
```
