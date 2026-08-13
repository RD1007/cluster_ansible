# newapp

`make newapp NAME=x` — scaffolds a build recipe, modulefile, sbatch
template, and Apptainer def in one command. This is the mystery-app dry
run: the mystery application lands Monday evening of competition week with
no outside help, so the team needs to have exercised "go from nothing to a
buildable skeleton" at least once before that clock starts.

Everything scaffolded here is a **starting point the team edits**, not a
managed file — the templates say "edit freely" rather than "do not edit by
hand" on purpose, unlike every other template in this repo.

Generic and unopinionated on purpose: `roles/benchmarks` (Phase 10) is the
same underlying pattern (build recipe + modulefile + sbatch template) with
real, pre-filled recipes for the *known* apps (HPL, HPL-MxP, MLPerf, WRF,
MFC) instead of a blank skeleton.

## Usage

```bash
make newapp NAME=demo
```
