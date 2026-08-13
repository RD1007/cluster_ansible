# slurm_controller

`slurm.conf`, `cgroup.conf`, `gres.conf`, and `slurmctld` — head node only,
plus the `sacctmgr` provisioning that gives the scheduler half of CORE
something to show.

**`NodeName` lines are generated, not hand-typed**, looping over
`groups['compute']` and reading each node's specs via `hostvars`:

- CPU/memory: prefers the `slurm_node_spec` host_var (real numbers for Pho,
  carried over from `build-a-cluster/README.md`'s old slurm.conf) and
  falls back to that node's own gathered facts (`ansible_processor_*`,
  `ansible_memtotal_mb`) when it's absent — which is every scc26 node
  today, since no hardware exists yet to put real numbers in host_vars.
- `Gres=gpu:N` is added only for nodes with `has_gpu: true`.
- `Feature=cxl` is added only for nodes where `cxl_memory` (Phase 6) wrote
  `true` to its detection marker — read via a small fact-gathering pre-play
  in `playbooks/slurm.yml`, since that marker is a file on each node, not
  something visible through `hostvars` on its own.

This means the same template produces a correct `slurm.conf` for scc26
(homogeneous, everything from live facts) and Pho (heterogeneous, real
recorded specs) without a single hardcoded node line.

**Ordering dependency, enforced by `playbooks/slurm.yml`, not this role:**
`gres.conf`'s `AutoDetect=nvml` only works because `slurm_build` (which
ran earlier) built Slurm on a host where `nvidia_cuda` had already
installed NVML.

`Prolog=`/`Epilog=` point at the scripts `power_management` (Phase 5)
already deployed — this role is what actually wires them into
`slurm.conf`, closing the loop that role's README describes as pending.

## Usage

```bash
make slurm
sinfo                          # after a real run — every node idle, gres/gpu:4 where applicable
sacctmgr show assoc             # CORE demo: job scheduler management
```
