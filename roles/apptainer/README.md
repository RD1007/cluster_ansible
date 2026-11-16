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
