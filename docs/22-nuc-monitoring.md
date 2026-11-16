# Brainard-6 monitoring and controller preparation

Update: the team is replacing packaged Slurm with a partner-owned source build
of Slurm 26.05. The historical 25.11 staging/migration commands below are no longer
an activation plan. Source ownership now blocks the old Slurm staging role and
package/configuration roles. NUC controller and accounting daemons must be aligned
with the new build before reconnecting compute nodes. Do not unmask old 25.11
services or combine its plugins with 26.05. Monitoring deployment is independent.

Brainard-6 (`gatech@brainard-6.cc.gatech.edu`) runs Ubuntu 26.04.1 Desktop.
The initial deployment uses native systemd services. It leaves the desktop,
networking, firewall and SSH policy unchanged. No competition nodes are contacted.
The NUC's public lab address is currently 130.207.113.43; competition addressing
is still to be agreed.

## CPU monitoring on the competition network

The NUC is reachable at 10.0.0.1; node host exporters at 10.0.0.5, .7 and .9 were
verified from it. The NUC inventory uses the new address with its existing SSH
host-key alias. The temporary host target is retired from the monitoring config;
its services were not uninstalled by this change.

For a narrow CPU/host-metric update, run only:

```bash
ansible-playbook -i inventories/nuc playbooks/nuc_cpu_monitoring.yml --ask-become-pass
```

This preserves existing Prometheus settings/notification routing, installs CPU
rules and three dashboard updates, and reloads Prometheus. Grafana provisions the
JSON automatically. No packages, firewall changes, collector installations or
Slurm commands are involved. The CPU-only scrape job retains standard `node_*`
metrics and excludes Slurm/other textfile metrics while that stack is being rebuilt.
A later full competition deployment supersedes this standalone host job to avoid
duplicate scraping.

CPU package/control temperatures are selected by sensor labels Tctl/Tdie/Package
id, so hot NVMe devices are not mistaken for CPUs. AMD readings are Tctl, not a
promise of physical die temperature. Sustained warnings use a provisional 85 C
when no hardware critical value is exported. The NUC reports 105 C critical,
so its warning is 95 C. Warning holds for 3 minutes; reported-critical alerts hold
for 1 minute. A missing package sensor alerts rather than showing a false zero.
These alerts do not alter clocks or power limits; review operating thresholds
against vendor guidance before treating them as an enforcement policy.

## Deploy from Ryan's laptop

Activate the existing Ansible environment, then run from this repository:

```bash
source "$HOME/.local/share/cluster-ansible/venv/bin/activate"
```

The NUC inventory explicitly uses `/usr/bin/sudo.ws`, matching the other Ubuntu
26 inventories. This avoids the sudo-rs prompt timeout with older controllers.

```bash
make nuc-monitoring ANSIBLE_ARGS='--limit brainard-6 --ask-become-pass'
make nuc-slurm-stage ANSIBLE_ARGS='--ask-become-pass'
```

Enter the NUC's sudo password locally. Do not put it in chat or Git. The hosts
have different passwords, so run password-prompted deployments separately. The
temporary node's exporter is already deployed and currently supports passwordless
sudo. To reapply it separately, use:

```bash
make nuc-monitoring ANSIBLE_ARGS='--limit mgt-pho-storage1'
```

If that node later requires a sudo password, add `--ask-become-pass` to its separate
command and enter that node's own password. Targets use the separate `inventories/nuc`
inventory; these commands do not require or source `.env.cxl`.

Versions are pinned: Prometheus 2.53.5+ds1-3, Alertmanager 0.28.1+ds-3,
Node Exporter 1.10.2-1, Grafana OSS 13.2.5 (SHA256-verified official package),
and staged Ubuntu Slurm 25.11.2-1ubuntu2. Package availability was checked against
the NUC's Ubuntu repositories. Slurm stage installs its database dependencies but
keeps slurmctld, slurmdbd, MariaDB and Munge stopped, disabled and masked.
It does not restore cluster credentials, migrate state or claim an active controller.

## Browser access and accounts

All NUC monitoring listeners are loopback-only. From the remote display computer:

```bash
ssh -N -L 3000:127.0.0.1:3000 gatech@brainard-6.cc.gatech.edu
```

