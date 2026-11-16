#!/usr/bin/env python3
"""Repair only the active Cornelis APT signing configuration."""

import argparse
import base64
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


SOURCE = Path("/etc/apt/sources.list.d/cornelis-cn5000.list")
KEYRING = Path("/usr/share/keyrings/cornelis-cn5000.gpg")
FINGERPRINT = "539F117DA0526A46AEC48411129574B0BC75962E"


def parse_source(text):
    lines = text.splitlines()
    entries = [(index, line) for index, line in enumerate(lines)
               if line.strip() and not line.lstrip().startswith("#")]
    if len(entries) != 1:
        raise ValueError("Expected one active Cornelis source; review the source file.")
    index, line = entries[0]
    match = re.fullmatch(r"\s*deb\s+(?:\[([^\]]*)\]\s+)?(file:/\S+)\s+\./\s*", line)
    if not match:
        raise ValueError("Unreviewed Cornelis repository format; no source changed.")
    options, uri = match.groups()
    if not uri.startswith("file:/opt/cornelis/") or ".." in uri.split("/"):
        raise ValueError("Expected the existing local /opt/cornelis repository.")
    preserved = []
    for option in (options or "").split():
        name, _, value = option.partition("=")
        if name == "signed-by" and value != str(KEYRING):
            raise ValueError("A different signing key is configured; review before replacing it.")
        if name not in {"signed-by", "trusted", "allow-insecure", "allow-weak",
                        "allow-downgrade-to-insecure"}:
            preserved.append(option)
    preserved.append(f"signed-by={KEYRING}")
    lines[index] = f"deb [{' '.join(preserved)}] {uri} ./"
    return Path(uri.removeprefix("file:")), "\n".join(lines) + "\n"


def run(*args, timeout=15):
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=timeout)


def vendor_versions():
    result = run("dpkg-query", "-W", "-f=${binary:Package}\t${Version}\t${db:Status-Abbrev}\n")
    return sorted(line for line in result.stdout.splitlines()
                  if any(word in line.lower() for word in
                         ["cn5000", "opxs-", "libfabric", "nvidia-driver", "nvidia-open", "cuda-toolkit"]))


def write_atomic(path, data, mode):
    descriptor, temporary = tempfile.mkstemp(prefix=".cornelis-key-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.chown(temporary, 0, 0)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public_key_base64")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--fallback-repo", default="")
    parser.add_argument("--select-repo", default="",
                        help="Explicit full-install target; the key-only repair omits this.")
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("This repair requires root on the compute node.")
    if SOURCE.exists():
        original = SOURCE.read_text()
    elif args.fallback_repo:
        original = f"deb file:{args.fallback_repo} ./\n"
    else:
        raise SystemExit("No existing Cornelis source; no version or repository selected automatically.")
    repository, updated = parse_source(original)
    if args.select_repo:
        repository, updated = parse_source(f"deb file:{args.select_repo} ./\n")
    key = base64.b64decode(args.public_key_base64, validate=True)
    with tempfile.TemporaryDirectory(prefix="cornelis-signature-check-") as temporary:
        keyfile = Path(temporary) / "cornelis.gpg"
        keyfile.write_bytes(key)
        details = run("gpg", "--batch", "--no-options", "--homedir", temporary,
                      "--show-keys", "--with-colons", str(keyfile)).stdout
        fingerprint = next(line.split(":")[9] for line in details.splitlines() if line.startswith("fpr:"))
        if fingerprint != FINGERPRINT:
            raise SystemExit("Unexpected signing-key fingerprint; no source changed.")
        run("gpgv", "--keyring", str(keyfile), str(repository / "Release.gpg"), str(repository / "Release"))

    before = vendor_versions()
    changed = (not SOURCE.exists() or original != updated or not KEYRING.exists()
               or KEYRING.read_bytes() != key or KEYRING.stat().st_mode & 0o777 != 0o644)
    backup = None
    if changed and not args.check:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = Path(tempfile.mkdtemp(prefix=f"phoenix-cornelis-key-{stamp}-", dir="/var/backups"))
        os.chmod(backup, 0o700)
        for path in [SOURCE, KEYRING]:
            if path.exists():
                shutil.copy2(path, backup / path.name)
        # Install the verified key before asking APT to require it.
        write_atomic(KEYRING, key, 0o644)
        write_atomic(SOURCE, updated.encode(), 0o644)

    if args.refresh and not args.check:
        result = run("apt-get", "-o", "APT::Update::Error-Mode=any", "-o", "Acquire::Retries=1",
                     "-o", "Acquire::http::Timeout=15", "-o", "Acquire::https::Timeout=15",
                     "update", timeout=240)
        if re.search(r"NO_PUBKEY|signature verification failed|signatures couldn.t be verified",
                     result.stdout + result.stderr, re.IGNORECASE):
            raise SystemExit("APT still reports a signature failure:\n" + result.stdout + result.stderr)
        if before != vendor_versions():
            raise SystemExit("Vendor package versions changed concurrently; inspect before proceeding.")

    print(json.dumps({"changed": changed, "applied": not args.check, "repository": str(repository),
                      "fingerprint": fingerprint, "signature": "valid",
                      "apt_update": "passed" if args.refresh and not args.check else "not requested",
                      "vendor_versions_sha256": hashlib.sha256("\n".join(before).encode()).hexdigest(),
                      "backup": str(backup) if backup else None}))


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        raise SystemExit((error.stdout or "")[-5000:] + (error.stderr or "")[-3000:]) from error
