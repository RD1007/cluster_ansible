# scc_2026 cluster automation — one command per operational concern.
# `make help` lists every target. Default inventory is scc26; override with
# Current operations use explicit nuc/source targets. INV=pho and ubuntu-lab
# are preserved historical inventories; scc26 also supplies app/hardware profiles.
SHELL := /bin/bash
.DEFAULT_GOAL := help

INV       ?= scc26
INVENTORY := inventories/$(INV)
ANSIBLE_ARGS ?=
PLAYBOOK  := ansible-playbook -i $(INVENTORY) $(ANSIBLE_ARGS)
WITH_ENV  := . scripts/env.sh &&
ifeq ($(INV),cxl)
WITH_ENV += $(PLAYBOOK) playbooks/cxl_preflight.yml &&
endif

.PHONY: cxl-monitors exporters monitoring-remove network-boot cxl-site cxl-audit vendor-stack ssh-access accounts monitoring-stage monitoring-activate opa nhc help deps check ping site \
	bootstrap security network net-check gpu cxl slurm software monitoring \
	adduser validate freeze power idle manifest cache-sources newapp \
	bench dd-monitors booth show-users security-report

help: ## Show this help
	@grep -hE '^[a-zA-Z0-9_-]+:.*##' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

deps: ## Install required Ansible collections
	ansible-galaxy install -r requirements.yml

check: ## Lint + syntax-check every playbook + power-math test + inventory graphs. No network, no nodes.
	ansible-lint
	./scripts/test-power-math.sh
	python3 tests/test_exporter_health.py
	python3 tests/test_competition_policy.py
	python3 tests/test_user_onboarding.py
	python3 tests/test_current_firewall.py
	python3 tests/test_repo_cleanup.py
	python3 scripts/render-monitoring-policy.py
	python3 scripts/sync-hpl-pins.py
	ansible-playbook -i inventories/cn5000 tests/repo_cleanup.yml
	ansible-playbook -i inventories/ubuntu-lab tests/ubuntu-lab.yml
	ansible-playbook -i inventories/cxl tests/cxl-topology.yml
	ansible-playbook -i inventories/cxl tests/cxl-monitoring.yml
	@shopt -s nullglob; \
	for pb in playbooks/*.yml; do \
		echo "syntax-check: $$pb"; \
		ansible-playbook --syntax-check "$$pb" || exit 1; \
	done
	@shopt -s nullglob; \
	for inv in inventories/*/; do \
		echo "inventory graph: $$inv"; \
		ansible-inventory -i "$$inv" --graph || exit 1; \
	done

ping: ## Connectivity check + preflight .env assertions
	$(WITH_ENV) $(PLAYBOOK) playbooks/preflight.yml

site: ## Full build: bootstrap -> security -> network -> gpu -> cxl -> slurm -> software -> monitoring
	$(WITH_ENV) $(PLAYBOOK) $(if $(filter cxl,$(INV)),playbooks/cxl_site.yml,playbooks/site.yml)

bootstrap: ## Preflight + common (Ubuntu packages, dev tools, chrony, sysctl)
	$(WITH_ENV) $(PLAYBOOK) playbooks/bootstrap.yml

security: ## Historical lab security/storage deployment; not the active source-cluster workflow
	$(WITH_ENV) $(PLAYBOOK) playbooks/security.yml

ssh-access: ## Apply SSH policy and the temporary bastion-password toggle
	$(WITH_ENV) $(PLAYBOOK) playbooks/ssh_access.yml

network-boot: ## Apply optional Ethernet boot-readiness policy without restarting networking
	$(WITH_ENV) $(PLAYBOOK) playbooks/network_boot.yml

network: ## Derive and apply the fabric triangle from fabric.yml
	$(WITH_ENV) $(PLAYBOOK) playbooks/network.yml

net-check: ## Ping every peer loopback across all three fabric edges, confirm MTU 9000
	$(WITH_ENV) $(PLAYBOOK) playbooks/network.yml --tags net-check

gpu: ## NVIDIA driver + CUDA + NCCL + DCGM + power cap
	$(WITH_ENV) $(PLAYBOOK) playbooks/gpu.yml

cxl: ## CXL memory expansion (no-ops cleanly without CXL hardware)
	$(WITH_ENV) $(PLAYBOOK) playbooks/cxl.yml

slurm: ## munge + slurmdbd + slurmctld + slurmd
	$(WITH_ENV) $(PLAYBOOK) playbooks/slurm.yml

software: ## lmod, apptainer, HPC SDK, AMD toolchain, spack, pre-staged deps
	$(WITH_ENV) $(PLAYBOOK) $(if $(filter cxl,$(INV)),playbooks/cxl_software.yml,playbooks/software.yml)

monitoring: ## Historical Datadog deployment; current monitoring uses nuc-monitoring
	$(WITH_ENV) $(PLAYBOOK) playbooks/monitoring.yml

