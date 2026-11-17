# Planned competition access, accounts, firewall and power monitoring

## Current team sudo policy — November 17, 2026

Ryan explicitly authorized all six team identities in `vars/team-identities.json`
to use passwordless sudo on the NUC and compute nodes. The canonical switch is
`access.team_sudo_enabled` in `vars/competition-cluster.json`. Apply it with
`playbooks/team_sudo.yml`; account maintenance also preserves this policy.
The role retains its historical `compute_sudo` name but now resolves the complete
approved policy per host and owns `/etc/sudoers.d/phoenix-personal-users`.
The earlier recognized compute-only file is replaced after the new file validates.
The old non-admin team separation discussed below is historical; additional guest
accounts are not granted sudo. Home modes and SSH/PAM rules are unchanged.
All six identities were verified to obtain UID 0 on brainard-6, cxl05 and cxl07.
cxl09 was unreachable and remains pending. No services or jobs were restarted.

These are configuration edits for later deployment. No node, NUC, account,
firewall, power limit or Slurm service was changed while implementing them.
Nothing imports these policy playbooks into `site.yml` or the existing NUC build.
All deployment gates are false by default. Brainard-6 itself is the login node,
monitoring host and planned controller. There is no login VM. The login and NUC
inventory groups both contain brainard-6, and ordinary shared-home accounts are
created on that host as well as the compute nodes.

## Home service update — November 16, 2026

Private homes now live on the NUC and are exported over NFSv4 to the private
10.0.0.0/16 subnet. TCP 2049 on the private NUC interface is intentionally allowed
for that subnet; it remains blocked on the uplink. Projects and shared Slurm
software have since moved to the NUC as well; old data remains on offline cxl09. See [home migration and recovery](29-nuc-shared-homes.md). The earlier
firewall acceptance below predates this additional home-service allowance.

## Live deployment completed — November 16, 2026

UFW is now **active and enabled at boot** on cxl07, cxl05, cxl09 and brainard-6.
The rollout followed that order, with independent recovery armed before each
activation and committed only after live acceptance. All attempts are committed;
no pending rollback remains. No reboot, Slurm restart or cancellation of another
user's work was performed. The operator explicitly authorized proceeding even if
other work remained; the workflow supports that with `--allow-busy`.

Fresh administrator SSH through the NUC, blocked direct laptop-to-compute TCP 22,
UDP/TCP DNS, HTTP/HTTPS, expected storage mounts, ordinary-user shared-home/project
writes, all ten monitoring targets and three-node PMIx/MPI tests passed after
each activation. Final readback verified active rules and boot enablement on all
four hosts. NUC forwarding/NAT and unrelated libvirt rules are preserved.
Unsolicited new uplink TCP/UDP is blocked, including discovery exceptions, with
IPv6 coverage. No external competition-network scan was available; do not claim
one was performed. Reboot verification remains deferred.

Deployment evidence and per-host acceptance receipts are private under
`local/firewall-preparation-xpjo4l1t/`, including `FINAL-DEPLOYMENT.json`.
The implementation is `cluster_firewall_stage.yml`, `cluster_firewall_activate.yml`
and `scripts/firewall-rollout.py`. The older four-subnet installer explicitly
refuses this source-built cluster. The remaining sections retain the preparation
baseline and design history; their inactive-UFW observations predate activation.

Recovery snapshots are local under `/var/backups/phoenix-firewall/UUID` and contain
their own recovery script, captured UFW files, builtin policies, network sysctls and
prior UFW boot setting. Fifteen-minute timers survive reboot while uncommitted.
Commit requires fresh acceptance and a matching live policy; committed or already
rolled-back records cannot undo the current policy. Earlier unsuccessful checks
restored inactive UFW; expired timers were disabled. Existing shared gatech keys,
personal account/PAM policies and the partner's Slurm/MPI installations were kept.

