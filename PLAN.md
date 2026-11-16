> Ubuntu migration (2026-10-26): Ubuntu 26.04 is now the sole managed OS.
> Apt archive Slurm/PMIx packages replace source/RPM builds; AppArmor replaces
> SELinux; Ubuntu service names and NVIDIA apt repositories are implemented.
> See docs/12-ubuntu-single-node.md for current first-node instructions.
> Earlier implementation/audit notes below describe the previous design
> and are retained as history, not deployment instructions.

# SCC26 Cluster Ansible — `scc_2026` / `RD1007/cluster_ansible`

This is the canonical, living copy of the design doc for this repo — update it as
phases ship or it becomes the stale doc that misleads the next reader. A mirror lives
outside the repo at `/Users/ryan.dillon/projects/claude-research/scc26-cluster-ansible.md`
(that copy is the historical original; this one is authoritative going forward).

**Pushed to `git@github.com:RD1007/cluster_ansible.git` (main) on 2026-08-13.**
The original plan's "do not push" was specifically about not knowing which local
SSH key was RD1007's — resolved, not worked around: `ssh -T git@github.com` (no
alias, no `IdentitiesOnly` override) authenticates as RD1007 via the 1Password
SSH agent already set as the catch-all `IdentityAgent` for `Host *`. Confirmed
before pushing, not assumed.

## Build status

| Phase | What | Status |
|---|---|---|
| 0 | Skeleton (git, Makefile, ansible.cfg, requirements.yml, CI lint) | **Done** |
| 1 | Inventories and vars | **Done** |
| 2 | `preflight` + `common` | **Done** |
| 3 | `security` + `users_ssh` + `storage_nfs` | **Done** |
| 4 | `network_fabric` | **Done** |
| 5 | `nvidia_driver` + `nvidia_cuda` + `power_management` | **Done** |
| 6 | `cxl_memory` | **Done** |
| 7 | Slurm (`munge`, `slurm_build`, `slurm_dbd`, `slurm_controller`, `slurm_compute`) | **Done** |
| 8 | Software environment (`lmod`, `apptainer`, `nvidia_hpc_sdk`, `amd_toolchain`, `spack`) | **Done** |
| 9 | Monitoring (Datadog GPU, PDU SNMP, monitors, dashboards) | **Done** |
| 10 | Apps, manifest, runbook, docs | **Done** |

Known deviations from the original spec, recorded as they happen:
- **Container smoke test targets Docker, not Podman.** This machine has Docker but no
  Podman; `scripts/container-smoke.sh` (Phase 3) auto-detects whichever is present.
- **No internal team handle in this doc.** The "Stated limits" note about CODEOWNERS
  says "a Datadog team handle" rather than naming it — this repo may end up public
  under a personal account, unlike the private archive copy.
- **`ansible.cfg` uses `stdout_callback = default` + `result_format = yaml`,
  not `stdout_callback = yaml`.** community.general 12 removed the `yaml`
  callback alias; this combination is the current way to get the same
  readable per-task output. Confirmed empirically when `make ping` failed
  with an unrelated callback-plugin error.
- **`scripts/container-smoke.sh` (Phase 3) is unvalidated.** This machine
  has the `docker` CLI but no running daemon and no Podman/colima/lima
  backend — there's nothing to actually run a container with, and
  installing one is a bigger call than making it silently. The script is
  written to the same standard as everything else here (see its own
  comments for the systemd-in-container reasoning) but has not been run
  end to end. Confirm it works before relying on it.
- **`playbooks/gpu.yml` targets `hosts: all`, not `hosts: gpu`.** Found
  while wiring Slurm's Prolog/Epilog in Phase 7: those scripts (deployed by
  `power_management`, Phase 5) run on every node Slurm allocates to a job,
  not just GPU ones, so cpupower/BIOS-report/prolog-script deployment need
  to reach every node too. Only `power_management`'s `gpu_cap.yml` (the
  part that calls `nvidia-smi`) is gated on `has_gpu` now.
- **`hostvars[other_host].ansible_<fact>` doesn't work — confirmed
  empirically, twice, while building `slurm.conf`'s templated `NodeName`
  lines.** The bare top-level `ansible_*` shortcut only auto-injects for
  the *current* host; across `hostvars` you need `ansible_facts['x']` —
  and even then, `dict.missing_key` used as a `default()` filter's
  *argument* still raises (default() only guards the value piped into it,
  not sub-expressions inside its own arguments). `.get(key, fallback)` on
  the `ansible_facts` dict sidesteps both problems. See
  `roles/slurm_controller/templates/slurm.conf.j2`.
- **Three roles beyond the five Phase 8 names by name: `gcc_openmpi`,
  `cache_sources`, `newapp`.** `versions.yml` already pinned exact
  `gcc`/`openmpi` versions in Phase 1 and nothing installed them —
  `gcc_openmpi` builds both from source, the same process
  `build-a-cluster/README.md` describes by hand. `cache_sources` and
  `newapp` are the implementations behind `make cache-sources` and
  `make newapp`, which PLAN.md's Phase 8 verify line names directly but
  doesn't assign to a specific role.
- **Resolved real versions for `apptainer` and added `spack` to
  `versions.yml`, both verified against a live source (GitHub releases
  API / `git ls-remote --tags`), not guessed** — `apptainer` was `TBD`
  before Phase 8; `spack` didn't have an entry at all. `aocc`/`aocl` stay
  `TBD` — no public git repo or release API to check against, only AMD's
  own developer portal.
- **`make booth` now runs `playbooks/dd_monitors.yml`, not
  `playbooks/monitoring.yml`** (both were listed against that target at
  different points while the command surface was being written). Booth is
  fundamentally a dashboards-as-code concern — API-gated, same as
  `make dd-monitors` — not an agent-config one.