monitoring-stage: ## Install and configure CXL Datadog offline, with telemetry services masked
	@[ "$(INV)" = "cxl" ] || { echo "Use INV=cxl ENV_FILE=.env.cxl"; exit 1; }
	$(WITH_ENV) $(PLAYBOOK) playbooks/monitoring.yml -e datadog_agent_offline=true

monitoring-activate: ## Validate the API key and activate baseline CXL host/Slurm monitoring
	@[ "$(INV)" = "cxl" ] || { echo "Use INV=cxl ENV_FILE=.env.cxl"; exit 1; }
	$(WITH_ENV) $(PLAYBOOK) playbooks/monitoring.yml -e datadog_agent_offline=false

adduser: ## CORE deliverable: add one user end to end. Usage: make adduser USER=gburdell3
	@[ "$(origin USER)" = "command line" ] || { echo "usage: make adduser USER=gburdell3"; exit 1; }
	$(WITH_ENV) $(PLAYBOOK) playbooks/adduser.yml -e target_user=$(USER)

accounts: ## Enroll configured users, shared homes, project groups, keys and Slurm associations
	$(WITH_ENV) $(PLAYBOOK) playbooks/accounts.yml

validate: ## Acceptance suite; fails on any pending reboot
	$(WITH_ENV) $(PLAYBOOK) playbooks/validate.yml

freeze: ## Pre-benchmark gate: refuses if anything is unconverged or reboot-pending
	$(WITH_ENV) $(PLAYBOOK) playbooks/freeze.yml

power: ## Re-derive and re-apply GPU power caps from the current budget
	$(WITH_ENV) $(PLAYBOOK) playbooks/gpu.yml --tags power

idle: ## Park the cluster in a low-power sleep state between runs
	$(WITH_ENV) $(PLAYBOOK) playbooks/idle.yml

manifest: ## Render the booth-ready hardware/software list + provenance table
	$(WITH_ENV) $(PLAYBOOK) playbooks/manifest.yml

cache-sources: ## Pre-download every tarball/container and record checksums into versions.yml
	$(WITH_ENV) $(PLAYBOOK) playbooks/software.yml --tags cache-sources

newapp: ## Scaffold a build recipe + modulefile + sbatch template + Apptainer def. Usage: make newapp NAME=x
	@[ "$(origin NAME)" = "command line" ] || { echo "usage: make newapp NAME=x"; exit 1; }
	$(WITH_ENV) $(PLAYBOOK) playbooks/apps.yml --tags newapp -e newapp_name=$(NAME)

bench: ## Submit a benchmark run. Usage: make bench BENCH=hpl
	@[ "$(origin BENCH)" = "command line" ] || { echo "usage: make bench BENCH=hpl"; exit 1; }
	$(WITH_ENV) $(PLAYBOOK) playbooks/apps.yml --tags bench -e bench_name=$(BENCH)

dd-monitors: ## Apply Datadog monitors/dashboards as code. Opt-in: off unless dd_manage_monitors=true
	$(WITH_ENV) $(PLAYBOOK) playbooks/dd_monitors.yml

booth: ## Historical Datadog booth target; current TV display uses NUC monitoring
	$(WITH_ENV) $(PLAYBOOK) playbooks/dd_monitors.yml --tags booth

show-users: ## CORE demo: list cluster user/admin accounts
	$(WITH_ENV) $(PLAYBOOK) playbooks/validate.yml --tags show-users

security-report: ## CORE demo: firewalld/AppArmor/sshd/auditd status across the cluster
	$(WITH_ENV) $(PLAYBOOK) playbooks/validate.yml --tags security-report


cxl-site: ## CXL Ubuntu deployment via jump host; use INV=cxl ENV_FILE=.env.cxl
	@[ "$(INV)" = "cxl" ] || { echo "Use INV=cxl ENV_FILE=.env.cxl make cxl-site"; exit 1; }
	$(WITH_ENV) $(PLAYBOOK) playbooks/cxl_site.yml

cxl-audit: ## Read-only OS/storage/vendor-runtime inspection; no sudo or firewall settings needed
	@[ "$(INV)" = "cxl" ] || { echo "Use INV=cxl ENV_FILE=.env.cxl make cxl-audit"; exit 1; }
	. scripts/env.sh && $(PLAYBOOK) playbooks/cxl_audit.yml

vendor-stack: ## Reproduce the recorded CXL driver/CUDA/Cornelis stack; review first with --check --diff
	@[ "$(INV)" = "cxl" ] || { echo "Use INV=cxl ENV_FILE=.env.cxl make vendor-stack"; exit 1; }
	$(WITH_ENV) $(PLAYBOOK) playbooks/cxl_vendor.yml

opa: ## Install verified Cornelis OPA packages on compute nodes
	$(WITH_ENV) $(PLAYBOOK) playbooks/opa.yml

nhc: ## Install and test node health checks without draining nodes
	$(WITH_ENV) $(PLAYBOOK) playbooks/nhc.yml

