# Slurm source migration preparation

This role runs on localhost only and renders a private review bundle beneath
ignored `local/slurm-source-prepared/26.05.6`. It makes no remote connections,
installs no packages and manages no services. It is separate from the legacy
Ubuntu Slurm roles and leaves the partner's MPI and vendor stack intact.

The public catalog is `vars/slurm-source.yml`. Its topology and PMIx values now
reflect the completed, validated 26.05.6 migration. Rendering a bundle still
reports `live_changes_applied: false` because preparation itself deploys nothing.
The cutover gate stays false to prevent accidental activation through preparation.

The bundle includes public Slurm configuration candidates, a credential-free
accounting example, source-based systemd definitions, a compute-only PAM fragment,
the preserved PMIx hash setting and a later staging-only build script. The build
script defaults to printing its plan. Explicit stage mode is limited to non-root
execution on cxl09 and redirects every install through DESTDIR.

`playbooks/slurm_source_preflight.yml` separately checks NUC-local prerequisites
without traversing shared filesystems. It does not test whether a mounted NFS
server is responding and does not activate masked services.

Follow `docs/27-slurm-source-migration.md` for current operating commands,
completed acceptance evidence, backups and the deferred reboot test.
