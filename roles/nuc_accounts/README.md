# Personal NUC accounts using existing shared homes

Enroll the six reviewed team members on brainard-6 only:

```bash
ansible-playbook -i inventories/nuc playbooks/nuc_accounts.yml --ask-become-pass
```

Use the NUC sudo password. The role uses the existing public account catalog in
`inventories/cxl/group_vars/all/users.yml`, with an explicit team allowlist. It
checks UID/GID conflicts and both live NFS mounts before modifying local records.

It creates matching primary groups, the `phoenix` project group (GID 20000), and
accounts with UIDs/GIDs 20001–20006. Homes point to the existing
`/shared/home/<username>` directories. No home is created, copied, moved or
recursively chowned; SSH keys are read from their existing shared homes.
Personal accounts get project membership and no sudo grants. Existing `gatech`
access and its authorized keys remain available; this does not revoke the shared
administrator access separately requested for the team.

The role checks home privacy, other-home denial, project permissions, public key
presence and effective sudo policy. It backs up the NUC's local account records
under root-only `/var/backups/nuc-personal-accounts-*`; do not restore these
records wholesale over unrelated later account changes.

Accepted runtime checks included actual SSH login as `rdillon9`, creation of
isolated home/project files by all six NUC users, reading those files through
their matching accounts on all four hosts, and cross-user project reads. All test
files were removed. Each teammate should confirm laptop login using their own
private key, for example `ssh mdong72@10.0.0.1`.

This role does not call the general accounts playbook, create Slurm associations,
run Slurm commands, modify PAM or SSH configuration, restart services, or change
accounts on the compute nodes. Source-build and scheduler cutover remain owned
by the partner. Evidence is in ignored `local/slurm-migration-audit/`.
