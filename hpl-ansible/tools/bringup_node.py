#!/usr/bin/env python3
"""Per-node facts for bringup.yml, as JSON: RDMA NICs and port states (sysfs), verbs
devices, the work dir's file system, and each host libfabric (exists, 1.x or 2.x,
what fi_info lists for the provider). Stdlib only; runs on the node, not in an image."""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess


def read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""


def sh(argv, env=None):
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60, env=env)
        return p.returncode, p.stdout.decode(errors="replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, str(e)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--workdir", required=True)
    p.add_argument("--libfabric", action="append", default=[], metavar="MODE=PATH",
                   help="host libfabric per mode (cpu=..., gpu=...), repeatable")
    p.add_argument("--provider", default="")
    a = p.parse_args()
    # CPUs this process may use: all of them on a dedicated node, the job's share on a
    # shared one (PACE tests profile only that share)
    out = {"nics": [], "verbs": None, "fs": "", "libfabric": {},
           "cpus_allowed": len(os.sched_getaffinity(0))}

    for dev in sorted(glob.glob("/sys/class/infiniband/*")):
        for port in sorted(glob.glob(dev + "/ports/*")):
            out["nics"].append({
                "dev": os.path.basename(dev), "port": os.path.basename(port),
                "state": read(port + "/state").split(":")[-1].strip(),
                "rate": read(port + "/rate"), "link_layer": read(port + "/link_layer"),
                # the trailing number picks the NIC for FI_OPX_HFI_SELECT (hfi1_1 -> 1)
                "unit": (re.findall(r"(\d+)$", os.path.basename(dev)) or [""])[0]})

    if shutil.which("ibv_devices"):
        rc, txt = sh(["ibv_devices"])
        out["verbs"] = [l.split()[0] for l in txt.splitlines()[2:] if l.strip()] if rc == 0 else []

    rc, txt = sh(["stat", "-f", "-c", "%T", a.workdir])
    out["fs"] = txt.strip() if rc == 0 else "unknown"

    for item in a.libfabric:
        mode, _, lf = item.partition("=")
        info = {"path": lf, "exists": os.path.exists(lf)}
        if info["exists"]:
            real = os.path.realpath(lf)
            info["real"] = real
            with open(real, "rb") as f:
                data = f.read()
            # libfabric 2.x defines symbol version FABRIC_1.8; NCCL's OFI plugin needs it
            info["v2"] = b"FABRIC_1.8" in data
            fi_info = shutil.which("fi_info") or os.path.join(os.path.dirname(real), "..", "bin", "fi_info")
            if os.access(fi_info, os.X_OK) and a.provider:
                env = dict(os.environ, LD_LIBRARY_PATH=os.path.dirname(lf))
                rc, txt = sh([fi_info, "-p", a.provider], env)
                info["fi_info"] = fi_info
                info["domains"] = sorted(set(re.findall(r"^\s*domain:\s*(\S+)", txt, re.M)))
                info["fi_info_error"] = "" if info["domains"] else txt.strip()[-300:]
        out["libfabric"][mode] = info
    print(json.dumps(out))


if __name__ == "__main__":
    main()