monitoring-remove: ## Purge retired Datadog from CXL nodes without autoremove or other service changes
	@[ "$(INV)" = "cxl" ] || { echo "Use INV=cxl ENV_FILE=.env.cxl"; exit 1; }
	$(WITH_ENV) $(PLAYBOOK) playbooks/remove_datadog.yml

exporters: ## Deploy and locally validate CXL Prometheus host GPU Slurm and mount exporters
	@[ "$(INV)" = "cxl" ] || { echo "Use INV=cxl ENV_FILE=.env.cxl"; exit 1; }
	$(WITH_ENV) $(PLAYBOOK) playbooks/exporters.yml

cxl-monitors: ## Repair CXL event monitoring on cxl05/cxl09 without changing memory configuration
	@[ "$(INV)" = "cxl" ] || { echo "Use INV=cxl ENV_FILE=.env.cxl"; exit 1; }
	$(WITH_ENV) $(PLAYBOOK) playbooks/cxl_monitoring.yml

.PHONY: nuc-monitoring nuc-slurm-stage nuc-test-cleanup
nuc-booth-monitoring: ## Update live PDU/CPU/GPU monitoring and the booth TV dashboard on the NUC only
	ansible-playbook -i inventories/nuc $(ANSIBLE_ARGS) playbooks/nuc_booth_monitoring.yml

.PHONY: nuc-booth-monitoring
slurm-source-prepare: ## Render a local-only Slurm source migration review bundle
	ansible-playbook -i inventories/nuc $(ANSIBLE_ARGS) playbooks/slurm_source_prepare.yml

slurm-source-preflight: ## Read NUC-local prerequisites without touching shared NFS paths
	ansible-playbook -i inventories/nuc $(ANSIBLE_ARGS) playbooks/slurm_source_preflight.yml

.PHONY: slurm-source-prepare slurm-source-preflight
slurm-source-accounts: ## Verify existing team accounts and remove stale team sudo membership without restarting services
	ansible-playbook -i inventories/cn5000 $(ANSIBLE_ARGS) playbooks/slurm_team_accounts.yml

slurm-source-account-test: ## Run a tiny nonexclusive job as each existing team user
	ansible-playbook -i inventories/cn5000 $(ANSIBLE_ARGS) playbooks/slurm_team_acceptance.yml

slurm-source-backup: ## Capture and verify encrypted online Slurm/monitoring recovery copies without stopping services
	python3 scripts/slurm-prebuild-backup.py --source-deployment

.PHONY: slurm-source-accounts slurm-source-account-test slurm-source-backup
nuc-monitoring: ## Deploy NUC monitoring and the separate temporary host exporter
	ansible-playbook -i inventories/nuc $(ANSIBLE_ARGS) playbooks/nuc_monitoring.yml

nuc-slurm-stage: ## Stage matching NUC Slurm packages; leave control-plane services masked
	ansible-playbook -i inventories/nuc $(ANSIBLE_ARGS) playbooks/nuc_slurm_stage.yml

nuc-test-cleanup: ## Remove temporary exporter; remove its scrape target separately
	ansible-playbook -i inventories/nuc $(ANSIBLE_ARGS) playbooks/nuc_test_cleanup.yml

.PHONY: enroll-user competition-accounts competition-access competition-firewall competition-firewall-prepare competition-bmc
# Interactive enrollment selects one guest; broad accounting maintenance stays separate.
ENROLL_ARGS ?=
enroll-user: ## Interactive private-home account and finite Slurm-limit enrollment
	python3 scripts/enroll-user.py $(ENROLL_ARGS)

competition-accounts: ## Opt-in OS account deployment; never invoke Slurm
	ansible-playbook -i inventories/competition $(ANSIBLE_ARGS) playbooks/cluster_accounts.yml

competition-access: ## Opt-in administrator/PAM/storage access policy
	ansible-playbook -i inventories/competition $(ANSIBLE_ARGS) playbooks/cluster_access.yml

competition-firewall-prepare: ## Compile and test current UFW candidates in isolation; keep production UFW off
	ansible-playbook -i inventories/cn5000 $(ANSIBLE_ARGS) playbooks/cluster_firewall_prepare.yml -e firewall_prepare_sandbox=true

competition-firewall: ## Historical four-subnet UFW draft; do not use for the current network
	ansible-playbook -i inventories/competition $(ANSIBLE_ARGS) playbooks/cluster_firewall.yml

competition-bmc: ## Opt-in read-only chassis-power monitoring
	ansible-playbook -i inventories/competition $(ANSIBLE_ARGS) playbooks/cluster_bmc_monitoring.yml

PROMTOOL ?= promtool
.PHONY: check-monitoring
check-monitoring: ## Offline alert, power-completeness and dashboard-expression tests
	$(PROMTOOL) test rules monitoring/prometheus/tests/phoenix-alerts.test.yml
	python3 tests/test_nuc_dashboards.py $(PROMTOOL)
	python3 tests/test_power_alerts.py $(PROMTOOL)
	python3 tests/test_cpu_alerts.py $(PROMTOOL)
