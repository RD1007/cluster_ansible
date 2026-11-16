# Brainard-6 monitoring and controller preparation

Update: the team is replacing packaged Slurm with a partner-owned source build
of Slurm 26.05. The historical 25.11 staging/migration commands below are no longer
an activation plan. Source ownership now blocks the old Slurm staging role and
package/configuration roles. NUC controller and accounting daemons must be aligned
with the new build before reconnecting compute nodes. Do not unmask old 25.11
services or combine its plugins with 26.05. Monitoring deployment is independent.

For source migration preparation and cutover gates, use
[the Slurm 26.05.6 migration plan](27-slurm-source-migration.md).

Brainard-6 (`gatech@10.0.0.1`) runs Ubuntu 26.04.1 Desktop. Monitoring uses
native systemd services and reads existing exporters on the three compute nodes.
The booth deployment leaves networking, firewall, SSH policy and Slurm unchanged.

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
for 30 seconds. Compute Tctl sensors currently export no hardware critical value,
so severe alerts use a provisional 90 C threshold there. This is an operational
escalation threshold, not a verified AMD shutdown/damage limit. A missing package
sensor alerts rather than showing a false zero.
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
ssh -N -L 3000:127.0.0.1:3000 -o HostKeyAlias=brainard-6.cc.gatech.edu gatech@10.0.0.1
```

Open `http://127.0.0.1:3000/d/phoenix-booth/phoenix-booth-live?kiosk&refresh=15s` in that computer's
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

Six dashboards cover the booth display, cluster overview, GPUs, Slurm, hosts/storage and the NUC.
The environment selector separates `cxl`, `nuc` and `phoenix-test`. Competition
GPU/Slurm queries explicitly select `cluster="cxl"`. Missing data displays
`NO DATA`; absence is never converted into zero utilization or healthy status.

The NUC self-monitors and scrapes the three real host/GPU exporters and team PDU.
The temporary host target is retired. Slurm/textfile health scraping remains
separate while the partner-owned source migration is underway. Storage-health
alerts that need those textfiles are not active just because their rules exist.
No fake production metrics are injected; failure conditions use offline fixtures.

Alerts cover unreachable targets, low disk space, missing mounts/services,
failed/stale/missing collectors, GPU count and unexpected Slurm capacity.
A sustained GPU-temperature warning uses a provisional 80 C threshold; review
against the actual GPU model/operating limits before competition. It is not a
hardware-failure diagnosis. Alerts do not drain nodes, requeue jobs or alter caps.
The NUC service alert checks only the four managed monitoring services, avoiding
false alarms from normal SSH socket activation.

Firing alerts appear in the overview and NUC dashboards. Alertmanager groups
notifications and inhibits secondary alerts when the same node's target is down.
Discord delivery is enabled with a private webhook; see routing below. An on-screen alert is visible only while
someone watches, and a failed NUC cannot reliably alert about its own failure.

NUC self-scraping/general rule evaluation is every 60 seconds. Hardware scrapes
and CPU/PDU rule evaluation use 15 seconds; GPU exporter collection itself is
about 30 seconds. Storage retention is bounded to 30 days
or 50 GB of retained blocks; WAL/head data and temporary work can exceed the block
limit, so monitor actual disk space. The booth dashboard refreshes every 15 seconds.
GPU watts exclude the rest of the rack; the competition PDU is the rack power source.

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

Login VM and AI assistant work remain deferred. Discord and PDU collection are
now deployed; Slurm integration remains partner-owned. No display-machine auto-login or startup policy has
been changed remotely.

## Discord notifications

The NUC inventory enables native Alertmanager Discord notifications. Keep the
webhook in ignored `local/nuc-secrets/discord-webhook` (mode 0600). It is installed
as `/etc/prometheus/discord-webhook`, root-owned and readable by the Prometheus
service group, with mode 0640. Do not put the URL in inventory, Git or chat.

To apply notification routing without reinstalling monitoring, changing scrape
targets or contacting compute nodes:

```bash
ansible-playbook -i inventories/nuc playbooks/nuc_discord.yml --ask-become-pass
```

Existing warning and critical alerts use Discord, with recovery notifications.
Normal grouping waits 30 seconds, updates a group after five minutes, and repeats
unresolved notifications every four hours. Alerts labeled `environment=test`
remain dashboard-only, so retired practice targets do not notify the team.
The explicitly named `DiscordDeliveryTest` is the sole test exception.

To intentionally send one test alert and its recovery (this posts to Discord):

```bash
ssh -o HostKeyAlias=brainard-6.cc.gatech.edu gatech@10.0.0.1 \
  python3 - < scripts/test-discord-alerts.py
```

The test checks Alertmanager's Discord notification counters and fails on a
reported delivery error. It uses the NUC's local API and never reads or displays
the webhook. Confirm the messages in the intended Discord channel as well.