A test-build issue was discovered independently of filtering: the shared MPI
wrapper names an unavailable GCC path on the NUC, which also lacks its compute
libfabric runtime. The tiny verification binary was built on cxl07 using the
existing MPI wrapper with `OMPI_CC=/usr/bin/gcc`, then copied to the compute nodes.
No MPI wrapper, compiler module, vendor library or application was changed.

## Verified first-stage UFW plan — 2026-11-16

Status: preparation and isolated testing only. Production UFW remains inactive
on all four hosts. `cluster_firewall_prepare.yml` compiles the current policy and
optionally exercises actual UFW in private namespaces/chroots on the NUC. It does
not activate production rules. The older `cluster_firewall.yml` / `cluster_ufw`
four-subnet deployment must not be used against the current network.
No SSH/PAM/account policy, production Slurm service or production network setting
was changed. Tests create only private scratch files, isolated interfaces/rules
and temporary recovery-test timers, then remove them. No reboot is performed.

### Confirmed operating requirements

- Teammates use private-network SSH to the NUC, not its competition-facing address.
- The NUC's local keyboard and screen are available for console recovery.
- Preserve current personal accounts and all existing shared `gatech` key access.
- Keep outgoing downloads, DNS, NTP, Discord, PDU and BMC monitoring working.
- Preserve compute-peer MPI/NCCL traffic and Slurm's dynamic job connections.
- Keep Grafana and the rest of the monitoring stack local to the NUC; its booth
  browser and SSH tunnels must continue to work.
- No OPA/IPoIB address assignment, VLAN migration, reboot or application tuning is
  part of this work. The OPA interfaces have no configured IP addresses; do not
  invent OPA subnets to satisfy the old policy compiler.

### Verified topology and baseline

| Component | Verified configuration |
|---|---|
| NUC private interface | `enp86s0`, `10.0.0.1/16` |
| NUC uplink | `enx6c6e072e714e`, `140.221.169.190/26`, gateway `140.221.169.129` |
| Compute management | `eno1np0`: cxl05 `10.0.0.5`, cxl07 `10.0.0.7`, cxl09 `10.0.0.9` |
| Team DHCP pool | `10.0.1.0`–`10.0.1.255` within the existing `10.0.0.0/16` private network |
| DHCP/DNS server | NUC; ISC DHCP serves the configured `10.0.0.0/16` subnet with automatic interface selection; dnsmasq listens on localhost/private addresses |
| Client router/DNS | `10.0.0.1`; HTTP and HTTPS repository HEAD requests returned 200 on all three compute nodes |
| Current NFS clients | NUC, cxl05 and cxl07 use cxl09 with NFSv4.2 over TCP |
| Current Slurm | NUC controller/accounting 6817/6819; compute daemons 6818; effective `SrunPortRange=0-0` |
| Current firewall state | UFW inactive everywhere; firewalld masked/inactive; no active nftables service |
| Existing gateway NAT | `10.0.0.0/16` masqueraded through the uplink, already live and present in `/etc/ufw/before.rules` |
| Gateway persistence | `phoenix-cluster-masquerade` active; UFW sysctl file already retains IPv4 forwarding |
| IPv6 | Compute nodes have link-local IPv6; no global IPv6 route was observed; `/etc/default/ufw` has `IPV6=yes` |

Inspection reports are private and ignored under `local/security-review-20261116/`.
The inspection did not install packages, refresh package indexes, submit jobs,
renew leases, restart networking or change live rules. Seven representative
`ufw --dry-run` commands parsed successfully. Hashes of `/etc/ufw` and normalized
live IPv4/IPv6 rules before and after those previews were identical.

### Problems the existing draft would introduce

1. It requires four nonoverlapping IP subnets that are not the current topology.
2. It denies outgoing traffic, omitting working dependencies such as ordinary
   HTTP downloads and PDU SNMP unless additional rules are added.