- **Four roles for "Datadog wiring," not named individually in
  PLAN.md's prose beyond `datadog_pdu` and `datadog_monitors`**:
  `datadog_agent` (installs+configures the Agent by calling the official
  `datadog.dd.agent` role — installed the real collection and read its
  README/defaults rather than guessing at `datadog_config`/
  `datadog_checks`/`system_probe_config`'s shape) and `datadog_gpu`
  (version assertions + the optional DCGM exporter). Also added a small
  `squeue`-polling script (`datadog_agent`) submitting
  `slurm.jobs.running`/`slurm.jobs.pending` via DogStatsD — nothing else
  in this repo got Slurm state into Datadog, and the booth dashboard's
  job-throughput widget needed something real to read.
- **Real bugs caught by testing rather than assumed away, again**:
  calling `include_role: datadog.dd.agent` a second time from
  `datadog_gpu` (for the DCGM scrape config) would have clobbered
  `datadog_agent`'s own `datadog_checks` instead of merging with it —
  moved that config into `datadog_agent`'s own combine chain. Nesting
  `omit` inside `combine()` doesn't strip the key the way a top-level
  module parameter does — it left a literal unserializable sentinel;
  confirmed with a throwaway render before it ever reached a real task,
  switched to `dict2items | rejectattr | items2dict`. Rendered
  `datadog_agent`'s actual combine() chains against a GPU node and a
  non-GPU node, and `monitors.yml`/`dashboards.yml`'s actual Jinja against
  real `group_vars`, rather than trusting the design on paper.
- **Resolved real commits for WRF (v4.8.0) and MFC (v5.6.1) via
  `git ls-remote --tags`, added both to `versions.yml`** — neither had an
  entry before Phase 10. Hit the *same* NGC access wall a second time for
  the container refs (HPL/HPL-MxP/MLPerf Training all still `TBD`) —
  confirmed again rather than assumed, same result: an authenticated NGC
  account is required even to list tags for a public image.
- **`benchmarks` builds nothing** — containers get a real `apptainer pull`
  once their ref resolves; WRF/MFC get cloned at their pinned commit plus
  a documented build-script *skeleton*, not an actual build. WRF's
  `./configure` is an interactive menu and MFC's real GPU/MPI flags both
  need a human with the real toolchain in front of them — scripting a
  blind guess would be worse than leaving it manual, and PLAN.md's own
  stated limits say benchmarks are scaffolding here, not tuned.
- **`patches/` didn't exist until Phase 10** — empty (no source needed
  modifying while building this repo), but present with a `README.md`
  explaining the convention, and its index is generated: `make manifest`
  lists every `*.patch` file found there rather than needing a separate
  hand-maintained index, the same "generated, not hand-maintained" rule
  `versions.yml`'s checksums already follow.
