# slurm_compute

Configless `slurmd`, matching `build-a-cluster/README.md`'s systemd
drop-in exactly (`ExecStart=` cleared, then reset with
`--conf-server <head>` — the blank line first is required, not
decorative, to clear the packaged default before setting the override).

Installs only the compute subset (`slurm`, `slurm-perlapi`, `slurm-slurmd`)
— **except on the head node**, which already has every RPM from
`slurm_controller`'s install step. The head node is also a member of
`compute` (it runs `slurmd` too, doubling as a compute node per the old
runbook's pattern), so this role still configures and starts `slurmd`
there; it only skips the redundant install.

## Usage

```bash
make slurm
sinfo    # after a real run — every node idle with gres/gpu:4 where applicable
```
