# slurm_build

Builds pmix and Slurm from source, matching the old runbook's exact
`rpmbuild --define '_with_pmix --with-pmix=...' -ta slurm-*.tar.bz2`
approach — RHEL9 has no Slurm package in base repos, and the versions
pinned in `group_vars/all/versions.yml` (never a moving target/branch)
need to be built, not just installed. Runs once, on `slurm_build_host`
only, then drops the resulting RPMs into `/apps/build/slurm-rpms` — a path
every node already has mounted via `storage_nfs` (Phase 3), so
`slurm_dbd`/`slurm_controller`/`slurm_compute` install directly from there
with no separate distribution step.

## Why `slurm_build_host` isn't always `head`

Slurm's build auto-detects NVML at build time — that's what lets
`gres.conf`'s `AutoDetect=nvml` (Phase `slurm_controller`) work later. NVML
only exists on whichever host `nvidia_cuda` (Phase 5) actually ran on,
which is any host with `has_gpu: true`. On scc26 that's every node,
including head, so it doesn't matter. On Pho, only `pho-gpu1` has a GPU —
building on `pho-storage1` (the head node) would silently produce a Slurm
build with no GPU detection. `group_vars/all/slurm.yml` resolves this once:
prefer a `gpu`-group host, fall back to `head` if there are none.

## Ordering dependency

This role assumes `nvidia_cuda` has already run on `slurm_build_host` —
enforced by `playbooks/site.yml`'s phase order (gpu before slurm), not by
this role itself. Running `make slurm` before `make gpu` on a fresh node
builds Slurm without NVML support.

## Usage

```bash
make slurm
```