3. It denies forwarding without installing the necessary gateway route allowance.
4. It assumes reverse Slurm ports 60001–61000, but the running controller has no
   fixed range. Dynamic job listeners were observed outside that range.
5. Its allow rules do not carry the required interface restrictions. A source IP
   alone must not let a packet arriving on the uplink claim cluster trust.
6. It has no independently armed automatic lockout rollback.
7. Its host pattern can select the NUC first; the rollout below requires the
   NUC last and explicit per-host selection.
8. It refuses the NUC's existing unowned rules. Those are a global OpenSSH allow
   and a private-to-uplink route allow. They need reviewed reconciliation, not an
   indiscriminate reset or an assumption that enabling UFW is sufficient.

### Proposed policy, with no current network redesign

Defaults: deny unlisted incoming traffic, allow outgoing traffic in this first
stage, and deny unlisted forwarding. Preserve loopback, established/related
connections, necessary ICMP/ICMPv6, and DHCP client operation. Outbound restrictions
per Linux user are a separate project and are not being enabled here.

| Destination | New incoming traffic to permit |
|---|---|
| NUC SSH TCP 22 | Private interface, to `10.0.0.1`, from `10.0.0.0/16`; no uplink SSH allowance |
| NUC DNS TCP/UDP 53 | Private interface and private clients only |
| NUC DHCP UDP 67 | Private interface, including initial requests from `0.0.0.0` and broadcast; do not restrict these to already leased addresses |
| NUC NTP UDP 123 | Private interface and cluster clients only |
| NUC Slurm TCP 6817/6819 | Localhost and exact compute addresses only |
| NUC dynamic job callbacks | Private interface, exact compute addresses only; retain TCP/UDP high-port access during first-stage compatibility testing |
| Compute SSH TCP 22 | NUC and required exact compute peers; direct laptop-to-compute SSH is denied for new connections |
| Compute Slurm TCP 6818 | NUC and exact compute peers, including Slurm fanout |
| Compute exporters TCP 9100/9835 | NUC only; these allowances and non-NUC exporter denials must precede broad peer allowances |
| cxl09 NFS TCP 2049 | NUC and exact compute clients; retain required existing RPC compatibility for those trusted clients initially |
| Compute application traffic | Exact compute peers, and NUC bootstrap/job traffic, on the private interface only; no blanket trust of the laptop subnet |
| NUC local services | Keep Grafana 3000, MariaDB 3306, Prometheus 9090, Alertmanager 9093, Node Exporter 9100 and SNMP exporter 9116 bound to localhost |

For the initial compatibility policy, trusted dynamic traffic can use high ports
1024–65535. This is an explicit temporary source/interface-scoped exception, not a
claim that Slurm is configured with that range. Do not change `SrunPortRange` or
reconfigure the running scheduler merely to implement this first firewall stage.
Further restriction requires representative workload validation with the owners.
These temporary exceptions also permit other high ports between the explicit
trusted hosts; they are not per-service isolation. In particular, the NUC legacy
NFS service can remain accessible to trusted compute peers until it is separately
retired. They do not allow those ports from the uplink or the laptop subnet.

No unsolicited new TCP/UDP connections are permitted to the NUC on the uplink,
even if their source address claims to be a private compute address. Apply the
same boundary to IPv6. Keep necessary network control traffic; blocking all ICMP
is not part of the plan.

The saved IPv4 and IPv6 UFW before-rules accept mDNS/SSDP multicast before the
ordinary user rules. Therefore a user-chain uplink deny alone is insufficient.
The reviewed implementation must place the uplink TCP/UDP boundary after
loopback/established handling but before discovery exceptions. Also prevent mDNS
and SSDP advertisements on the uplink while preserving private-interface behavior.
Audit the complete kernel chain order, not just `ufw status`. The IPv4 candidate
also explicitly accepts private-interface DHCP broadcasts from `0.0.0.0:68` to
`255.255.255.255:67` before invalid-packet filtering; leased-client traffic retains
the normal private UDP 67 allowance.

