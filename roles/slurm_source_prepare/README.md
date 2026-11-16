# Slurm source migration preparation

This role runs on localhost only and renders a private review bundle beneath
ignored `local/slurm-source-prepared/26.05.6`. It makes no remote connections,
installs no packages and manages no services. It is separate from the legacy
Ubuntu Slurm roles and leaves the partner's MPI and vendor stack intact.

The public catalog is `vars/slurm-source.yml`. Topology/resource values are
candidates assembled from existing configuration and collected hardware data.
Do not treat them as validated output from the new `slurmd -C`. All activation
gates remain false. There is deliberately no live-install or activation mode.

The bundle includes public Slurm configuration candidates, a credential-free
accounting example, source-based systemd definitions, a compute-only PAM fragment,
the preserved PMIx hash setting and a later staging-only build script. The build
script defaults to printing its plan. Explicit stage mode is limited to non-root
execution on cxl09 and redirects every install through DESTDIR.

`playbooks/slurm_source_preflight.yml` separately checks NUC-local prerequisites
without traversing shared filesystems. It does not test whether a mounted NFS
server is responding and does not activate masked services.

Follow `docs/27-slurm-source-migration.md` for the remaining build, backup,
configuration, maintenance-window and runtime-validation gates.
