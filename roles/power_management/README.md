# power_management

Applies `gpu_power_cap` — derived once in `group_vars/all/power.yml` from
the budget, safety margin, PSU derate, platform reserve, and per-node
CPU/GPU counts (see that file for the formula) — and makes it survive
things that would otherwise silently undo it:

- **A systemd unit, not a one-off `nvidia-smi -pl`.** Hand-set caps do not
  survive a reboot; the unit named by `power_management_systemd_unit`
  reapplies the cap every boot, after `nvidia-persistenced`. `make power`
  re-runs this whenever the derived value changes.
- **cpupower governor** (`performance` by default), set now and persisted
  via `/etc/sysconfig/cpupower` so it survives a reboot too.
- **A Slurm prolog/epilog pair** that re-asserts the cap per job and logs
  start/end power — deployed here since it's fundamentally a power concern,
  but not wired into `slurm.conf` until `slurm_controller` (Phase 7) exists.
  Until then these scripts exist on disk and do nothing.
- **A BIOS/firmware report**, not an assumption. Only SMT
  (`Thread(s) per core`) is portably readable from inside the OS; cTDP/PPT,
  NUMA NPS, and SR-IOV need the Penguin Solutions BMC or AMD's `amd-smi`
  against real hardware and are reported as an explicit gap, not silently
  skipped — see `docs/10-bios-checklist.md`.

No-ops on any node without a GPU.

## Usage

```bash
make gpu       # nvidia_driver -> nvidia_cuda -> power_management
make power      # re-derive and re-apply just the cap (--tags power)
make validate    # (Phase 10) fails while reboot_required_marker is non-empty
```
