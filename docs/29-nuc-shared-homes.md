# NUC shared homes — November 16, 2026

Subsequent update: projects and shared Slurm software also moved to the NUC.
See [current shared-storage recovery](30-nuc-shared-storage.md). The home-only
limitations below describe the initial stage of that migration.

cxl09 lost management connectivity after hardware changes. The operator approved
fresh temporary homes, with recovery of old files deferred until cxl09 returns.
No old home data was copied, deleted, or overwritten on cxl09.

The canonical `home_storage` object in `vars/competition-cluster.json` now defines:

- Backing directory: brainard-6 `/srv/phoenix/home`.
- Login path on every host: `/shared/home/<username>`.
- NUC mount: local bind from `/srv/phoenix/home` to `/shared/home`.
- Compute mount: `10.0.0.1:/srv/phoenix/home` using hard NFSv4.
- Export clients: `10.0.0.0/16`, with `rw,sync,root_squash,no_subtree_check`.
- Root directory mode: 0711. Individual homes: 0700 with existing numeric UID/GID.
- All six registered team public keys are installed in their new private homes.

The separate top-level `storage` value remains cxl09: `/projects` and `/utilities`
still live there. A working home does not restore those files, applications, or
shared Slurm executables. No Slurm service, configuration or running job was
changed for this migration. No machines were rebooted.

## Deployment and validation

```bash
ansible-playbook -i inventories/cn5000 playbooks/nuc_shared_homes.yml \
  --limit brainard-6,cxl05,cxl07 -e shared_homes_fresh=true
```

The playbook reuses `storage_nfs` for one independently managed share, without
changing apps links, projects or other export files. It validates the existing
account catalog before deployment, prepares the server before clients, preserves
existing files on repeat runs, and updates fstab and boot enablement. It adds only
the persistent private-interface TCP 2049 UFW allowance for the requested subnet.
Public-facing access, SSH restrictions, NAT and other UFW rules are retained.
The firewall compiler and its expectations now also include this allowance.

Completed on brainard-6, cxl05 and cxl07. Checks passed for all six identities:
private ownership/modes, readable SSH key files, temporary file creation/removal,
and denial of access to other personal homes. A single temporary file was written
on the NUC, modified on each compute node and reread on the NUC, proving shared
storage rather than three independent directories. A real rdillon9 SSH login to
the NUC reached the new home. Shared-module initialization has a bounded NFS
server availability check so offline project software cannot stall login shells. A second full deployment reported zero changes on
all three machines. Reboot recovery is configured but was not tested by reboot.

Private deployment evidence: `local/nic-change-review/home-migration.log`,
`home-validation.json`, and `home-idempotence.log`.

## Existing sessions and recovery

The old hard NFS mount was unreachable. The helper lazily detached **only** the
recognized old home mount, preserving existing open handles rather than killing
sessions or forcing writes. Existing sessions may retain their dead working
directory and should disconnect and reconnect. Recovery fstab copies and mount
metadata are under `/var/backups/phoenix-homes/<timestamp>/` on each changed host.
There is no automatic rollback that would return users to the unavailable server.

cxl09 was offline and has **not** been migrated as a home client. Once reachable,
rerun with the NUC included, for example `--limit brainard-6,cxl09`. This validates
and detaches its old local home bind, retains `/srv/cxl/home`, and mounts the NUC
share. Do not merely restart the old storage playbook to restore homes.

Recover old files into a separate staging location when cxl09 returns. Compare
and merge with users' new files; do not overwrite fresh homes or run rsync with
`--delete`. Preserve numeric ownership, privacy and all current authorized keys.
The NUC's new home data needs a backup destination; the offline cxl09 is not a
backup of changes made in these fresh homes.

Account onboarding now uses the NUC as the home backing server. It still requires
all relevant hosts and a working scheduler for its complete enrollment workflow.
Older account audit tasks that verify projects will still fail while projects
remain unavailable; that is separate from home availability.
