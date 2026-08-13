# 04 — Slurm

Five roles, applied in order by `playbooks/slurm.yml` (`make slurm`):
`munge` → `slurm_build` → `slurm_dbd` → `slurm_controller` → `slurm_compute`.
Each has its own `README.md` with the details; this doc is the ordering
story and the two cross-role dependencies that would otherwise bite
someone at 2am.

## Why the order matters

1. **`munge`** fixes the UID/GID from `.env` *before* anything else —
   the old runbook calls a UID/GID mismatch between nodes the single most
   common cause of silent munge authentication failure, so this removes
   that failure mode by construction rather than hoping everyone picks the
   same number.
2. **`slurm_build`** builds Slurm from source (RHEL9 has no package for
   it) on `slurm_build_host` — a `gpu`-group node when one exists, **not
   always `head`**. Slurm's build auto-detects NVML at build time, which
   is what makes `gres.conf`'s `AutoDetect=nvml` work later; NVML only
   exists on whichever host `nvidia_cuda` (Phase 5, `make gpu`) actually
   ran on. On scc26 that's every node including head, so it doesn't
   matter. On Pho, only `pho-gpu1` has a GPU, so the build happens there
   instead — see `group_vars/all/slurm.yml`'s `slurm_build_host`.
   **This is why `make gpu` has to run before `make slurm`** on a fresh
   node; nothing enforces that except playbook order.
3. **`slurm_dbd`** — MariaDB + slurmdbd, head only, reusing
   `build-a-cluster/files/slurm/innodb.cnf` verbatim.
4. **`slurm_controller`** — `slurm.conf`'s `NodeName` lines are
   *generated*, not hand-typed: real `slurm_node_spec` host_vars on Pho,
   live gathered facts as the fallback on scc26 (no hardware yet to put
   real numbers in host_vars there). `GresTypes=gpu`,
   `SelectType=select/cons_tres`, `TaskPlugin=task/cgroup,task/affinity`,
   `MpiDefault=pmix`, `PriorityType=priority/multifactor`, plus
   `sacctmgr`-provisioned QOS/accounts. Also wires
   `power_management`'s (Phase 5) Prolog/Epilog scripts and
   `cxl_memory`'s (Phase 6) `Feature=cxl` marker into the same file.
5. **`slurm_compute`** — configless `slurmd`, matching the old runbook's
   systemd drop-in exactly. Head is also a compute node (it runs `slurmd`
   too) but skips the redundant RPM install — it already got everything
   from `slurm_controller`.

## CORE: adding users, job scheduler management

`playbooks/adduser.yml` (`make adduser USER=x`) does account + home + keys
+ Slurm association end to end by reusing `roles/users_ssh` for one user
and adding the `sacctmgr` association here — see `roles/slurm_controller/README.md`'s
usage section and `roles/users_ssh/README.md`.

## Verifying it (once hardware exists)

```bash
sinfo                              # every node idle, gres/gpu:4 where applicable
sacctmgr show assoc                 # the scheduler half of CORE
```
