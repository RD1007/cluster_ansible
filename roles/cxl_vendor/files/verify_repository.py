"""Verify the captured vendor repository without installing any packages."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def verify(root, manifest):
    root = Path(root).resolve()
    for name, expected in manifest.items():
        path = (root / name).resolve()
        if path.parent != root:
            raise ValueError("Repository manifest contains a nonlocal path")
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected:
            raise ValueError("Vendor artifact checksum mismatch: " + name)
    with tempfile.TemporaryDirectory(prefix="cxl-cornelis-signature-") as directory:
        key = root / "CN5000-Packages-Public-GPG-Key.asc"
        keyring = Path(directory) / "cornelis.gpg"
        subprocess.run(
            ["gpg", "--batch", "--no-options", "--homedir", directory,
             "--yes", "--dearmor", "--output", str(keyring), str(key)],
            check=True, capture_output=True,
        )
        subprocess.run(
            ["gpgv", "--keyring", str(keyring),
             str(root / "Release.gpg"), str(root / "Release")],
            check=True, capture_output=True,
        )
    return len(manifest)


if __name__ == "__main__":
    count = verify(sys.argv[1], json.loads(sys.argv[2]))
    print(json.dumps({"verified_artifacts": count, "release_signature": "valid"}))
