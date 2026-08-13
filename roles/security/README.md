# security

Everything the old runbook did the opposite of. `build-a-cluster/README.md`
says `systemctl disable --now firewalld` on every node — CORE grades
security, so this role keeps firewalld **enabled** instead, plus four more
concerns most from-scratch cluster builds skip under time pressure:

1. **firewalld** — enabled, default zone `public`, with only `ssh`/`nfs`
   plus the three Slurm daemon ports (6817/6818/6819) open. The two
   ConnectX-7 interfaces per node go in the `trusted` zone (no-op on Pho,
   which has no fabric). munge itself opens no port — `munged` talks over a
   local UNIX socket per node; only the credential it produces crosses the
   network, inside the Slurm ports above.
2. **SELinux** — targeted policy, enforcing, plus the `use_nfs_home_dirs`
   boolean the old README already identifies as required. If a node comes
   up with SELinux disabled, enabling it needs a reboot — the module reports
   that and this role records it to `reboot_required_marker`.
3. **sshd** — a drop-in under `sshd_config.d/`, not an edit to the monolithic
   config: no root login, no password auth (keys only), a 2x5-minute idle
   timeout.
4. **sudoers** — a `visudo`-validated drop-in granting the admin group
   (`wheel`) passwordless sudo, replacing six students' worth of ad hoc
   `sudo su -` habits with one reviewable file.
5. **auditd** — installed, enabled, and watching the files a judge would
   ask about first: `/etc/passwd`, `/etc/shadow`, `/etc/sudoers*`,
   `/etc/ssh/sshd_config*`.

## Usage

```bash
make security          # this role (+ storage_nfs, users_ssh — see playbooks/security.yml)
make security-report    # CORE demo: dump firewalld/SELinux/sshd/auditd status
```

## Why this order in `playbooks/security.yml`

The playbook runs `security` → `storage_nfs` → `users_ssh`, not the
`security + users_ssh + storage_nfs` order PLAN.md lists prose-wise: local
accounts (scc26 has no LDAP) get a home directory under the NFS export
(`nfs_export`, via `storage_nfs`), so the export has to be mounted before an
account can be created into it.