Forwarding must explicitly allow private `10.0.0.0/16` traffic entering `enp86s0`
and leaving the uplink, plus established/related replies. New unsolicited inbound
uplink-to-private TCP/UDP forwarding is denied. Keep the existing NAT rule and
IPv4 forwarding. Do not reset UFW, flush tables, load `/etc/nftables.conf`, enable
firewalld, or overwrite libvirt's unrelated chains. There is no configured IPv6
routing service to publish; do not create one.

The cluster masquerade rule currently has two persistence definitions: the
existing boot helper and a NAT block in UFW's `before.rules`. The installed UFW
startup script loads that file using `iptables-restore -n` (`--noflush`); do not
assume repeated activation will deduplicate an appended NAT rule. In the future
staged candidate, retain the idempotent boot helper as the single owner of this
exact rule and omit only the duplicate saved cluster NAT rule from UFW's file
(and its NAT block only if otherwise empty). Preserve other NAT definitions and
the current live rule. Before deployment, sandbox tests must demonstrate exactly
one matching cluster masquerade rule after enable, reload, disable and rollback,
with working NAT and unchanged unrelated libvirt rules. No live NAT rule is being
removed as part of planning.

### Concrete rollout and rollback requirements

1. Prepare a new current-network policy and review its generated rules separately
   from the gated four-subnet policy. Activation stays disabled by default.
2. Validate positive/negative packet cases, both address families, discovery-rule
   precedence, NAT and route rules. Use an isolated network AND configuration
   sandbox for packet tests: never run a namespace test against the real
   `/etc/ufw`, `/etc/default/ufw`, `/run` or the host systemd bus. No real interfaces
   or routes may be attached to that sandbox. The preparation playbook now
   implements this sandbox; see the test receipt and remaining gates below.
3. Immediately before rollout, recheck addresses, UFW/kernel rules, active jobs,
   GPU processes and current SSH source/destination. Stop if they differ from the
   reviewed snapshot or someone else is modifying the firewall.
4. Back up UFW/defaults, current IPv4/IPv6 rules for reference, boot enablement,
   NAT and forwarding state. Preserve the first recovery copy; do not overwrite
   it with a later partly applied state.
5. Install and test a local recovery script before activation. Arm an independent
   systemd rollback timer, allowing approximately 15 minutes per host. It must run
   if SSH, Ansible or the laptop disappears. Test the recovery logic in the
   isolated sandbox before trusting it on a host.
6. Recovery returns the host to its captured prior inactive-UFW state, restores
   its saved configuration and boot policy, and verifies/reinstates the existing
   NUC forwarding and exact masquerade rule where necessary. It must not blindly
   restore whole old tables over unrelated libvirt/container changes. No reboot
   or daemon/network restart is a recovery mechanism.
7. Add required private allowances before activation, then explicitly reconcile
   the old global OpenSSH allowance and route rule. Enable only the selected host.
8. Roll out to cxl07 first when idle and not supporting an untracked workload.
   Hold cxl05 until its work is paused. Apply cxl09 only in a cluster quiet window
   because every host depends on its storage. Apply the NUC last in a quiet window
   because it is controller, login host and gateway. Verify compute recovery/BMC
   access before the canary; only the NUC's local console has been user-confirmed.
9. Test fresh TCP/SSH sessions with SSH connection sharing disabled. An existing
   session is not proof that new logins work. Verify all acceptance checks below
   before cancelling that host's rollback timer or proceeding to another host.
10. Confirm actual `ufw status`, effective kernel rules, `ENABLED=yes`, and systemd
    boot enablement. A service reported active while UFW says inactive is not a
    functioning firewall. Avoid a second unplanned rule reload while workloads
    are running. A reboot test is explicitly deferred.