- **`MANIFEST.md` is gitignored, not committed** — `make manifest`
  regenerates it from live facts + `versions.yml` every time; a committed
  copy would go stale the moment either changed without someone
  remembering to re-run and re-commit it (rendered and inspected once to
  confirm the template actually produces something correct, then
  gitignored rather than left in the working tree implying it's tracked).

## Correctness audit, 2026-08-21

A full read-through of every role against the two things `make check` cannot
see: whether a play would actually run, and whether it would do what its name
says. `make check` was green before and after — none of the below was
lint-visible. Fixed in this pass:

**Would have failed on the first real run**
- `slurm.conf.j2` referenced `power_management_*_script`, which only exist as
  `roles/power_management` defaults. `playbooks/slurm.yml` never loads that
  role, so `make slurm` died rendering `slurm.conf`. Both paths are now
  globals in `group_vars/all/site.yml`, the same fix `pmix_prefix` already got.
- `roles/datadog_monitors` read `monitors`/`dashboards` from `vars/monitors.yml`
  and `vars/dashboards.yml`. Ansible auto-loads only `vars/main.yml`, and
  nothing called `include_vars` — the whole monitors-as-code path crashed the
  moment it was used. Now loaded explicitly.
- `make booth` was a silent no-op: a tag on a dynamic include selects the
  include, not the tasks inside it. Both includes now use `apply:`.
- `/etc/profile.d/*-fabric.sh` exported `OMPI_MCA_pml=ucx`, but nothing
  installed UCX and OpenMPI was not built with it, so every MPI job would
  abort in `MPI_Init`. `gcc_openmpi` now installs `ucx`/`ucx-devel` and
  configures `--with-ucx`.
- `make newapp NAME=<existing>` silently overwrote a scaffolded app. It now
  refuses unless `-e newapp_force=true`.
- `epel-release` and `crb` are Rocky/Alma spellings; on subscribed RHEL 9 both
  names are wrong. `roles/common` picks the right one per distribution.

**Silently wrong rather than loud**
- An unparseable `.env` number became `0`, because Jinja's `int`/`float`
  filters do not raise. That *raised* the GPU cap (a bad
  `POWER_PLATFORM_RESERVE_WATTS` took it to the 600 W ceiling, ~140 W under
  the penalty line), and made `MUNGE_UID` root's 0 and `FABRIC_MTU` 0.
  `preflight` now range-checks all seven numeric keys.
- The cap formula divided by zero on a GPU-less inventory — the hardware
  Plan B this repo is supposed to survive. Guarded, and every input is cast,
  so `-e` overrides work for what-if math.
- `slurm.conf` carried the slurmdbd password in `AccountingStoragePass`. Under
  the slurmdbd plugin that field is a munge socket path, not a password; the
  password belongs in `slurmdbd.conf`. Removed, and `slurm.conf` is 0644 as
  Slurm requires (user commands read it).
- Nothing ran `sacctmgr add cluster`, so associations had no cluster to attach
  to. Added, idempotently.
- `ThreadsPerCore` was the one topology field with no facts fallback, and the
  others fell back to placeholders (2 CPUs, 8 GB) that Slurm accepts happily.
  Facts are now used, and a missing-facts run fails instead of silently
  scheduling a 128-thread node as a laptop.
- `make idle` targeted `compute`, which contains the head node in **both**
  inventories — it suspended slurmctld, NFS and the SSH way in, with no wake
  path in this repo. Now `compute:!head`.
- `make validate` asserted on two things and printed the rest, so a cluster
  with SELinux permissive and firewalld down still exited 0. SELinux,
  firewalld, sshd, auditd, the GPU power-cap unit and Slurm node state are now
  assertions, and the munge check decodes on the head node instead of locally
  (decoding your own credential proves nothing about peer trust).
- Secrets: munge key material and the four Datadog API calls had no `no_log`.
- Three Datadog GPU metrics did not exist (`gpu.utilization`,
  `gpu.memory.used`, `gpu.memory.total`), so two monitors and both dashboards'
  utilization widgets could never fire. Corrected against Datadog's published
  metric list to `gpu.sm_active` and `gpu.memory.free`/`gpu.memory.limit`.
- Play-level tags do not exclude a play from an untagged run, so plain
  `make software` also ran `cache_sources`. Tagged `never`.
- Also: SELinux disabled -> enforcing now arms `/.autorelabel`; fabric edges
  declare `zone: trusted` (NetworkManager reasserts the default zone on every
  activation) and honour `fabric_mode: infiniband`; the fabric edge
  accumulator resets explicitly; CXL detection survives empty `cxl list`
  output; NFS pins `vers=4` (only 2049 is opened); `make adduser` no longer
  mistakes an ambient `$USER` for an argument.

**New:** `scripts/test-power-math.sh` — verification item 6, which had never
been built. Pins the derived cap against nine input cases with expectations
re-derived from `docs/05-gpu-and-power.md`, and runs inside `make check`.

### Still open after this pass

- **The PDU SNMP profile ships `metrics: []`.** The monitor tied to the
  disqualification line cannot fire until someone runs
  `capture-pdu-oids.sh` against the real Geist unit. Highest-value open item.
- **`make cache-sources` writes `/apps/cache` and nothing reads it.** Every
  builder still downloads from the internet, so the venue-network
  independence this repo claims is not real yet.
- **Spack, AOCC and AOCL never get modulefiles**, so `module avail` will not
  list them. `nvhpc` is installed unpinned with no `versions.yml` entry.
- NFS `root_squash` vs. home-dir creation on every node is a race; cluster
  users get no pinned UID, which NFS represents by number.
- PFC/`mlnx_qos` does not survive a reboot and nothing checks it; `nmcli`
  will not reactivate an interface after a topology edit; there is no wake
  path after `make idle`; `validate` still cannot check fabric bandwidth or
  PDU-watts-into-Datadog.
- `HEAD_NODE`, `COMPUTE_NODES`, `FABRIC_BASE_SUBNET` and `CLUSTER_DOMAIN` are
  asserted or documented but drive nothing.
- `infiniband` mode remains largely decorative — no `mlxconfig` link-type
  switch, no `opensm`.
- `scripts/container-smoke.sh` is still unexercised; no container runtime here.

## Context

Georgia Tech Team Phoenix is competing in the **SC26 Student Cluster Competition**,
St. Louis, **16–19 November 2026**. The cluster is three Penguin Solutions servers: dual AMD
EPYC 9335 CPUs and four NVIDIA RTX PRO 6000 Blackwell Server Edition GPUs per node (12 GPUs),
CXL memory expansion via Penguin MemoryAI, two ConnectX-7 adapters per node in a switchless
triangle — inside a hard **10,000 W** cap.

> **Hardware changed (2026-11-15):** nodes 1-2 have dual EPYC 9655, node 3 dual EPYC 9355,
> and the fabric is two Cornelis CN5000 Omni-Path NICs per node on one CN5000 switch (no
> triangle). Current state: docs/00-architecture.md, docs/03-network-triangle.md (why not a
> switchless CN5000 triangle), docs/05-gpu-and-power.md (the cap's new inputs). The design
> below still describes the original hardware.

Today the only automation is a runbook: `build-a-cluster/README.md` (in the `team_phoenix`
repo) is ~1,350 lines of hand-typed `dnf`/`scp`/`vim` steps, and the one Ansible artifact
(`build-a-cluster/ansible/centOS_stream8_ansible_headnode_install.yml`) is a CentOS 8
playbook shelling out to scripts that no longer exist in the tree. Hardware does not arrive
until Fall 2026, so the team needs automation it can rehearse on the GT "Pho" cluster now and
re-point later.

**Goal:** one repo, a handful of `make` targets, and the cluster comes up correctly and stays
inside the power cap — with Datadog showing GPU and wall-power telemetry — with minimal
effort under competition pressure.

**Why this is more than build tooling:** SC26 introduces the **Cluster Operational Readiness
Evaluation (CORE)**, replacing the Reproducibility Challenge. Judges grade user and admin
accounts, adding new users, job scheduler management, cluster networking, security,
monitoring, and software environment management. That is a description of this repo, so CORE
is an organizing principle here rather than an afterthought. A detailed rubric is still
pending from the committee (CORE lead: Wajdi Halabi, Microsoft) — `docs/11-core-readiness.md`
is written to be re-mapped when it lands.

## Decisions locked

| Decision | Choice |
|---|---|
| Repo path | `/Users/ryan.dillon/other/scc_2026` (sibling of `team_phoenix`) |
| Git identity | repo-local `RD1007 <RD1007@users.noreply.github.com>` |
| Commit trailers | **no** `Co-Authored-By: Claude` — omitted everywhere |
| Base OS | Ubuntu 26.04 LTS |
| Git hooks | repo-local `core.hooksPath = .githooks` (empty), keeping the machine-global DataDog hook off a personal repo; global config untouched |
| Comments | minimal inline `#`; meaning carried by task `name:`, prose in `docs/` and per-role `README.md` |
| Plan doc | `scc_2026/PLAN.md` at repo root, mirrored to `claude-research/` |
| Setup execution | **Not now.** This plan produces the repo; the user runs it later. |

## Competition timeline (drives the runbook)

| When | What |
|---|---|
| Sat 14 Nov, PM | Safety briefing, then **building begins** |
| Mon 16 Nov, AM | **Benchmarking begins** — HPL, HPL-MxP, MLPerf Training |
| End of benchmarking | **Final config locked.** No hardware changes. No reboots after this point. |
| Mon 16 Nov, PM | **Mystery application + datasets announced.** Main contest starts. |
| Mon → Wed | Run WRF, MFC, mystery app; CORE evaluation; judging interviews; booth |
| Wed 18 Nov, PM | Competition ends |
| Thu 19 Nov | Awards |

Scored components: **Benchmarks · Applications (WRF, MFC) · CORE · Mystery Application ·
Team Poster.** Point weights are not published.

## How the rules shape the build

Thirteen places where the rules changed what would otherwise have been built.

**1. Security is graded — firewalld stays on.** `build-a-cluster/README.md` says
`systemctl disable --now firewalld` on every node. Inheriting that into a rubric-scored
cluster is self-inflicted point loss. The `security` role keeps firewalld **enabled** with
only required ports open (slurmctld 6817, slurmd 6818, slurmdbd 6819, munge, NFS, SSH, fabric
edges as a trusted zone), keeps **SELinux enforcing** with the `use_nfs_home_dirs` boolean
the README already identifies, and adds sshd hardening, sudoers policy, and auditd. Every
departure from the old runbook is documented, not silent.

**2. The PDU is the only power number that counts.** Penalties trigger on watts *registered
at the PDU*: ≥10,000 W invalidates any benchmark running at the time; >11,000 W for any
duration risks disqualification. Summing `nvidia-smi` does not measure that. The PDU is a
known, network-monitored model (Vertiv Geist NR30214), so `datadog_pdu` polls it over SNMP
and measured wall power becomes the primary alert signal, with GPU telemetry as the
diagnostic layer beneath it.

**3. No UPS; everything rides the competition PDU** — networking, storage, cooling. Only the
laptop-access switch is off-meter. The switchless triangle is a real advantage, and the
budget counts NICs, NVMe, and fans rather than pretending they are free.

**4. No reboots after benchmarking.** Anything requiring one — driver install, kernel
cmdline, hugepages, SMT — must land before the freeze. Every role that needs a reboot sets
`reboot_required`; `make freeze` refuses to pass while any node has one pending.

**5. The mystery app is the biggest software driver.** It lands Monday evening and must be
built, optimized, and run by Wednesday with no outside help. So the cluster must be a *good
build machine* before it is anything else: all toolchains pre-installed as modules, common
scientific dependencies (NetCDF, HDF5, PnetCDF, FFTW, Boost, CMake, Python) already present,
Spack available for the long tail, and `make newapp NAME=x` scaffolding a build recipe,
modulefile, sbatch template, and Apptainer def in one command.

**6. Pre-cache everything before travel.** Only outbound connections to public sites are
allowed, all logged, over one shared 1 GbE drop — workable but slow and contended at the
worst moment. `make cache-sources` pre-downloads every tarball and container to `/apps/cache`
and records checksums, so competition-week builds never depend on the venue network.

**7. Provenance is mandatory.** Teams must supply a source URL per tarball or a commit hash
per repo and be ready to demo a build. Every `get_url` carries an explicit `checksum:`,
`versions.yml` holds `{version, url, sha256}` or `{git, commit}` per component — never a
branch — and team patches live in `patches/` with a generated index, since modifications are
due to the judges two weeks out.

**8. The public hardware/software display is a required deliverable** — and Ansible already
knows all of it. `make manifest` renders a booth-ready list plus the provenance table.

**9. The booth display can be the dashboard.** The back wall has a mounted display, and the
rules permit visible screens that show "visualization of the team's work." A live Datadog
dashboard of GPU utilization and PDU watts is exactly that: it satisfies the display
requirement, and it shows CORE judges the monitoring story without a separate demo.
`make booth` brings it up.

**10. HPL-MxP comes from vendor channels, not source.** The rules point at AMD/NVIDIA
distribution. So: Apptainer + NGC images (digest pinned) for HPL, HPL-MxP, MLPerf Training;
source builds for WRF (NetCDF/HDF5, MPI+OpenMP, CPU-heavy) and MFC (CPU+GPU Fortran,
`MFlowCode/MFC`, pinned commit). MFC is supported by Spencer Bryngelson at Georgia Tech —
home advantage worth planning around.

**11. Datadog must be provably network-compliant.** Outgoing only, logged and inspected; no
VPN, proxy, tunnel, or remote desktop; public sites only. The Agent qualifies — outbound
HTTPS to a public endpoint, no inbound path, no proxy, no remote access into the cluster.
`docs/06-monitoring-datadog.md` states this plainly so it can be shown to a judge. The agent
buffers through drops, and DCGM/`nvidia-smi` CSV logging to local disk is the fallback if the
uplink dies mid-run. Ansible runs from a student laptop on the SCC wired LAN.

**12. 85 dBA is a safety limit with teeth.** GPU power caps cut fan speed as well as watts —
power and noise are the same story. Fan speed and thermals go to Datadog next to power so a
noise complaint can be traced to a workload.

**13. Plan B for hardware.** The committee explicitly asks what happens if the intended GPU
is unobtainable. Nothing hardcodes 4×RTX PRO 6000: GPU count, model, and TDP are inventory
variables, and the power derivation recomputes from them.

Also folded in: sleep states are legal (power-off and hibernation are not), so `make idle`
parks the cluster in a low-draw state between runs; and once the contest starts only the six
students may touch anything, so every operation is a `make` target a tired 20-year-old can
run at 3am.

## The command surface

This is the "it just works" contract. `make help` lists all of it.

| Target | Does |
|---|---|
| `make deps` | `ansible-galaxy install -r requirements.yml` |
| `make check` | lint + `--syntax-check` + inventory graph. No network, no nodes. |
| `make ping` | connectivity + `preflight` asserts on `.env` |
| `make site` | full build: bootstrap → security → network → gpu → cxl → slurm → software → monitoring |
| `make bootstrap` / `security` / `network` / `gpu` / `cxl` / `slurm` / `software` / `monitoring` | individual phases, each idempotent |
| `make adduser USER=gburdell3` | CORE deliverable: account, home, keys, Slurm association |
| `make validate` | acceptance suite; fails on any pending reboot |
| `make freeze` | pre-benchmark gate: everything converged, nothing pending |
| `make power` | re-derive and apply GPU caps from the current budget |
| `make idle` | park the cluster in a low-power sleep state |
| `make manifest` | public hardware/software list + provenance table |
| `make cache-sources` | pre-download every tarball and container, record checksums |
| `make newapp NAME=x` | scaffold build recipe + modulefile + sbatch template + Apptainer def |
| `make bench BENCH=hpl` | submit a benchmark run |
| `make dd-monitors` | apply Datadog monitors — **opt-in, off by default** |
| `make booth` | bring up the booth-display dashboard |

Default inventory is `scc26`; `INV=pho make site` targets the training cluster.

## Repo layout

```
scc_2026/
├── PLAN.md  README.md  Makefile  ansible.cfg  requirements.yml
├── .env.example  .gitignore  .githooks/.gitkeep
├── .github/workflows/lint.yml
├── scripts/env.sh
├── docs/                      12 numbered docs (see below)
├── patches/                   team source modifications + generated index
├── inventories/
│   ├── scc26/  hosts.yml, group_vars/{all/,head,compute,gpu}, host_vars/n1..n3
│   └── pho/    GT training cluster — identical roles
├── playbooks/                 site, bootstrap, security, network, gpu, cxl, slurm,
│                              software, monitoring, dd_monitors, adduser, manifest,
│                              idle, apps, validate, freeze
└── roles/                     one concern each, README.md + defaults/main.yml apiece
```

## Key file contracts

**`.env.example`** — the single site/secret file. Committed with placeholders; `.env` is
gitignored. `scripts/env.sh` exports it, the Makefile wraps every invocation, and
`group_vars/all/00-env.yml` maps each key via `lookup('ansible.builtin.env', …)`.

```
CLUSTER_NAME  CLUSTER_DOMAIN  SSH_USER  SSH_KEY
HEAD_NODE  COMPUTE_NODES
SLURM_CLUSTER_NAME  SLURM_DB_PASSWORD  MUNGE_UID  MUNGE_GID
NFS_SERVER  NFS_EXPORT
FABRIC_MODE  FABRIC_BASE_SUBNET  FABRIC_MTU
POWER_BUDGET_WATTS  POWER_SAFETY_MARGIN  POWER_PSU_DERATE  POWER_PLATFORM_RESERVE_WATTS
PDU_HOST  PDU_SNMP_COMMUNITY  PDU_SNMP_VERSION
DD_API_KEY  DD_APP_KEY  DD_SITE  DD_NAME_PREFIX  DD_ENV  DD_TAGS
```

Pinned versions deliberately live in `group_vars/all/versions.yml`, **not** `.env` —
provenance is a judged artifact that belongs in git history, not an untracked file. Vault is
documented as the alternative for teammates who prefer encrypted-in-repo.

**`group_vars/all/versions.yml`** — one entry per component, provenance-complete:

```yaml
sw:
  slurm:     {version: "25.11.1", url: "https://download.schedmd.com/slurm/slurm-25.11.1.tar.bz2", sha256: ""}
  pmix:      {version: "5.0.7",   url: "https://github.com/openpmix/openpmix/releases/download/v5.0.7/pmix-5.0.7.tar.bz2", sha256: ""}
  gcc:       {version: "13.4.0",  git: "git://gcc.gnu.org/git/gcc.git", commit: ""}
  openmpi:   {version: "5.0.8",   url: "…", sha256: ""}
  apptainer: {version: "…",       url: "…", sha256: ""}
containers:
  hpl:     {ref: "nvcr.io/nvidia/hpc-benchmarks:<tag>", digest: ""}
  hpl_mxp: {ref: "…", digest: ""}
```

Empty `sha256`/`commit`/`digest` are placeholders. **`make cache-sources` downloads each
artifact, computes the hash, and writes it back** — so provenance is generated, not
hand-maintained, and a later drift shows up as a checksum failure.

**`group_vars/all/fabric.yml`** — the triangle declared once; the role derives NM keyfiles,
routes, `/etc/hosts`, and MPI/NCCL environment from it:

```yaml
fabric_mode: ethernet_roce        # or: infiniband
fabric_mtu: 9000
fabric_nodes:
  scc26-n1: {loopback: 10.42.0.1}
  scc26-n2: {loopback: 10.42.0.2}
  scc26-n3: {loopback: 10.42.0.3}
fabric_edges:
  - {a: scc26-n1, a_if: ens1f0, a_ip: 10.42.12.0, b: scc26-n2, b_if: ens1f0, b_ip: 10.42.12.1, prefix: 31}
  - {a: scc26-n2, a_if: ens1f1, a_ip: 10.42.23.0, b: scc26-n3, b_if: ens1f0, b_ip: 10.42.23.1, prefix: 31}
  - {a: scc26-n1, a_if: ens1f1, a_ip: 10.42.13.0, b: scc26-n3, b_if: ens1f1, b_ip: 10.42.13.1, prefix: 31}
```

Per-node loopback `/32` gives each node one stable identity for MPI/NCCL regardless of which
edge carries traffic; static `/32` host routes reach each peer via its direct edge.
**Default `ethernet_roce`** — a switchless IB triangle puts every link in its own subnet and
needs a separate `opensm` per link, whereas RoCEv2 lets ordinary IP routing do the work.
`infiniband` is supported as a flip, with that consequence in the doc rather than discovered
at 2am. MTU 9000, PFC priority 3 + ECN via `mlnx_qos`. Emits `NCCL_IB_HCA`,
`NCCL_SOCKET_IFNAME`, `NCCL_IB_GID_INDEX`, `UCX_NET_DEVICES`, `OMPI_MCA_pml=ucx`.

**`group_vars/all/power.yml`** — the cap is computed, not guessed:

```yaml
power_budget_watts: 10000        # penalty line
power_dq_watts: 11000            # disqualification line
power_safety_margin: 0.10
power_psu_derate: 0.06
power_platform_reserve_watts: 1400   # DRAM, CXL, NICs, NVMe, fans, BMC
cpu_tdp_watts: 210
cpus_per_node: 2
gpus_per_node: 4
gpu_max_watts: 600
gpu_min_watts: 200
```

```
gpu_power_cap = (budget × (1 − margin) × (1 − derate) − cpu_total − platform_reserve) / gpu_count
              = (10000 × 0.90 × 0.94 − 1260 − 1400) / 12
              ≈ 483 W        clamped to [gpu_min_watts, gpu_max_watts]
```

(Superseded 2026-11-15: with the confirmed CPUs, the proposal's platform
figures and the CN5000 switch's measured 256 W, the budget cap is 359 W, and the applied
cap is held at the team's 300 W thermal cap; since 2026-11-16 the team overrides
it to 450 W, tested against the PDU. The approved override is now 500 W,
verified on all twelve GPUs with boot and job-start enforcement. See docs/05-gpu-and-power.md and
`inventories/scc26/group_vars/all/power.yml`.)

This model sizes the *first* cap; measured PDU data replaces it on day one. Applied via
`nvidia-smi -pl` plus persistence mode **through a systemd unit** — hand-set caps do not
survive a reboot, a silent way to fail a power check. A Slurm prolog re-asserts the cap per
job and records start/end power.

## Implementation sequence

Ten phases. Each: create the files, then run the verify command before continuing.
Commit per phase as `scope: summary` (no ticket prefix — no Jira here).

**0 — Skeleton.** `git init`, repo-local identity and hooksPath (see *Git setup*),
`ansible.cfg` (inventory default, pipelining, `roles_path`, `stdout_callback=yaml`),
`requirements.yml` (`datadog.dd`, `community.general`, `ansible.posix`, `community.crypto`),
`Makefile`, `scripts/env.sh`, `.gitignore`, `.env.example`, `PLAN.md`, `README.md`,
`.github/workflows/lint.yml`. → `make check`

**1 — Inventories and vars.** Both inventories, `group_vars/all/{00-env,versions,fabric,power,datadog}.yml`,
`host_vars` for the three nodes (CX-7 PCI/port map). → `make check` and
`ansible-inventory -i inventories/scc26 --graph`

**2 — `preflight` + `common`.** Assert every required `.env` var with an actionable message
before anything mutates a node; crb+epel, Development Tools, chrony, sysctl. → `make ping`,
plus the negative test: empty `.env` must fail naming the missing variable.

**3 — `security` + `users_ssh` + `storage_nfs`.** firewalld enabled with explicit ports,
SELinux enforcing + `use_nfs_home_dirs`, sshd hardening, sudoers, auditd; LDAP-aware users and
the inter-node root/user key matrix that replaces the README's manual `ssh-copy-id` steps;
`/nethome` export and mount, `/apps` symlink. Also `playbooks/adduser.yml`. → container smoke
(below), `make adduser USER=testuser`

**4 — `network_fabric`.** Derive everything from `fabric.yml`. → `make network`, then
`make net-check` (ping every peer loopback across all three edges, confirm MTU 9000).

**5 — `nvidia_driver` + `nvidia_cuda` + `power_management`.** Driver, CUDA, NCCL, DCGM,
`nvidia-persistenced`; derived cap via systemd unit; `cpupower` governor; assert BIOS cTDP/PPT
(Ansible cannot set those — it verifies and reports). Sets `reboot_required` on driver
install. → `make gpu && make power && make validate`

**6 — `cxl_memory`.** `ndctl`/`daxctl`/`cxl`, device detection, optional devdax →
`system-ram`, CPU-less NUMA node, kernel tiering and weighted-interleave knobs,
`Feature=cxl` in Slurm. **No-ops cleanly without CXL** so the same play runs on Pho.
→ `make cxl` on Pho must be a clean skip.

**7 — Slurm.** `munge` (key generation and distribution, fixed UID/GID from `.env` — the
README calls UID mismatch the top cause of silent auth failure), then `slurm_build`,
`slurm_dbd`, `slurm_controller`, `slurm_compute`. **Ordering is enforced: CUDA/NVML installs
before `rpmbuild`**, or `gres.conf`'s `AutoDetect=nvml` has nothing to bind to. Config:
`GresTypes=gpu`, `SelectType=select/cons_tres`, `AccountingStorageTRES=gres/gpu`,
`TaskPlugin=task/cgroup,task/affinity`, cgroup v2 `ConstrainDevices=yes`, `MpiDefault=pmix`,
plus QOS/fairshare so the scheduler half of CORE has something to show. Configless `slurmd`
via systemd drop-in, matching the README. → `sinfo` shows all nodes idle with `gres/gpu:4`

**8 — Software environment.** `lmod` + modulefile templates, `apptainer`, `nvidia_hpc_sdk`
(HPC SDK + HPC-X), `amd_toolchain` (AOCC + AOCL), `spack` for the long-tail libraries, and
the pre-staged dependency set (NetCDF, HDF5, PnetCDF, FFTW, Boost, CMake, Python). Lmod is
"skip for now" in the current README; with four coexisting toolchains and
software-environment-management on the CORE rubric, it stops being optional. Then
`make cache-sources` and `make newapp`. → `module avail` lists every toolchain;
`make newapp NAME=demo` produces a buildable skeleton.

**9 — Monitoring.** See next section. → `make monitoring`, then confirm GPU and PDU metrics
locally; **do not** run `make dd-monitors`.

**10 — Apps, manifest, runbook.** `benchmarks` role (containers for HPL/HPL-MxP/MLPerf,
source builds for WRF/MFC, sbatch templates carried over from `hpl/examples/` and
`slurm/examples/`, and the existing `hpl/data/generate_hpl_dat_files.py` sweep generator
reused rather than reinvented), `manifest.yml`, `idle.yml`, `freeze.yml`, all 12 docs.
→ `make manifest`, `make validate`

## Datadog wiring

Verified against current docs — the integration a team would reach for first is deprecated.

**GPU: native GPU Monitoring.** The DCGM Exporter check is
[flagged legacy](https://docs.datadoghq.com/integrations/dcgm/). On bare metal **both** files
are required; editing only `datadog.yaml` loads no eBPF module and yields zero metrics:

```yaml
# /etc/datadog-agent/datadog.yaml
gpu: {enabled: true}
collect_gpu_tags: true
enable_nvml_detection: true

# /etc/datadog-agent/system-probe.yaml
gpu_monitoring: {enabled: true}
```

Both `datadog-agent` **and** `datadog-agent-sysprobe` must restart. The role asserts Agent
≥ 7.80 (**pin away from 7.82.0** — known kernel-panic bug), kernel ≥ 5.8 (RHEL 9 ships 5.14 ✓),
driver ≥ 450.51.

**Power: SNMP against the competition PDU** — ground truth for every penalty. Datadog ships
Vertiv Liebert and Watchdog profiles but **no Geist rPDU profile**, so `datadog_pdu` deploys
a custom profile under `conf.d/snmp.d/profiles/` (custom wins over `default_profiles/`, which
is wiped on agent upgrade) keyed on the Geist enterprise OID `1.3.6.1.4.1.21239`, mapping the
rPDU load, per-outlet current, and temperature tables. Exact OIDs need the physical device, so
setup includes a documented `snmpwalk -O bentU -v2c -c <community> <pdu> 1.3.6` capture that
fills in the profile — rehearsable against any Geist IMD PDU beforehand.

**Optional DCGM exporter** (`datadog_gpu_backend: native | dcgm | both`). Native monitoring
is oriented toward utilization and cost; a power-capped cluster also wants
`DCGM_FI_DEV_POWER_USAGE`, `DCGM_FI_DEV_GPU_TEMP`, `DCGM_FI_DEV_CLOCK_THROTTLE_REASONS`, and
`DCGM_FI_DEV_XID_ERRORS`. Ships the custom counters CSV Datadog recommends (including
disabling `DCGM_FI_DEV_GPU_UTIL`). Opt-in, since it is the legacy path.

**Agent install** reuses the official `datadog.dd` collection's `agent` role via
`requirements.yml` rather than hand-rolling package management.

**Logs**: `slurmctld.log`, `slurmd.log`, and kernel `NVRM: Xid` from journald — Xid is the
canonical GPU-failure signal and drives a log monitor.

**Monitors and dashboards as code**: plain data in `roles/datadog_monitors/vars/monitors.yml`,
applied with `ansible.builtin.uri`. Idempotency comes from searching a `managed_by:ansible`
tag and choosing PUT-vs-POST, so re-runs never duplicate. Thresholds anchor to the real
penalty lines:

| Monitor | Threshold |
|---|---|
| **PDU total watts** (primary) | warn 9,000 · crit 9,500 · 11,000 DQ line documented |
| Per-GPU power vs derived cap | 95 % of cap |
| GPU temperature / thermal throttle | throttle reasons asserted |
| ECC + Xid errors | any occurrence |
| GPU count mismatch | card dropped off the bus |
| Low GPU utilization during an active job | wasted watts under the cap |
| GPU memory pressure, NVLink/PCIe replays | standard |
| Node/agent not reporting, Slurm node drain-down | standard |

Two dashboards: an **ops** view for the team, and a **booth** view for the back-wall display
(big power gauge against the 10 kW line, per-GPU utilization, job throughput).

**Genericity guarantees**, since this gets handed off:
- Every monitor, dashboard, and tag name templates from `dd_name_prefix` (default `scc26`).
  No org, team, dashboard, or monitor names from any real account.
- `DD_API_KEY`, `DD_APP_KEY`, `DD_SITE` come from `.env`; `.env` is gitignored,
  `.env.example` holds placeholders only.
- `dd_manage_monitors: false` by default and API tasks are tag-gated, so **no Datadog API
  call happens during implementation or testing**. `--check` renders the JSON to stdout.

## CORE rubric → implementation

`docs/11-core-readiness.md` is the judge-facing map; re-map it when the official rubric lands.

| Rubric area | Implementation | Demo |
|---|---|---|
| User and admin accounts | `users_ssh`, `security` | `make show-users` |
| **Adding new users** | `playbooks/adduser.yml` — one command, end to end | `make adduser USER=x` |
| Job scheduler management | `slurm_*`, QOS/limits/fairshare, accounting | `sinfo`, `sacctmgr show assoc` |
| Cluster networking | `network_fabric` from one data structure | `make net-check` |
| Security | firewalld on, SELinux enforcing, sshd, auditd | `make security-report` |
| Monitoring | `datadog_*` — GPU, PDU power, logs, monitors as code | booth dashboard |
| Software environment mgmt | `lmod`, `apptainer`, `spack`, pinned `versions.yml` | `module avail` |
| Provenance | checksummed sources, `make manifest`, `patches/` index | `make manifest` |

## Documentation set

`00-architecture` (hardware, power table, topology, rationale) · `01-bootstrap` ·
`02-secrets-and-env` · `03-network-triangle` (addressing, RoCE-vs-IB rationale) · `04-slurm` ·
`05-gpu-and-power` (cap derivation, reboot-persistence trap, noise) · `06-monitoring-datadog`
(including the network-compliance statement) · `07-applications` · `08-runbook`
(hour-by-hour competition ops, convergence freeze) · `09-troubleshooting` · `10-bios-checklist` ·
`11-core-readiness`.

## Git setup

```bash
cd /Users/ryan.dillon/other/scc_2026
git init
git branch -M main
git config user.name  "RD1007"
git config user.email "RD1007@users.noreply.github.com"
git config core.hooksPath .githooks
git remote add origin git@github.com:RD1007/cluster_ansible.git
```

**No `Co-Authored-By` trailer on any commit.** Commit locally per phase — this held for
all 11 phases (0–10).

**Pushed 2026-08-13, once asked to.** `~/.ssh/config` defines named aliases
`github-commercial`/`github-enterprise` with `IdentitiesOnly yes`, neither confirmed to
hold the RD1007 key — but plain `git@github.com` (no alias) doesn't hit either of those
`Host` blocks, and falls through to the catch-all `Host *` rule pointing `IdentityAgent`
at 1Password. `ssh -T git@github.com` before ever pushing confirmed that resolves to
RD1007, not guessed at or worked around with a new alias.

## Stated limits

- **Benchmarks are scaffolding.** HPL, HPL-MxP and MLPerf get a container pull (all three
  refs still `TBD`); WRF and MFC get a source clone at a pinned commit plus a build-script
  skeleton. Four of the five get an sbatch template — MLPerf has none. **None of them gets a
  modulefile**; only `make newapp` generates those. Nothing here is built, run, or tuned.
- **CXL is detection-driven.** Penguin MemoryAI specifics are proprietary and unavailable; the
  role no-ops without hardware and the doc marks where vendor guidance drops in.
- **The PDU SNMP profile is a starter.** Exact Geist OIDs need the physical device; the
  documented `snmpwalk` step completes it.
- **BIOS settings are verified, not set** (SMT, cTDP/PPT, NUMA NPS, SR-IOV).
  `docs/10-bios-checklist.md` is the human half.
- **The CORE rubric is not published yet.** `docs/11-core-readiness.md` maps to the areas the
  committee has named so far and will need revisiting.
- **No hardware exists to test against**, so nothing below claims a live-cluster run.
- **No `CODEOWNERS`.** The standing personal rule assigns a Datadog team handle to new files,
  but that handle does not resolve in a personal GitHub repo. Omitted deliberately.
- **No Datadog API calls** unless `dd_manage_monitors` is flipped.
- **Pushed to GitHub, but never run against real infrastructure.** Every phase was built
  and verified locally (`make check`, ad-hoc Jinja/template rendering, synthetic-data
  tests for anything API-shaped); pushing the result is not the same as having exercised
  any of it against actual nodes.

## Verification

1. `make check` — `ansible-lint` + `--syntax-check` on every playbook; both also run in
   `.github/workflows/lint.yml` on push.
2. `ansible-inventory --graph` for both inventories — confirms groups and that `.env` resolves
   through `group_vars/all/00-env.yml`.
3. **Preflight negative test**: empty `.env` must fail fast naming the missing variable rather
   than half-configuring a node.
4. **Container smoke** for hardware-independent roles (`common`, `security`, `users_ssh`,
   `apptainer`, `lmod`, `munge`) against a `rockylinux:9` container (Podman if present,
   Docker otherwise — see `scripts/container-smoke.sh`).
5. **Datadog dry render**: `ansible-playbook playbooks/dd_monitors.yml --check --diff` with a
   dummy key prints every payload without contacting the API — inspect for leaked real names.
6. **Power math unit-check**: assert the derived cap against a table of
   `(budget, node_count, gpu_count, tdp)` inputs so a bad edit cannot silently raise it, and
   so a hardware Plan B recomputes correctly.
7. **Manifest render**: `make manifest` on Pho produces a complete hardware/software list with
   a URL or commit hash for every component.
8. **`make cache-sources` round-trip**: run twice; the second run is a no-op and every
   checksum in `versions.yml` is populated.
9. **`make newapp NAME=demo`** produces a skeleton that builds and submits — the mystery-app
   dry run.
10. `make validate` once hardware lands: 4 GPUs per node, cap applied and surviving a reboot,
    no pending reboots, munge round-trips to both peers, `sinfo` all idle with `gres/gpu:4`,
    all three fabric edges passing a bandwidth check, firewalld active with expected rules,
    SELinux enforcing, PDU watts flowing into Datadog.
11. Rehearse end to end on the Pho inventory, including a timed mystery-app drill, before
    competition hardware arrives.

**Sources:** [SC26 SCC](https://sc26.supercomputing.org/students/student-cluster-competition/) ·
[SCC26 intro webinar](https://sc26.supercomputing.org/wp-content/uploads/2026/04/SCC26-Intro-Webinar-slides.pdf) ·
[Datadog GPU Monitoring setup](https://docs.datadoghq.com/gpu_monitoring/setup/) ·
[Nvidia DCGM Exporter](https://docs.datadoghq.com/integrations/dcgm/) ·
[Datadog SNMP](https://docs.datadoghq.com/integrations/snmp/) ·
[NDM device profiles](https://docs.datadoghq.com/network_monitoring/devices/profiles/)
