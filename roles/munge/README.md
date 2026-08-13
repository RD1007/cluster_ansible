# munge

Key generation and distribution, replacing the old runbook's manual
`create-munge-key` + `scp` + per-node `chown` steps: generated once on the
head node, read back via `slurp`, and pushed to every other node's
`authorized`-equivalent path (`munge.key`) via `hostvars` — the same
hub-and-spoke pattern `users_ssh` uses for SSH keys.

**Fixed UID/GID from `.env` (`MUNGE_UID`/`MUNGE_GID`), applied before
anything else runs.** The old runbook calls a UID/GID mismatch between
nodes the single most common cause of silent munge authentication failure
— fixing this first, on every node, removes that failure mode by
construction rather than relying on everyone remembering to pick the same
number.

Ends with a local round-trip (`munge -n | unmunge`) so a broken install
fails here, loudly, rather than surfacing later as a mysterious slurmd
authentication error.

## Usage

```bash
make slurm    # munge -> slurm_build -> slurm_dbd -> slurm_controller -> slurm_compute
```
