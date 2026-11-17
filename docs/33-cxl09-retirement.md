# Permanent retirement of cxl09 — November 17, 2026

The active cluster is brainard-6 (login, Slurm controller/accounting, database,
NFS, monitoring and network gateway), with cxl05 and cxl07 providing 384 CPUs
and eight GPUs. cxl09 is permanently lost. No automation should wait for it
to return. Its old user/application files were not recovered.

`vars/competition-cluster.json` is the authoritative current topology. The old
node record is retained under `retired_nodes`, separate from `nodes`. Current
CN5000 and competition inventories exclude it. The old CXL inventory and
migration/cutover playbooks are historical references, not current deployment
instructions. Old receipts, encrypted backups and accounting history are retained.

Before retirement, encrypted Slurm/controller/accounting and configuration
backups for all three surviving hosts were fetched and verified by decryption
and hashes under `local/slurm-prebuild-backups/20261117T181250Z/` (ignored by Git).
The controller checkpoint is an online snapshot, not a quiesced stopped-state
checkpoint. Existing shared-software/key backups remain in
`local/nuc-storage-backups/20261117T021105Z/`.

The retirement playbook refuses allocated CPUs/memory, explicit job requests or
reservations on cxl09. It drains the retired node, removes only its NodeName
lines from local and shared Slurm configuration, backs up the original files,
and runs `scontrol reconfigure`. It does not restart daemons or reboot nodes.

```sh
ansible-playbook -i inventories/cn5000 playbooks/retire_cxl09.yml
ansible-playbook -i inventories/nuc playbooks/retire_cxl09_monitoring.yml
```

Monitoring removes cxl09's CPU/GPU scrape targets and updates resource-count
alerts and the Slurm dashboard to 2/384/8. Prometheus reloads without losing
history. PDU scraping remains every second, with 9,000 W warning and 9,500 W
severe thresholds. Old alerts resolve after scrape staleness and rule evaluation.
No BMC polling service/configuration was installed on the NUC at retirement.

Verification: surviving jobs continued, cxl05 registered MIXED and cxl07 IDLE,
all nine active scrape targets were healthy, all obsolete alerts resolved, and home/project/software mounts on
both computes used NUC NFS. No firewall, DNS/DHCP, user privileges, GPU caps or
application files were changed by retirement. Retained historical records can
still mention cxl09; that is intentional.
