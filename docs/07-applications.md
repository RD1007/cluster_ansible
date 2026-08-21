# 07 — Applications

`roles/benchmarks` (`playbooks/apps.yml`, `make bench BENCH=x`) and
`roles/newapp` (`make newapp NAME=x`) are two halves of the same idea:
`newapp` for the *unknown* mystery app (a blank, "edit freely" skeleton),
`benchmarks` for the *known* ones (real, pre-filled recipes).

They are not the same scaffold, though. `newapp` emits the full set — build
recipe, modulefile, sbatch template, Apptainer def. `benchmarks` emits a
container pull or a source clone plus an sbatch template (MLPerf has no
sbatch template yet), and **no modulefiles at all** — benchmark jobs
`module load` the toolchains from `roles/lmod` and friends instead.

## Vendor channel vs. source, per PLAN.md's rules-driven rationale

- **HPL, HPl-MxP, MLPerf Training** — Apptainer + NGC container images.
  The rules point at AMD/NVIDIA distribution channels for HPL-MxP
  specifically, and this repo follows that for all three rather than
  drawing an arbitrary line. All three container refs are currently `TBD`
  in `group_vars/all/versions.yml` — **not because nobody checked**:
  resolving an NGC tag needs an authenticated NGC account even to list
  tags for a public image (confirmed against the plain registry v2 API
  and an anonymous pull token; both came back 401). HPL also gets the
  existing `hpl/data/generate_hpl_dat_files.py` sweep generator, reused
  **verbatim** rather than reinvented.
- **WRF, MFC** — source, at a pinned commit (a real tag, `git
  ls-remote`-verified — WRF v4.8.0, MFC v5.6.1 — never a branch). Neither
  is actually built here: WRF's `./configure` is an interactive menu and
  MFC's real GPU/MPI-backend flags both need a human with the actual
  toolchain in front of them to choose correctly. MFC is supported by
  Spencer Bryngelson at Georgia Tech — home-team advantage worth using
  during competition week.

**None of this is built, run, or tuned in this repo** — PLAN.md's stated
limits are explicit about that. What exists is the scaffolding to start
from on day one, not a finished, benchmarked cluster.

## Pre-caching before travel

Only outbound connections to public sites are allowed at the venue, all
logged, over one shared, contended 1 GbE drop. `make cache-sources`
(`roles/cache_sources`) pre-downloads every tarball to `/apps/cache` and
writes the computed sha256 back into `group_vars/all/versions.yml` *before*
travel, so competition-week builds never depend on the venue network.

**Round-trip check**: run it twice. The second run should be a no-op — every
tarball entry with a `url` already has a `sha256`, so nothing re-downloads.
If the second run does something, that's a bug, not expected behavior.

## The mystery-app dry run

The mystery application and datasets land Monday evening of competition
week with no outside help — the team needs to have exercised "go from
nothing to a buildable skeleton" at least once before that clock starts.
That's what `make newapp NAME=demo` is for. Run it now, on the Pho
inventory, as the rehearsal.
