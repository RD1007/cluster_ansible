# apptainer

Downloads the pinned upstream amd64 .deb release from versions.yml and
installs it with apt, including dependencies. A configured SHA256 is
verified; use make cache-sources to record missing hashes before freeze.
The optional setuid package is not installed.

Ubuntu 26.04 uses AppArmor restrictions on unprivileged user namespaces. The role
discovers the installed starter from `apptainer buildcfg`, verifies its ownership,
and loads a profile attached to that exact path. It follows the upstream
[Apptainer 1.4.5 installation guidance](https://github.com/apptainer/apptainer/blob/v1.4.5/INSTALL.md#apparmor-profile-ubuntu-2310).
The global namespace restriction is unchanged; AppArmor and Slurm are not restarted.

For an existing installation, apply only the profile correction:

```bash
ansible-playbook -i inventories/cn5000 playbooks/apptainer_userns.yml --limit cxl05
```

This path does not install or upgrade Apptainer, modify SIFs, enable setuid or
change Slurm configuration. The profile is retained under `/etc/apparmor.d` for
boot loading by the already enabled AppArmor service. The plain `unshare` command
does not receive this exception.

## Local builds with shared homes

NFS-backed writable sandboxes cannot reliably perform the ownership changes needed
by package managers under fakeroot. Install the local build workflow on reachable
compute nodes without reinstalling Apptainer or changing running jobs:

```bash
ansible-playbook -i inventories/cn5000 playbooks/apptainer_local_build.yml --limit cxl05,cxl07
```

New login sessions default `APPTAINER_TMPDIR` and `APPTAINER_CACHEDIR` to private
directories under `/var/tmp/apptainer/uid-<uid>/`. Existing shells can load them:

```bash
source /etc/profile.d/phoenix-apptainer-local.sh
```

Run from the directory containing any relative `%files` inputs, as your personal
user in a compute allocation. The helper keeps the caller's working directory:

```bash
apptainer-build-local Build_final.def "$HOME/WRF_final.sif"
```

This builds a fresh local sandbox, packages it into a local SIF, then publishes the
SIF to the requested destination as the ordinary user. It refuses existing output
paths, including concurrent files. The SIF is private (0600); grant project access
explicitly when required. No sudo, NFS export changes, or reboots are needed.

For an editable local sandbox without SIF publication:

```bash
apptainer-build-local --sandbox-only Build_final.def
```

The helper prints the sandbox's absolute path. Continue editing with
`apptainer shell --fakeroot --writable /printed/path/to/sandbox`.
Builds remain on that compute node, including after failures, so users can inspect
them. They are not shared or backed up. After publishing and checking the result,
remove only the printed `build-...` directory when it is no longer in use. Do not
delete another running build's directory. Local `/var/tmp` may also be cleaned by
site policy; retain important finished SIFs on shared storage.

Environment defaults do not redirect an explicit sandbox destination passed to
plain `apptainer build`; use the helper to keep the entire sandbox local. Existing
containers, user files, AppArmor settings, and Slurm settings are unchanged by this
playbook. cxl09 must receive it separately when it is available again.
