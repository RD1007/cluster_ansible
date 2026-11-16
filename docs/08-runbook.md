# 08 — Competition Runbook

This document preserves a historical deployment workflow. For the running
competition cluster, use [the source Slurm runbook](27-slurm-source-migration.md)
and [NUC monitoring](22-nuc-monitoring.md). Do not apply the package-based
installation or `make site` instructions below to the active cluster.

Hour-by-hour ops for competition week, built around the timeline in
`PLAN.md`. Every action here is a `make` target on purpose — once the
contest starts, only the six students may touch anything, so this has to
be runnable by a tired 20-year-old at 3am without reconstructing context.

## Sat 14 Nov, PM — Safety briefing, then building begins

```bash
make check                 # lint + syntax-check — confirm the repo itself is sane first
make ping                   # preflight — confirm .env and connectivity before touching anything
make site                   # full build: bootstrap -> security -> network -> gpu -> cxl -> slurm -> software -> monitoring
make validate                # confirm everything converged
make manifest                # booth-ready hardware/software list + provenance table
```

## Mon 16 Nov, AM — Benchmarking begins

Before the first benchmark runs:

```bash
make freeze     # refuses to pass while anything is unconverged or reboot-pending
```

**No hardware changes and no reboots after this point.** If `make freeze`
fails on a pending reboot, that reboot has to happen *now* — every role
that needs one already recorded why, in
`/var/run/scc26-reboot-required.txt` on the node in question (see
`05-gpu-and-power.md`).

```bash
make bench BENCH=hpl
make bench BENCH=hpl_mxp
```

## Mon 16 Nov, PM — Mystery application announced

```bash
make newapp NAME=<mystery-app-name>   # scaffold: build recipe, modulefile, sbatch, Apptainer def
```

From here it's manual: fill in the scaffolded `build.sh`, build, test,
submit. This is the dry run the team already rehearsed on Pho — see
`07-applications.md`.

## Between runs

```bash
make idle      # park the cluster in a low-power sleep state — legal; power-off/hibernate are not
```

## Anytime, for the booth / for judges

```bash
make booth              # bring up the booth-display dashboard, print its URL
make manifest             # regenerate the provenance table
make show-users           # CORE demo: list accounts
make security-report      # CORE demo: firewalld/AppArmor/sshd/auditd status
```

## If something's wrong

See `09-troubleshooting.md` before touching anything by hand — most of the
failure modes there have a one-line fix that doesn't need a reboot.