UFW's own remote-management documentation warns that activation flushes its chains
and can drop existing connections. No reboot is required, but zero disruption
cannot be promised. This is why active workloads are held out of the rollout.

### Acceptance checks after each host

- Fresh private administrator SSH works; personal logins and compute adoption
  retain the existing account/PAM policy. All existing shared gatech keys remain.
- Laptop-to-compute new connections are blocked; NUC-to-compute SSH and exporter
  requests work. Existing direct sessions may survive established-state rules;
  coordinate their closure rather than killing unknown user sessions.
- Peer MPI/bootstrap traffic still works. During the agreed maintenance window,
  run a tiny CPU Slurm job and a small representative peer/MPI test; these have
  not been run as part of this read-only inspection.
- Short/FQDN DNS works through the NUC over UDP and TCP; normal DHCP renewal paths
  remain permitted. Do not force lease renewals on busy production nodes.
- Existing NFSv4.2 homes, projects and utilities remain mounted. A normal test
  account can read its private home and create/remove a uniquely named temporary
  project file; client utilities remain read-only. No root-squash bypass is used.
- Fresh HTTP/HTTPS requests from every compute node still succeed through NAT.
- Slurm controller/accounting/compute health and monitoring stay healthy. PDU and
  GPU samples stay fresh, as do the booth dashboard's temperature readings.
- Discord routing configuration and DNS/HTTPS reachability remain intact. An
  actual channel test is a separately authorized message, not part of port probing.
- All uplink TCP/UDP service ports are filtered for new untrusted connections,
  including SSH, Slurm, RPC/NFS, exporters and discovery. Check full before/user/
  after chain order in IPv4 and IPv6.

An external test laptop is not currently available. A separate Wi-Fi TCP probe to
NUC port 22 timed out even with UFW off; it therefore cannot prove host filtering.
We can verify local configuration, run the isolated packet tests and verify the
private-side paths, but real competition-network testing remains unverified until
an organizer or another appropriately placed test host can perform it. Team login
through that network is neither needed nor being requested.

### Preparation tooling and review receipts

Run from the repository with the existing Ansible environment:

```bash
make competition-firewall-prepare
```

This is a preparation command, not activation. It reads the complete live UFW
baseline on all four hosts and requires the reviewed inactive state, addresses,
interfaces, saved user rules, IPv6 handling, builtin-chain ownership and network
sysctl path. The topology comes from `vars/competition-cluster.json`; current
interface/network policy comes from `vars/firewall-current.json`. It never imports
the historical four-subnet deployment role.

The optional sandbox path runs on the NUC because it already has UFW, iptables and
namespace tools. Each host candidate gets a separate mount/network namespace and
private chroot: host binaries are read-only, configuration/runtime paths are
private, and no host systemd bus or physical interface enters the test root.
Kernel-module autoload is disabled only in the test environment; exported
candidate defaults retain the original setting. No compute application or job is
launched and no packet test reaches the physical uplink or cluster interfaces.

A temporary systemd timer is deliberately armed outside the sandbox. Its helper
checks a private token and pins the expected non-production mount/network
namespaces using open descriptors before entering the private root. The test then
proves recovery still executes independently of an SSH/Ansible session. Test
instances use two seconds; the proposed rollout timer template uses 15 minutes.
The production UFW service is never started or enabled by this command.

Receipts are private, ignored JSON files under the unique
`local/firewall-preparation-*/` directory reported by Ansible. Each
`HOST-candidate.json` contains the proposed commands/configuration and detailed
packet-test results. Candidate `ufw.conf` is exported with `ENABLED=no` so merely
staging it cannot enable filtering at boot. Do not copy these files into `/etc`
manually or use them as authorization to activate.