Open `http://127.0.0.1:3000/d/phoenix-overview?kiosk&refresh=1m` in that computer's
browser. Use the `booth` Viewer account, not `admin`. The browser can be configured
to open this address at startup once the display computer is selected. No HDMI
connection to the NUC and no JetKVM session are needed for Grafana.

The first deployment creates random, persistent passwords in ignored controller
files `local/nuc-secrets/grafana-admin` and `local/nuc-secrets/grafana-viewer`.
The role suppresses secret task output. Read the appropriate file privately and
use a password manager. Keep these files for reapplication/recovery; changing
the admin bootstrap file does not reset an already initialized Grafana account.
Do not commit them. Anonymous access and self-registration are disabled.

Grafana uses the local Prometheus datasource; provisioning files and dashboard
JSON are the source of truth. Changes made only through the UI will not be
preserved. Prometheus and Alertmanager can be inspected using separate SSH
forwards for 9090 and 9093. No web ports are opened to the campus/public network.
A future private-LAN or HTTPS reverse-proxy endpoint requires an explicit access
plan; do not bind Grafana publicly merely to eliminate the tunnel.

## Dashboards and alerts

Five dashboards cover cluster overview, GPUs, Slurm, hosts/storage and the NUC.
The environment selector separates `cxl`, `nuc` and `phoenix-test`. Competition
GPU/Slurm queries explicitly select `cluster="cxl"`. Missing data displays
`NO DATA`; absence is never converted into zero utilization or healthy status.

The NUC self-monitors and scrapes the temporary host now. Competition targets
are disabled until the cluster returns. GPU, shared-storage and Slurm panels
will correctly have no data in the meantime. No fake production metrics are
injected. Tests of failure conditions use promtool fixtures offline.

Alerts cover unreachable targets, low disk space, missing mounts/services,
failed/stale/missing collectors, GPU count and unexpected Slurm capacity.
A sustained GPU-temperature warning uses a provisional 80 C threshold; review
against the actual GPU model/operating limits before competition. It is not a
hardware-failure diagnosis. Alerts do not drain nodes, requeue jobs or alter caps.
The NUC service alert checks only the four managed monitoring services, avoiding
false alarms from normal SSH socket activation.

Firing alerts appear in the overview and NUC dashboards. Alertmanager groups
notifications and inhibits secondary alerts when the same node's target is down.
The receiver currently sends no external messages. Discord is a later phase;
store any future webhook privately. An on-screen alert is visible only while
someone watches, and a failed NUC cannot reliably alert about its own failure.

Scraping/evaluation is every 60 seconds. Storage retention is bounded to 30 days
or 50 GB of retained blocks; WAL/head data and temporary work can exceed the block
limit, so monitor actual disk space. Grafana refreshes every minute. GPU watts
exclude the rest of the rack. No wall-power compliance claim is made without
PDU collection; its model, credentials and measurement scope remain pending.

## Temporary test node

`mgt-pho-storage1` is the inventory alias for the host that currently reports
`pho-storage1`, accessed as `ryan@130.207.113.186`. It is not a competition node.
Only Node Exporter was installed, with a firewall allowance from NUC address
130.207.113.43/32 to TCP 9100. Existing Slurm, user data and other services were
left intact. Live HTTP collection from the NUC was verified.

Before competition, set `nuc_monitoring_test_targets: []` in the NUC inventory,
reapply monitoring to remove the target, then run:

```bash
make nuc-test-cleanup ANSIBLE_ARGS='--ask-become-pass'
```

This removes only the test exporter's package and that specific firewall rule.
It does not decommission or erase the server. Remove the test inventory host
once cleanup is verified. Do not replace test labels with competition labels.

## Validation and backup

Deployment checks Grafana health and all five provisioned dashboards, confirms
the booth account is a Viewer, waits for each configured scrape target, requires
actual test-host CPU metrics and checks loopback-only listeners. Services start
at boot. A real NUC reboot/recovery test still requires coordination with users.

On a controller with matching promtool available:

```bash
promtool check rules monitoring/prometheus/phoenix-alerts.yml
promtool test rules monitoring/prometheus/tests/phoenix-alerts.test.yml
python3 tests/test_nuc_dashboards.py promtool
```

After installation, capture monitoring state using:

```bash
ansible-playbook -i inventories/nuc playbooks/nuc_backup.yml --ask-become-pass
```

