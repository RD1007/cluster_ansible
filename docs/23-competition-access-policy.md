# Planned competition access, accounts, firewall and power monitoring

These are configuration edits for later deployment. No node, NUC, account,
firewall, power limit or Slurm service was changed while implementing them.
Nothing imports these policy playbooks into `site.yml` or the existing NUC build.
All deployment gates are false by default. Brainard-6 itself is the login node,
monitoring host and planned controller. There is no login VM. The login and NUC
inventory groups both contain brainard-6, and ordinary shared-home accounts are
created on that host as well as the compute nodes.

## Intended identities and separation

`gatech` remains the existing administrator. Personal team accounts and additional
users have no sudo or administrator bypass. The NUC admits gatech and managed `cluster-login` members over SSH.
Ordinary users log directly into brainard-6, submit jobs there, and SSH into allocated
compute nodes. Only gatech has sudo and the administrative bypass. Admin/BMC access
must be restricted from ordinary login processes despite sharing the host.
PAM adoption is enabled only on compute-node SSH, including cxl09 after controller
migration. The NUC login node is not subject to adoption. The dedicated `cluster-admins`
group contains only gatech; it is distinct from the team `phoenix` project group.

Team identities/UIDs/public keys were retained in `inventories/competition`.
Legacy `inventories/cxl` users now have `admin: false` so a later legacy account
run will not re-grant sudo. That alone does not revoke existing live membership:
legacy accounts use append mode. The new OS-account role sets exact supplementary
groups and audits effective sudo permissions. Individual/unmanaged sudoers grants
cause an error for review rather than blindly deleting unknown policy files.
Existing group privileges other than the explicitly allowed team/software groups
are removed from managed personal accounts by the new role. Review these group
changes before applying, especially any application-specific device groups.

The NUC and BMC remain administratively distinct from the ordinary users. BMC
credentials use the BMC's own read-only monitoring identity, not necessarily the
Linux gatech name. No BMC user is created by these playbooks.

## Preparing a new user

Run from this repository using Python with PyYAML (the Ansible environment has it):

```bash
python3 scripts/enroll-user.py
```

It asks for username, public-key file and limits, displays the proposed entry and
asks whether to save it. It writes a unique public registry entry under
`accounts/competition/`. No host is contacted in this mode.
Use `--write` to save without the interactive save question when supplying other
inputs explicitly. Never provide a private key or account password.

Numeric IDs are reserved starting at 30000; both configured UIDs and GIDs are
considered, reservations are locked locally, and reruns preserve the user's
existing identity. This is not a distributed ID allocator across independent Git
clones: coordinate concurrent enrollment and pull teammates' registry entries.
Before any OS-account mutation, all target hosts check name/UID/GID conflicts.
A remote conflict aborts the entire run rather than renumbering existing data.
Pick a reviewed unused identity before retrying; the offline candidate is not
assumed to be globally available.

Limits include per-job and aggregate CPU/memory/GPU limits, running/submitted jobs,
wall minutes and allowed partitions. The interactive suggestions are 1 CPU,
2048 MB, no GPU, one running job, three submitted jobs and 30 minutes; they are
finite editable suggestions, not hardware-derived performance recommendations.
Team accounts explicitly use `unlimited: true`: no per-user CPU, memory, GPU,
runtime or job-count caps. New additional users must supply finite limits and
cannot select unlimited. Partition, parent-account, cluster-wide and physical
resource constraints still apply.

Later, after filling addresses and mounting homes, use the explicit `--apply-os`
option to invoke OS-account enrollment for that user with an interactive sudo
prompt. It does not invoke sacctmgr, start Slurm or submit a job. The SSH/sudo
identity for deployment is gatech. Review the saved entry first.

The OS-account role requires the home filesystem mounted on every account host,
creates the private home and authorized_keys only on cxl09, and uses the same UID
and primary GID everywhere. Homes are 0700. The shared home parent is 0711, allowing
access to one's own home without listing everybody's names. Ordinary users cannot
modify their passwd entry to become a different identity.

Private homes are on the same storage filesystem; they are not separate disks or
separate NFS servers. Ordinary NFS UID-based permissions assume trusted client
administrators; root on a client is not an untrusted-user security boundary.

## Shared projects and software

Team project entry points and `/projects/apps` are root-owned, group phoenix,
2770. The access policy removes unmanaged named entry-point ACLs before adding the
explicit software-group exceptions. This is deliberate policy replacement at those
entry directories, not recursive permission rewriting of all project data.

Additional users receive no phoenix membership and no team-software access.
Approved applications can be mapped to `software-*` groups with GIDs 24000–29999
and a path below `/projects/apps`. The user entry can request only configured
software groups. Application groups can traverse the apps root without listing it
and read/execute the specific approved application tree. This grants application
access, not team project data. Audit symlinks and dependencies in any approved
software tree before exposing it; no broad group such as sudo/docker/disk is an
acceptable software grant.

## Source-built Slurm ownership update

