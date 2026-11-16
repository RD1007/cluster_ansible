# Apptainer namespace startup correction

On November 16, 2026, MLPerf job 143 failed on cxl05 before model execution.
The exact SIF reproduced the error with `/bin/true` as ddiaz66 through Slurm:
`Could not write info to setgroups: Permission denied`, followed by a user
namespace mapping failure. This did not indicate a model or two-GPU feasibility
problem.

The installed Apptainer is the native 1.4.5-1 package, non-setuid. Its actual
starter is `/usr/lib/x86_64-linux-gnu/apptainer/bin/starter`. User namespaces
were enabled (`kernel.unprivileged_userns_clone=1`, positive
`user.max_user_namespaces`), while AppArmor's global unprivileged-namespace
restriction was 1. There was no loaded profile for that starter.

The audit record at 09:31:09 UTC identifies that exact starter entering the
`unprivileged_userns` profile, followed by denial of `sys_admin`. The container
fixture log was read from the shared project as its owning user; observations
were from cxl05, not inferred from the NUC.

The fix follows the path-specific profile in
[Apptainer 1.4.5 INSTALL.md](https://github.com/apptainer/apptainer/blob/v1.4.5/INSTALL.md#apparmor-profile-ubuntu-2310),
adapted to Ubuntu's actual multiarch libexec directory. The Ansible task discovers
the starter through buildcfg, verifies root ownership and non-writable ancestors,
validates the profile, and loads only `/etc/apparmor.d/phoenix-apptainer-userns`.
It keeps the global restriction unchanged. No AppArmor service reload, Slurm
restart, setuid installation, SIF rebuild or model execution is involved.

```bash
ansible-playbook -i inventories/cn5000 playbooks/apptainer_userns.yml
```

The same correction is applied on cxl05, cxl07 and cxl09. The normal Apptainer
installation role also includes it for Ubuntu 26.04. The already enabled
AppArmor service loads the stored profile on boot; reboot recovery remains
untested during active cluster use.

Validation as ordinary ddiaz66 through source Slurm used the original image:
`/shared/home/ddiaz66/mlperf/offline-current-20261116-002/assets/pinned-training.sif`.
Job 145 ran `/bin/true`; job 146 repeated that with `--nv --cleanenv --contain
--no-home`; job 147 ran nvidia-smi and saw its one allocated GPU. Job 148 ran
contained `/bin/true` on both cxl07 and cxl09. All completed successfully. Missing
optional gocryptfs/fuse2fs informational messages did not prevent SIF execution.
These checks do not prove model correctness, memory fit or training throughput.

Do not disable AppArmor or globally set its namespace restriction to zero for
this issue. If rollback is required, remove only this profile from the kernel
with apparmor_parser's remove operation before removing its file. That would
restore the original startup restriction, so coordinate rollback with users.
