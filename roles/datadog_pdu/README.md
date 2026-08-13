# datadog_pdu

SNMP monitoring for the competition PDU — the ground truth for every power
penalty (PLAN.md's rule #2: the PDU is the only power number that counts,
not summed `nvidia-smi`). Datadog ships Vertiv Liebert and Watchdog SNMP
profiles but no Geist rPDU profile, so this deploys a custom one under
`conf.d/snmp.d/profiles/` — custom profiles here win over
`default_profiles/`, which is wiped on every Agent upgrade.

Runs on the head node only: one poller for one physical PDU, not one per
cluster node.

## Known limit

**The profile's `metrics:` list is empty.** `sysobjectid` (the Geist
enterprise OID root) is the one number confirmed without hardware — it's
IANA-assigned and stated directly in PLAN.md. The actual table OIDs (total
load, per-outlet current, temperature) need the physical device. This role
also deploys `scc26-capture-pdu-oids.sh`
(`snmpwalk -O bentU -v2c -c <community> <pdu> 1.3.6`), rehearsable against
any Geist IMD PDU beforehand — run it against the real PDU once it exists,
then fill in the profile's metrics from the output.

## Usage

```bash
make monitoring
```