Slurm 26.05 is being built by the teammate. CXL, NUC and competition inventories
mark `slurm_installation_owner: partner-source`. The old scheduler build and NUC
staging roles refuse to install packages or manage that control plane. Exact patch,
prefix, config/plugin paths and units are still needed for integration; none are
guessed. In particular, compute PAM must use the matching source-built adoption
module at `cluster_access_pam_module_path`, never Ubuntu's 25.11 adoption package.
Preserve NVML, PMIx, cgroup and database plugin support in the appropriate build.
Align controller/accounting to 26.05 before using the new compute daemons. Upgrading
an accounting database/state format requires a fresh backup and revised rollback
plan; the prior same-version migration procedure is historical, not sufficient.
No source build, package removal, service start or scheduler command was run here.

## Future inventory and deployment order

The competition inventory separates `nuc`, `controller`, `login`, `compute`,
`storage` and `account_hosts`. cxl09 remains storage; changing controller placement
does not imply moving NFS. Placeholder addresses must be replaced with the plan
supplied by the networking owner. Do not use this inventory to contact the old
lab network by guessing addresses.

The eventual sequence is:

1. Verify gatech key-based SSH, sudo and
   console recovery on every target. Back up account, SSH, PAM, firewall and storage
   configuration. Keep existing administrative sessions open during access changes.
2. Fill the four nonoverlapping IPv4 subnets and explicit service endpoint addresses.
   The admin network and user network may require routed exceptions for Slurm.
3. Apply `cluster_storage.yml` with `cluster_storage_apply=true`: it reuses existing
   cxl09 home/project directories, exports to exact compute/login addresses, mounts
   NFSv4 on those clients and bind-mounts the same paths on the server. It never
   partitions/formats disks. It preserves the new private-root/software modes on
   reruns. Mount private user homes on the NUC itself; there is no separate VM.
4. Apply `cluster_accounts.yml` with `cluster_access_apply=true`. Without an enrollment
   name it manages all team and additional accounts, removes personal privileged
   groups and preserves gatech. With `cluster_enroll_name=NAME`, it manages only that
   user's OS identity. This playbook contains no Slurm role or accounting command.
5. Migrate the controller/accounting separately using the earlier NUC runbook.
6. Apply `cluster_access.yml` only after setting `cluster_access_controller_migrated=true`
   when including compute nodes. Before mutation it verifies the gate; compute PAM
   further verifies live cgroup/containment prerequisites. It does not start/unmask
   Slurm. Validate admin login and ordinary-user denial/adoption in a quiet window.
7. After the scheduler is intentionally active, separately invoke
   `cluster_user_limits.yml` with both `cluster_slurm_apply=true` and
   `cluster_access_controller_migrated=true`. There is no combined OS/Slurm shortcut.
   It queries/applies accounting through sacctmgr only; it never starts daemons.
8. Firewall and monitoring activation are independent operations described below.

The accounting helper validates every selected user before its first RPC. Each
user has a dedicated QOS. Team QOS settings explicitly remove per-user resource,
runtime and job-count caps; additional-user QOS settings impose their configured
per-job and aggregate limits across partitions; associations are created only for allowed partitions. Additional users
use `guests`, team members `phoenix`. It assigns only the dedicated QOS and removes
Slurm administrative level from managed ordinary users. Unexpected old associations
in the cluster abort enrollment for explicit cleanup: leaving an alternate account
could bypass the intended limits. Existing partition/account limits can further
restrict a user's settings. Verify effective behavior with small jobs when the
cluster is available. Do not treat static validation as a live enforcement test.

## UFW service policy

UFW is the future CXL/competition firewall. The partner owns live removal of the
old firewalld policy. Both inventories select `security_firewall_backend: ufw`, so
legacy security runs skip firewalld installation/rule creation and exporter runs
leave firewall rules to the dedicated UFW policy. Health collection expects UFW,
not firewalld. Stop/disable firewalld as part of the operator's reviewed migration;
clearing rules alone does not prevent that service from starting again at boot.
No live firewall state was changed by these repository edits.

`cluster_firewall.yml` requires explicit `cluster_ufw_apply=true`, reviewed network
inputs, current operator address within the allowed admin sources, gatech access,
and `cluster_ufw_verified_admin_access=true`. It refuses active firewalld and refuses
unowned preexisting UFW user rules. Back up and coordinate the existing firewalld
migration separately; it is never automatically disabled.

The compiler rejects missing/overlapping IPv4 networks and missing DNS/NTP endpoints.
Defaults deny incoming, outgoing and forwarded connections. Core allowances include:

- SSH from approved admin sources; user SSH into the NUC login host from approved user sources.
- Login-node SSH to compute nodes and approved external destinations; no blanket external
  SSH allowance unless an operator explicitly supplies a corresponding destination.
- Slurm controller 6817, accounting 6819, compute daemon 6818 and reverse srun TCP
  60001–61000 according to the host's role. This is not an MPI data-port range.
- NFSv4 TCP 2049 from compute/login clients to cxl09 only.
- NUC scraping of compute TCP 9100/9835; only the NUC reaches those exporters.
- NUC monitoring access to configured BMCs on UDP 623 and HTTPS 443. These host-level
  allowances alone do not distinguish monitoring services from ordinary users.
