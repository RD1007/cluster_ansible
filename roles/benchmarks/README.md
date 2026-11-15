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
- **WRF — source, pinned commit.** Cloned at the exact commit
  `group_vars/all/versions.yml` pins (v4.8.0, `git ls-remote`-verified,
  never a branch). The build script is a documented skeleton: WRF's
  `./configure` is an interactive menu.
- **MFC — one SIF from the pinned commit** (v5.6.1). `sudo build.sh` runs
  `apptainer build` and the image holds both a CPU build and an OpenACC
  build. `mfc-run.sh` runs a case on CPU, on one GPU node, or across nodes
  with different GPU counts. Each rank is `srun` → `apptainer exec`.

## Usage

```bash
make bench BENCH=hpl
sudo /apps/benchmarks/mfc/build.sh
make bench BENCH=mfc
```