The isolated matrix covers private SSH and DNS, initial DHCP broadcasts, dynamic
peer callbacks, NUC-only exporter access, private/public separation, IPv4/IPv6
uplink service blocking, mDNS/SSDP, wrong-interface source spoofing, denied inbound
forwarding, working outbound TCP/UDP NAT, repeated enable/reload/disable, preserved
libvirt/NAT rules and timer-driven rollback. Recovery restores captured UFW files,
forwarding and dependent network sysctls, including an injected partial failure.
Committed recovery records are ignored. Timer-unit syntax is checked offline.
Production UFW file hashes, normalized live rule hashes and forwarding values are
compared before/after the run, including when an isolated test fails.

The completed November 16 matrix passed **148 packet cases**: NUC 48, cxl05 33,
cxl07 33 and cxl09 34. All four independent timer recoveries passed, including
forwarding-failure injection and exact restoration of captured network sysctls.
The latest receipt location for this run is `local/firewall-preparation-9lcvxtjm`.

This prepares candidates and recovery tooling; it is intentionally not a live
activation playbook. Before rollout, finish the gated per-host installer and
acceptance/commit procedure, including capturing/restoring the UFW systemd boot
policy separately. The recovery helper does not alter that service's enablement.
Recheck jobs, untracked GPU work, private SSH source and console/BMC recovery;
arrange the maintenance window and use the canary/storage/NUC order above. Do not
infer permission to enable UFW just because a previously observed job finished.

NUC baseline nuance: `ufw status` is inactive, `/etc/ufw/ufw.conf` currently says
`ENABLED=yes`, and `systemctl is-enabled ufw` reports **disabled**. These are
separate facts. Preparation preserves all three; the saved flag alone does not
mean the boot service is enabled. A real reboot/persistence test remains deferred.
Real competition-facing probing is still unavailable and has not been claimed.

### Separate hardening findings: do not mix with initial firewall activation

- The NUC exports `/export/scc26` to `<world>` with read/write access. It contains
  `home` and `apps`. No NFS clients were observed on that server, and all current
  cluster NFS mounts point to cxl09. Block untrusted access in the firewall first;
  retiring this legacy export/server is a separately reviewed change. Do not
  delete its data or assume a single empty client snapshot proves future disuse.
- cxl09's utilities export is read/write on the server even though current clients
  mount it read-only. Reconcile server-side read-only client exports separately,
  preserving local builds on cxl09 and checking that no owner needs remote writes.
- Default discovery exceptions and IPv6 listeners must be considered even though
  `ufw status` is currently inactive. A private IPv4 source allowlist alone does
  not provide the interface boundary or replace SSH/MUNGE authentication.