- Explicit DNS/NTP endpoints. NUC outbound HTTPS supports Discord/downloads; ordinary
  login-process egress needs separate UID-aware enforcement if SSH-only is required.
- Dynamic application traffic among exact trusted compute peers, plus approved
  isolated OPA subnet traffic. Do not grant the whole user subnet compute-peer trust.

The policy compiler does not assign NIC addresses, configure IPoIB, create VLANs,
bridges, routes or NAT. The subnet owner must supply that topology. NUC
forwarding remains denied until explicit routed rules are reviewed if it acts as a
gateway. With shared login/controller services, host-wide outbound port allowances
cannot implement different policies per Linux user. `cluster_ufw_login_on_nuc` is
true and `cluster_ufw_shared_login_egress_reviewed` remains false, blocking deployment
until UID-aware rules or an agreed alternative egress policy are reviewed. That flag
is an acknowledgment gate, not an implementation of per-user filtering. Similarly,
protect controller/monitoring CPU and memory from login workloads through separately
reviewed login-session limits; these differ from unlimited team Slurm job quotas. IPv6 also needs reviewed reachability;
this initial compiler is deliberately IPv4-only and grants no equivalent IPv6 paths.

Existing unrelated UFW allowances are not silently discarded. Known rules from
`/etc/ufw/phoenix-rules.json` are reconciled; new admin allowances are added before
obsolete owned rules are removed. A root-only pre-policy archive is retained and a
fresh SSH connection is tested after activation. There is no automatic lockout
rollback timer: console recovery must be available. Restore the saved `/etc/ufw`
configuration and prior manager state from console if connection testing fails.
Never run both firewall managers concurrently or assume an old established SSH
connection proves a fresh login works.

## Authoritative competition PDU

The team confirmed that the competition PDU serves only Team Phoenix and is the
organizers' authoritative measurement for the 10,000 W limit. Its SNMPv2c endpoint
and community are stored privately under ignored `local/nuc-secrets/pdu-snmp.yml`.
PDU collection is planned but not deployed: model, total active-power OID, units,
scaling and refresh interval must first be verified through read-only discovery.
Use the correct inlet/phase aggregate without summing it again with outlet totals.

Official-limit dashboards and alerts must use the verified PDU active-power total.
GPU/BMC totals are diagnostic only and must not be added to that reading. Missing
or stale PDU data means official power is unknown, not safe or zero. Alert margins
below 10,000 W must be agreed before activation; notifications do not enforce a cap.
Polling/evaluation latency must be measured before relying on near-limit alerts.
No PDU network cable changes, control commands or live deployments are authorized
by recording these details. Collection remains read-only.

## BMC power and Discord

`bmc_power` is disabled until three verified BMC targets, private credential-file
paths and warning/critical aggregate-watt thresholds are supplied. Run only on the
NUC with explicit `bmc_power_enabled=true`. It invokes `ipmitool ... -L USER -f FILE
 dcmi power reading` with bounded timeouts, never power-control commands. The BMC
must support DCMI and permit read-only access at that privilege level; otherwise
sensors remain unavailable pending vendor-specific support. Do not use admin BMC
credentials merely to bypass a missing read-only permission check.

A systemd timer writes atomic Node Exporter textfiles. Failed sensors emit failure
status and omit watts. A record for aggregate chassis watts exists only when all
three fresh readings are present and successful. The dashboard calls this chassis
power, excluding switch/rack-fan/NUC consumption and any other equipment outside the
sensor boundary. Validate whether the BMC reports AC input, DC output or another
boundary before choosing thresholds. No guessed 10 kW compliance margin is built in.

Enablement must persist in inventory when reapplying NUC monitoring, which preserves
its BMC rule-file reference and textfile collector when enabled. Polling defaults to
30 seconds; scraping/evaluation is still 60 seconds. Alerts are not a fast power
limiter and change no GPU or CPU limits. The existing Slurm power policy remains
separate and must have one agreed owner, including the HPL prep caps.

Discord is off by default. Save a real webhook in ignored
`local/nuc-secrets/discord-webhook`, mode 0600; enable
`nuc_monitoring_discord_enabled` only when notification delivery is approved.
The role validates the URL locally with secret output suppressed and copies it to
`/etc/prometheus/discord-webhook` readable only by root/the Alertmanager account.
The receiver uses native `discord_configs`, including resolved notifications.
No webhook was created, copied or contacted while implementing these edits.
After later enablement, test a labeled alert and its recovery without changing
production thresholds. External delivery requires NUC internet access.

## Local validation and remaining runtime tests

Run `make check`, `python3 tests/test_competition_policy.py`, and
`make check-monitoring PROMTOOL=/path/to/promtool`. These do not deploy or query Slurm. Tests cover
identity reservation/reruns, finite CPU/GPU limits, network boundaries, required
admin reachability, failed BMC sensors and OS-only enrollment separation.

Runtime tests are intentionally outstanding: mounted-home identity/permission checks,
all effective sudoers grants, guest inability to reach BMC/other homes/team data,
PAM adoption and denial, actual per-user Slurm enforcement, firewall fresh-login
recovery, BMC sensor accuracy and Discord delivery. Do those only after the separate
network/account/controller review and deployment authorization.
