# users_ssh

Replaces the manual `ssh-copy-id`/`ssh-keygen` steps in
`build-a-cluster/README.md` with the same hub-and-spoke topology, driven by
`users_ssh_users`. Three concerns:

1. **Local accounts** (`accounts.yml`) — skipped entirely when
   `users_ssh_ldap_managed` is true (Pho: accounts come from GT LDAP
   already). On scc26, creates a real account per entry with its home
   directory under the NFS export, so it's visible from every node.
2. **Key generation** (`keys.yml`) — on the head node only: one keypair for
   `root` and one per listed user, via `community.crypto.openssh_keypair`
   (idempotent — running this twice does not rotate the key).
3. **Distribution** (`distribute.yml`) — every node, including the head
   node itself, gets root's and every user's public key added to the
   matching `authorized_keys`. Nothing here sets up compute-to-compute SSH:
   Slurm launches remote job steps over its own protocol, not ssh, so
   hub-and-spoke from the head node is enough — matching what the old
   runbook actually needed it for (munge key `scp`, admin convenience).

## Usage

```bash
make security         # users_ssh runs as part of this (see playbooks/security.yml)
make adduser USER=x    # the supported way to add one more after initial setup
```