Notifications survive NUC reboots through the enabled Alertmanager service.
They require NUC internet access. Only installed, loaded Prometheus rules can
notify: configuring Discord does not create a PDU collector, restore unavailable
cluster metrics, or apply power limits. The competition PDU remains the
requested authoritative source for total power; CPU/GPU and chassis measurements
must not be presented as equivalent to that meter.


## Live booth display and PDU alerts

Apply only the hardware monitoring update on the NUC:

```bash
make nuc-booth-monitoring ANSIBLE_ARGS='--ask-become-pass'
```

This installs SNMP Exporter 0.30.1-1 on the NUC only, binds it to loopback,
loads rules, reads the existing host/GPU exporters and provisions `phoenix-booth`.
It does not contact bigbang0, change compute software or touch Slurm. It preserves
unrelated scrape jobs and removes the retired temporary-host job. The full NUC
monitoring role also retains this configuration when reapplied.

The TV view emphasizes a large Team Power reading from the PDU, power state/history,
hottest CPU Tctl per node, CPU utilization averaged across each node's logical
CPUs over two minutes, and utilization/temperature for all 12 individual GPUs.
The booth display shows CPU and GPU temperatures in Celsius. CPU utilization
and temperature use tall vertical bars, with additional height for the GPU bars.
Per-node power bars read each BMC's `SYS_POWER` sensor through the local IPMI
device every 30 seconds. These are coarse BMC readings, with unverified wall-meter
calibration; the PDU remains authoritative for total power and competition alerts.
The three node readings are never added to PDU or GPU watts. Failed readings are
omitted and samples older than 90 seconds are hidden rather than displayed as zero.
Install this read-only collector separately from the dashboard:

```bash
ansible-playbook -i inventories/cn5000 playbooks/cxl_chassis_power.yml
```

To update only the dashboard without changing services or scrape configuration:

```bash
ansible-playbook -i inventories/nuc playbooks/nuc_booth_dashboard.yml
```

The layout uses the booth display's extra vertical space with tall graphs and
bars; the separate headroom card has been removed. Use the authenticated `booth`
Viewer account. On the NUC monitor, open localhost directly; remote browsers
use the SSH tunnel above. No public Grafana listener or anonymous
access is enabled. It is the organization's default home dashboard.

The team-only Geist IMD3 PDU is `140.221.169.160`, label Team10. Its real-power
OID is `1.3.6.1.4.1.21239.5.2.3.1.1.9.1`. Phase readings agree with the total;
they are not added to it again. Credentials remain private in ignored
`local/nuc-secrets/pdu-snmp.yml`, deployed as `/etc/prometheus/snmp-phoenix.yml`
with root:prometheus ownership and mode 0640. The collector only issues reads.

| Condition | Hold before firing | Discord behavior |
| --- | --- | --- |
| PDU power >= 9,000 W | No additional hold | Warning; repeat every 15 minutes |
| PDU power >= 9,500 W | No additional hold | Severe; repeat every 5 minutes; suppress lower power warning |
| PDU reading absent, scrape failed, or sample >= 45 seconds old | 30 seconds | Critical unknown-power alert |
| CPU >= warning threshold (85 C fallback) | 3 minutes | Warning |
| CPU >= critical threshold (90 C compute fallback) | 30 seconds | Critical; suppress warning for the same sensor |

PDU warning/severe and CPU critical notifications have zero initial grouping
wait; polling, evaluation and network delivery still add delay. Recovery messages
are enabled. This is alerting, not automatic load shedding or power enforcement.
CPU hardware critical thresholds take precedence where exported. The fallback
Tctl values are deliberately provisional and should be reviewed against BMC and
vendor guidance after load testing. No temperatures or power limits are altered.

A failed/stale PDU scrape removes the usable power reading: watts, headroom and
power status show `NO DATA`, never a fabricated zero or NORMAL state. The GPU and
CPU count indicators expose missing sensors. Existing live alerts also cover
unreachable targets, low disk space, GPU count and sustained GPU heat. Shared
mount/textfile and Slurm service rules require their separate collector integration.

Acceptance on November 16 verified ten healthy targets, six CPU sensors, twelve
GPU series, the phase sum, enabled boot services and loopback listeners. Offline
promtool tests covered 8,999/9,000/9,499/9,500/10,100 W, recovery, failed scrapes,
missing metrics and stale samples. CPU tests covered the severe fallback,
reported-threshold precedence, hold time and recovery. A browser using the booth
Viewer account rendered the live display and browser-only severe/missing-data
fixtures without errors; no synthetic power/temperature was inserted into the
server. The PDU was about 2.4 kW during acceptance. A repeated deployment made no
changes before the CPU severe-alert update.

Re-run the offline checks with the installed Prometheus version's `promtool`:

```bash
python tests/test_pdu_alerts.py /path/to/promtool
python tests/test_cpu_alerts.py /path/to/promtool
python tests/test_nuc_dashboards.py /path/to/promtool
```

Monitoring backups include the Grafana SQLite online backup, dashboard JSON,
Prometheus/Alertmanager/private SNMP configuration, and the SNMP exporter service
override. Treat these archives as credentials and keep them outside Git.
