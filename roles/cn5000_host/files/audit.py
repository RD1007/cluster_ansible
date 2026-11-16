#!/usr/bin/env python3
"""Read-only CN5000 installation-guide section 4 evidence."""

import glob
import json
from pathlib import Path
import shutil
import socket
import subprocess


def read_command(*args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=12)
        return {"rc": result.returncode, "output": (result.stdout + result.stderr).strip()}
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"rc": -1, "output": str(error)}


def main():
    logs = read_command("dmesg")["output"]
    packages = read_command("dpkg-query", "-W", "-f=${binary:Package}\t${Version}\t${db:Status-Abbrev}\n")
    versions = [line for line in packages["output"].splitlines()
                if any(word in line for word in ["cn5000-pkgs-cuda-meta", "libfabric-cuda",
                                                 "opxs-modules-dkms-cuda", "gdrcopy", "gdrdrv", "libgdrapi", "libnccl"])]
    tracking = read_command("chronyc", "tracking")
    result = {
        "host": socket.gethostname(), "kernel": read_command("uname", "-r")["output"],
        "iommu_passthrough": "iommu=pt" in Path("/proc/cmdline").read_text().split(),
        "nvidia": read_command("nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"),
        "gdrdrv_loaded": Path("/sys/module/gdrdrv").exists(),
        "hfi1_softdep": read_command("modinfo", "-F", "softdep", "hfi1"),
        "gpu_kernel_messages": [line for line in logs.splitlines() if "hfi1 Nvidia" in line],
        "vendor_packages": versions,
        "tcl_expect": {name: shutil.which(name) for name in ["tclsh", "expect"]},
        "time_synchronized": "Leap status     : Normal" in tracking["output"],
        "chrony": tracking,
        "rdma_node_descriptions": read_command("systemctl", "is-active", "rdma-ndd"),
        "fabric_manager": read_command("systemctl", "is-active", "opafm"),
        "active_hpl": read_command("ps", "-C", "xhpl", "-o", "pid=,comm="),
        "installed_plugins": glob.glob("/apps/aws-ofi-nccl/*/lib/libnccl-net*.so*"),
        "boot_activation_pending": Path("/var/run/cn5000-section4-reboot-required").exists(),
        "note": "NCCL over OPX requires a successful runtime test; a library file alone is not proof. IPoIB is excluded by operator choice.",
    }
    print(json.dumps(result))


if __name__ == "__main__":
    main()
