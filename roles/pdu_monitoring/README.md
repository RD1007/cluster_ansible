# Authoritative team PDU collection

This role installs only the pinned SNMP exporter on brainard-6. It queries the
existing team-only Vertiv/Geist IMD3 PDU with read-only SNMP GETs. It never changes
outlets, hardware power caps, networking, compute packages or Slurm.

Credentials stay in ignored `local/nuc-secrets/pdu-snmp.yml`. The role requires
the reviewed address, `community`, `read_only: true` and `authoritative: true`.
It installs a root-owned, group-readable 0640 configuration and binds the exporter
to 127.0.0.1:9116. Installation simulates APT first and rejects package removals or
upgrades. The exporter starts automatically at boot.

The verified total real-power OID is
`1.3.6.1.4.1.21239.5.2.3.1.1.9.1`. Three phase readings are collected as an
independent sum check. Do not add them, chassis power, or GPU watts to the total.
Units were checked against the [Vertiv API specification](https://www.vertiv.com/4a7c9e/globalassets/products/critical-power/power-distribution/vertiv-geist-monitored-rack-pdu2/geist-api-specification-api-specifications-sl-70874.pdf)
and repeated live readings.

Use `playbooks/nuc_booth_monitoring.yml` to install the collector, preserve other
scrapes, load the power/CPU rules, configure Discord routing and provision the
authenticated booth dashboard. The playbook reads existing compute exporters;
it does not SSH into or modify the compute nodes.

Run `tests/test_pdu_alerts.py /path/to/promtool` for offline boundary, recovery,
failed-scrape and stale/missing-data tests. No synthetic metrics enter the real
Prometheus server and no load tests are run.
