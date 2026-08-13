# cxl_memory

Detection-driven, on purpose — Penguin MemoryAI specifics are proprietary
and unavailable, and no CXL hardware exists to test against yet (neither
scc26 nor Pho). Installs `ndctl`/`daxctl`/`cxl-cli`, checks `cxl list -M`
for any memory devices, and records the result to
`/etc/scc26-cxl-detected` (read by `slurm_controller` in Phase 7 to decide
whether to add `Feature=cxl` — a marker file, not a fact, since that role
runs in a separate `ansible-playbook` invocation later and can't see this
play's facts).

**No-ops cleanly without CXL hardware** — same pattern as `network_fabric`
on `fabric_mode: none`. `make cxl` on Pho must be a clean skip; that's the
only thing about this role that's actually been exercised this session.

If CXL memory devices are found:

1. Reconfigures any devdax devices to `system-ram` mode
   (`daxctl reconfigure-device -m system-ram`) and brings the resulting
   CPU-less NUMA node online.
2. Enables kernel memory tiering (`demotion_enabled`) if the running
   kernel exposes it.
3. Reports whether weighted-interleave sysfs is present — does not set
   per-node weights, since the actual node ids need real hardware to know.

## Known limits

- **Every command in `devdax.yml`/`tiering.yml` is written from general
  ndctl/daxctl/kernel-tiering knowledge, not verified against real Penguin
  MemoryAI hardware.** Exact flags (`daxctl reconfigure-device -m
  system-ram`), sysfs paths, and behavior should be confirmed on first
  real run.
- **Weighted-interleave node weights are not set** — `node<N>` in
  `/sys/kernel/mm/mempolicy/weighted_interleave/` needs a real NUMA node
  id from `numactl -H` on the actual hardware.
- **`Feature=cxl` in `slurm.conf` is Phase 7's job**, not this role's — it
  only produces the marker file Phase 7 reads.

## Usage

```bash
make cxl
```