It takes a consistent SQLite backup via SQLite's online backup API and captures
Grafana configuration, datasource/dashboard provisioning, alert rules and systemd
overrides. The archive lands under ignored `local/nuc-backups/TIMESTAMP/`, directory
mode 0700 and file mode 0600. It contains credentials in plaintext: encrypt it
with the existing recovery passphrase before copying off-device. It does not
back up Prometheus time series or Slurm accounting. Archive database location
includes its temporary source path; restore the contained `grafana.db` explicitly
to `/var/lib/grafana/grafana.db`, with Grafana stopped and ownership `grafana:grafana`.
Reapply Ansible for services/dashboards, preserve the secret files, restore the
SQLite database if retaining accounts/settings, then rerun validation. Test a
restore before depending on this backup. Do not blindly untar over the host.

## Approved reboot acceptance test

After a backup and with no active work on the NUC, run:

```bash
ansible-playbook -i inventories/nuc playbooks/nuc_reboot_test.yml --ask-become-pass
```

This really reboots brainard-6 and disconnects the Grafana SSH tunnel. Reopen the
browser tunnel afterward. The playbook requires the staged Slurm services to be
masked, checks health before reboot, requires a changed boot ID and recovered SSH,
then checks automatic monitoring startup, actual scrape health, five dashboards,
local-only listeners and continued Slurm masking. It does not reboot the test node
or any competition node. A maintenance test is not proof against future disk,
network or power failure.

## Slurm migration in Chicago

The source build is unnecessary for the current version: matching Ubuntu
packages exist. Controller/accounting services remain staged and masked until
this coordinated procedure can be performed with cluster access:

1. Establish NUC private addressing, routing, DNS/hosts and restricted firewall
   access. Confirm time synchronization and enroll the NUC's own SSH identity.
2. Quiesce scheduling with the team, finish/checkpoint jobs and take a fresh
   encrypted cxl09 snapshot plus consistent accounting dump. The shipping snapshot
   is a fallback; prefer a fresh capture after reconnecting.
3. Stop the old slurmctld/slurmdbd before enabling the replacement. Preserve a
   rollback copy of controller state and database; do not run competing primaries.
4. Preserve the existing `cxl` cluster identity, Slurm/Munge UID/GID, MUNGE key,
   accounting database and accounts/QOS. Restore data into matching versions.
5. Update controller/accounting host references and configless node endpoints to
   the NUC. Keep NFS home/project/software exports on cxl09. Do not simply change
   the old `head` group: existing roles also use it for storage, keys and software.
   This requires separate controller/accounting/storage service placement.
6. Move Slurm textfile collection and control-plane service checks from cxl09 to
   the NUC, and adapt the Prometheus target labels/SlurmMetricsMissing alert.
   The current monitor still expects pre-migration Slurm metrics from cxl09.
7. Unmask/activate MariaDB, Munge, slurmdbd and slurmctld in dependency order after
   configuration/restore, then restart/repoint compute daemons one node at a time.
8. Verify 3 nodes, 448 CPUs, 12 GPUs, per-user submission, accounting and device
   isolation. Test short CPU/GPU jobs only in the approved maintenance window.
9. If cutover fails, stop the NUC controller/accounting before restoring old
   endpoints and starting the untouched cxl09 control plane. Avoid a Slurm version
   upgrade during migration so database/state rollback remains straightforward.

This release stages software and documents cutover; it does not implement or
exercise a fully automated live controller migration without the cluster.

## Optional DCGM and deferred features

`playbooks/dcgm_trial.yml` is disabled by default and refuses multiple nodes even
with serial execution. Future explicit trial, after reviewing repository candidate
and package dependencies:

```bash
ansible-playbook -i inventories/cxl playbooks/dcgm_trial.yml --limit cxl05 \
  -e dcgm_optional_enabled=true --ask-become-pass
```

The trial role requires the existing four Blackwell GPUs, simulates installation,
rejects existing-package upgrades/removals and driver changes, and installs the
pinned CUDA-13 DCGM package with no recommendations or automatic service start.
It leaves DCGM inactive. Host-engine discovery, GPU-specific feature support,
loopback listener checks and any exporter adoption still require an approved
hardware validation window. It runs no diagnostics or profiling, changes no caps,
and does not replace the working NVML exporter. The package candidate may need
review against the nodes' configured repository; do not guess dependency fixes.

Login VM, AI assistant, Discord delivery, PDU integration and competition-network
activation are deferred. No display-machine auto-login or startup policy has
been changed remotely.
