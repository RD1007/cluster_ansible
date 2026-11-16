#!/usr/bin/env python3
"""Remove reviewed static DNS overrides; retain DHCP, addresses and routes."""

import argparse
import copy
import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import yaml


RETIRED_DNS = {"10.22.255.254", "1.1.1.1", "8.8.8.8"}
INTERFACE = "eno1np0"


def cleaned(document, gateway=None):
    result = copy.deepcopy(document)
    interface = result.get("network", {}).get("ethernets", {}).get(INTERFACE, {})
    nameservers = interface.get("nameservers", {})
    if "addresses" in nameservers:
        addresses = nameservers["addresses"]
        unexpected = set(addresses) - RETIRED_DNS - ({gateway} if gateway else set())
        if unexpected:
            raise ValueError(f"Unreviewed static DNS servers: {sorted(unexpected)}")
        remaining = [address for address in addresses if address not in RETIRED_DNS]
        if remaining:
            nameservers["addresses"] = remaining
        else:
            del nameservers["addresses"]
        if not nameservers:
            interface.pop("nameservers", None)
    return result


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=40)


def atomic_write(path, text, metadata):
    descriptor, temporary = tempfile.mkstemp(prefix=".phoenix-dns-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, metadata.st_mode & 0o777)
        os.chown(temporary, metadata.st_uid, metadata.st_gid)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gateway', required=True)
    gateway = parser.parse_args().gateway
    if os.geteuid() != 0:
        raise SystemExit("Run as root on the compute node.")
    lease = Path("/run/systemd/netif/leases") / Path(
        f"/sys/class/net/{INTERFACE}/ifindex"
    ).read_text().strip()
    lease_values = dict(
        line.split("=", 1) for line in lease.read_text().splitlines() if "=" in line
    )
    if lease_values.get("DNS") != gateway or lease_values.get("ROUTER") != gateway:
        raise SystemExit("DHCP must already advertise only the reviewed gateway and DNS.")

    paths = [Path("/etc/netplan/00-installer-config.yaml"), Path("/etc/netplan/90-ip-forwarding.yaml")]
    changes = []
    for path in paths:
        if not path.exists():
            continue
        original = path.read_text()
        document = yaml.safe_load(original)
        updated = cleaned(document, gateway)
        if document != updated:
            changes.append((path, original, yaml.safe_dump(updated, sort_keys=False), path.stat()))

    # Validate a staged copy before changing the real configuration.
    with tempfile.TemporaryDirectory(prefix="phoenix-netplan-check-") as staging:
        for source in [Path("/lib/netplan"), Path("/etc/netplan"), Path("/run/netplan")]:
            if source.is_dir():
                destination = Path(staging) / source.relative_to("/")
                shutil.copytree(source, destination, dirs_exist_ok=True)
        for path, _, updated, _ in changes:
            (Path(staging) / path.relative_to("/")).write_text(updated)
        run("netplan", "generate", "--root-dir", staging)

    backup = None
    if changes:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = Path(tempfile.mkdtemp(prefix=f"phoenix-dns-{stamp}-", dir="/var/backups"))
        os.chmod(backup, 0o700)
        for path, _, _, _ in changes:
            shutil.copy2(path, backup / path.name)
        try:
            for path, _, updated, metadata in changes:
                atomic_write(path, updated, metadata)
            run("netplan", "generate")
            run("networkctl", "reload")
        except Exception:
            for path, original, _, metadata in changes:
                atomic_write(path, original, metadata)
            run("netplan", "generate")
            run("networkctl", "reload")
            raise

    # Refresh only DNS on the existing link; do not restart networking or renew IPs.
    before = run("resolvectl", "dns", INTERFACE).stdout.strip()
    expected = f"Link {lease.name} ({INTERFACE}): {gateway}"
    runtime_changed = before != expected
    if runtime_changed:
        run("resolvectl", "dns", INTERFACE, gateway)
        run("resolvectl", "flush-caches")
    print(json.dumps({"changed": bool(changes) or runtime_changed,
                      "files": [str(path) for path, *_ in changes],
                      "backup": str(backup) if backup else None,
                      "dns": run("resolvectl", "dns", INTERFACE).stdout.strip()}))


if __name__ == "__main__":
    main()
