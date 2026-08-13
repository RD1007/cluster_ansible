# 09 — Troubleshooting

Failure modes this repo was specifically built to avoid, in case one shows
up anyway — each links to the role that owns the real fix.

## `munge -n | unmunge` fails, or slurmd can't authenticate to slurmctld

**Almost always a UID/GID mismatch** between nodes — the old runbook calls
this the single most common cause of silent munge failure. `roles/munge`
fixes the UID/GID from `.env` (`MUNGE_UID`/`MUNGE_GID`) *before* generating
or distributing the key, specifically so this can't happen by construction.
If it still does: confirm `MUNGE_UID`/`MUNGE_GID` are actually set (not
defaulted) and re-run `make slurm`.

## `gres.conf`'s `AutoDetect=nvml` finds nothing

Slurm's build auto-detects NVML *at build time* — if `nvidia_cuda` (Phase
5, `make gpu`) hadn't already run on `slurm_build_host` when `slurm_build`
ran, the resulting Slurm binaries have no NVML support at all, and no
amount of re-running `slurmd` fixes it. Confirm phase order: `make gpu`
before `make slurm`, always. See `04-slurm.md`.

## A node has a pending reboot and won't show it

Check `/var/run/scc26-reboot-required.txt` on that node directly — every
role that needs a reboot (SELinux disabled→enforcing, NVIDIA driver
install) appends a dated reason there. `make validate`/`make freeze` read
the same file; if they're not catching it, the marker path
(`reboot_required_marker`, `group_vars/all/site.yml`) may have drifted
from what a role is actually writing to.

## The GPU power cap didn't survive a reboot

It shouldn't be possible — `roles/power_management` applies the cap via a
systemd unit (`scc26-gpu-power-cap.service`), not a one-off `nvidia-smi
-pl`, specifically so it reapplies every boot after `nvidia-persistenced`.
If it's not: confirm that unit is enabled (`systemctl is-enabled
scc26-gpu-power-cap`) and re-run `make power`.

## A Slurm job on a non-GPU node fails immediately

Check whether it's failing in Prolog/Epilog — those run on *every* node
allocated to a job, not just GPU ones. Both scripts
(`roles/power_management`) guard with `command -v nvidia-smi || exit 0`;
if that guard is missing (a hand-edited copy, most likely, since these are
templated "do not edit by hand" files), that's the bug.

## `make check` fails on `ansible-lint`, not on anything you wrote

`ansible-lint`'s `var-naming[no-role-prefix]` rule doesn't know that
`roles/datadog_monitors/vars/monitors.yml`'s bare `monitors:` key is a
deliberate PLAN.md-specified name, not an accident — that one line carries
a `# noqa` for exactly this reason. If lint starts complaining about a
*different* bare variable name inside a role, that one probably isn't
intentional — prefix it with the role name instead of reaching for noqa.

## Something references a variable that "should" exist but doesn't render

Two Jinja gotchas hit repeatedly while building this repo, both confirmed
empirically rather than assumed:

- **`hostvars[other_host].ansible_<fact>` doesn't work** the way bare
  `ansible_<fact>` does for the *current* host — use
  `hostvars[other_host].ansible_facts.get('<fact>', <default>)` instead.
  See `roles/slurm_controller/templates/slurm.conf.j2`.
- **`omit` nested inside `combine()` doesn't strip a key** the way it does
  as a top-level module parameter — it leaves an unserializable sentinel.
  Use `dict | dict2items | rejectattr('key', 'equalto', '<key>') | items2dict`
  instead. See `roles/datadog_monitors/tasks/dashboards.yml`.

## Nothing here covers it

Check the specific role's `README.md` — most of them have a "Known limit"
section stating plainly what's unverified or hardware-dependent, rather
than implying more confidence than exists. If the gap is real and new,
it belongs there next.