References: [Ubuntu 26.04 UFW manual](https://manpages.ubuntu.com/manpages/resolute/man8/ufw.8.html),
[Ubuntu firewall/gateway guide](https://ubuntu.com/server/docs/how-to/security/firewalls/),
[Slurm network guide](https://slurm.schedmd.com/network.html).

## Earlier account and four-subnet planning context

The sections below retain the earlier proposal. Their account requirements remain
useful, but their unfinished migration, PDU deployment and four-subnet firewall
status statements are historical. Use the verified first-stage plan above for
current firewall work, [27](27-slurm-source-migration.md) for live Slurm, and
[22](22-nuc-monitoring.md) for deployed monitoring. Nothing below authorizes an
activation or supersedes the current private-only NUC SSH decision.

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

It asks for a username, SSH **public-key filepath**, optional full name/description,
and finite CPU, memory, GPU, job-count and wall-time limits, plus allowed partitions.
Memory inputs are MiB; total resource limits apply across running jobs. It displays
the key fingerprint, UID/GID, home path and complete policy before offering:

1. Create/update the selected OS account and its Slurm associations/limits.
2. Create/update only the OS account, leaving Slurm unchanged.
3. Save the public registry only, contacting no hosts.
4. Save the candidate and run read-only remote preflight.
0. Cancel without saving or deploying (the default action).

The current default transport is `inventories/cn5000`: the NUC at its catalogued
address, then the NUC's existing gatech key for compute SSH. It does not contact
the retired bastion. Ansible asks for gatech's sudo password unless you explicitly
pass `--no-ask-become-pass` for already working noninteractive escalation.

```bash
# Same interactive workflow:
make enroll-user

# Save only; no server access (remaining details are prompted):
python3 scripts/enroll-user.py visitor1 --public-key ~/Downloads/visitor1.pub --write

# All-host identity/storage checks and read-only scheduler checks:
python3 scripts/enroll-user.py visitor1 --public-key ~/Downloads/visitor1.pub --preflight

# Explicit account plus finite scheduler enrollment after reviewing the inputs:
python3 scripts/enroll-user.py visitor1 --public-key ~/Downloads/visitor1.pub --apply
```

`--limits-json FILE` accepts the same finite limits schema as the preview;
`--full-name TEXT` supplies the optional description. `--uid NUMBER` selects a
reviewed unused UID/GID candidate for a new identity. `--inventory PATH` is for a
reviewed transport change, not a way to omit compute hosts. All four account hosts
must be present; partial `--limit` runs are refused. `ENROLL_ARGS` can pass script
arguments through `make enroll-user`.

The registry under `accounts/competition/` stores public keys/settings, not
passwords or private keys. IDs start at 30000, checking both registered UIDs and
GIDs. A local lock covers saving and deployment; reruns preserve the saved UID/GID.
This is not distributed allocation across Git clones: pull and coordinate first.
All hosts must pass identity/home checks before any account is provisioned.
Unknown existing identities, wrong homes, conflicting IDs, existing sudo grants,
and SSH symlink/ownership conflicts require review rather than being taken over.
If an unused candidate conflicts remotely, review that candidate's registry entry
before selecting a different ID; the command never renumbers an existing user.

Full onboarding also checks the live controller's accounting enforcement, requested
partitions, conflicting associations and reuse of the per-user QOS before creating
OS accounts. It then calls the existing `cluster_accounts` and `cluster_user_limits`
roles for **one guest only**, using source Slurm's explicit executable path. It
verifies home access as that user and the resulting association/default QOS.
It does not restart/reconfigure Slurm, change PAM/firewalls, submit jobs, change
team identities, or grant sudo or Phoenix project/software membership.

Team limits stay explicitly unlimited at the per-user level. Guests require finite
limits: per-job/aggregate CPU, MiB and GPU counts, running/submitted jobs, minutes
and partitions. Defaults are 1 CPU, 2048 MiB, no GPUs, one running job, three
submitted jobs and 30 minutes; these are editable limits, not performance advice.
Partition, parent-account, cluster-wide and physical limits also apply. Guests use
Slurm account `guests` and should request appropriate memory/time when submitting.
Their compute SSH is subject to the already deployed allocation/adoption policy.

A failed multi-host enrollment is not an atomic transaction. The saved record and
completed steps remain for a reviewed rerun; the command never automatically
deletes accounts, jobs or home data to roll back. Existing key entries are retained
when another approved key is installed. Account expiration, project-group creation,
software grants and offboarding are separate operations, not silently inferred.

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

## Historical four-subnet UFW draft — do not deploy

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

## Explicit compute sudo exception — November 16, 2026

The operator approved `sshi77` for full passwordless sudo on compute nodes.
`access.compute_sudo_users` in `vars/competition-cluster.json` owns this exception;
`roles/compute_sudo` publishes a visudo-validated `/etc/sudoers.d/phoenix-compute-users`.
Normal account provisioning reapplies and audits these compute-only exceptions.
NUC personal accounts remain unprivileged, and PAM adoption/bypass membership was
not changed by this grant.

Applied and verified using `runuser -u sshi77 -- sudo -n id -u` on cxl05 and cxl07.
cxl09 was unreachable and remains pending. When it returns:

```bash
ansible-playbook -i inventories/cn5000 playbooks/compute_sudo.yml --limit cxl09
```
