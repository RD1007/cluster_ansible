# benchmarks

Scaffolding for the five named benchmarks/applications — **not built, run,
or tuned here** (PLAN.md's stated limits). Two different treatments,
matching the rules-driven rationale in PLAN.md:

- **HPL, HPL-MxP, MLPerf Training — vendor channel, not source.** Pulled
  as Apptainer/NGC containers once their `group_vars/all/versions.yml`
  ref is resolved (all three are currently `TBD` — NGC needs an
  authenticated account even to list tags for a public image, confirmed
  by trying both the plain registry v2 API and an anonymous pull token
  and getting 401 from both). HPL also gets the existing
  `hpl/data/generate_hpl_dat_files.py` sweep generator copied in
  **verbatim**, reused rather than reinvented, and an sbatch template
  whose structure mirrors `hpl/examples/phoenix/hpl_example_phoenix.sbatch`
  from the old runbook.
- **WRF, MFC — source, pinned commit.** Cloned at the exact commit
  `group_vars/all/versions.yml` pins (real tags, `git ls-remote`-verified:
  WRF v4.8.0, MFC v5.6.1 — never a branch). The build script for each is a
  **documented skeleton, not a working build**: WRF's `./configure` is an
  interactive menu (compiler option, then nesting option) and MFC's real
  GPU/MPI-backend flags both need a human with the real toolchain in front
  of them to pick correctly — scripting a blind guess would be worse than
  leaving it manual. MFC is supported by Spencer Bryngelson at Georgia
  Tech — home advantage worth using during competition week.

## Usage

```bash
make bench BENCH=hpl
```
