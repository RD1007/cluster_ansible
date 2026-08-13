# datadog_gpu

Two things `datadog_agent`'s config alone doesn't cover: version
assertions and the optional DCGM exporter. No-ops on any node without a
GPU.

**Version assertions** — the ones native GPU Monitoring actually needs to
work at all, checked before anything installs, not discovered after:
`datadog_agent_version != '7.82.0'` (known kernel-panic bug), running
kernel ≥ `datadog_min_kernel_version` (RHEL 9 ships 5.14, satisfies this),
installed NVIDIA driver ≥ `datadog_min_driver_version` (the last one needs
`nvidia-smi`, so it's the one live check here — the others are config-time
checks against values already in `group_vars/all/datadog.yml`, not live
queries).

**DCGM exporter** (`datadog_gpu_backend: dcgm` or `both`, opt-in — native
is default) — runs via Apptainer (already installed, Phase 8) rather than
adding a second container runtime for a legacy path. Ships the custom
counters CSV Datadog recommends, deliberately omitting
`DCGM_FI_DEV_GPU_UTIL` (native monitoring already covers utilization).
**Does not** call `include_role: datadog.dd.agent` itself for the
Agent-side scrape config — that lives in `datadog_agent`'s own combine
chain, since a second `include_role` call would clobber the first one's
`datadog_checks` instead of merging with it.

## Known limit

The DCGM exporter's container ref (`group_vars/all/versions.yml`'s
`containers.dcgm_exporter`) is `TBD` — confirm the current NGC tag before
relying on this path. This is the legacy/opt-in backend; native GPU
Monitoring (the default) doesn't need it.

## Usage

```bash
make monitoring
```
