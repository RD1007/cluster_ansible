# storage_nfs

Exports and mounts whatever `nfs_export` resolves to (default `/nethome` on
scc26, `/export/scc26vip` on Pho — real value from
`build-a-cluster/README.md`) from the head node, matching the old runbook's
topology. Two subdirectories inside it are load-bearing:

- `<nfs_export>/apps` — symlinked to `/apps` on every node (server
  included). Shared software install path for every later role
  (`lmod`, `apptainer`, `nvidia_hpc_sdk`, `amd_toolchain`, `spack`, ...).
- `<nfs_export>/home` — where `users_ssh` points local accounts' home
  directories on scc26, so a user's files are visible from every node. Not
  used on Pho, where LDAP already provides shared homes.

Server-vs-client is decided by `inventory_hostname in groups['head']`, not a
`group_vars` flag — see the comment in `group_vars/head.yml` for why.

## Known limit

`storage_nfs_export_clients` defaults to `*` — real client hostnames/IPs
aren't known until scc26 hardware arrives. Tighten this before relying on
it for anything real; it is the one placeholder in this role that must not
survive to game day.

## Usage

```bash
make security      # storage_nfs runs as part of this (see playbooks/security.yml)
```
