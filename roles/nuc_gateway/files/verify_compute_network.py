#!/usr/bin/env python3
"""Verify DNS and existing shares, then update only APT package indexes."""

import argparse
import json
import socket
import subprocess


def run(*args, timeout=12):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--nodes-json', required=True)
    nodes = json.loads(parser.parse_args().nodes_json)
    local = {name: sorted({x[4][0] for x in socket.getaddrinfo(name, None, socket.AF_INET)})
             for name in [n["name"] for n in nodes] + ["archive.ubuntu.com"]}
    for node in nodes:
        name, address = node["name"], node["address"]
        if address not in local[name]:
            raise SystemExit(f"Wrong resolution for {name}: {local[name]}")
    for mount in ["/shared/home", "/projects"]:
        run("findmnt", "-rn", "-M", mount)
    print(json.dumps({"host": socket.gethostname(), "dns": local,
                      "shares": "mounted"}), flush=True)
    result = run("apt-get", "-o", "APT::Update::Error-Mode=any", "-o", "Acquire::Retries=1",
                 "-o", "Acquire::http::Timeout=15", "-o", "Acquire::https::Timeout=15",
                 "update", timeout=240)
    print(result.stdout[-5000:], flush=True)
    print(json.dumps({"host": socket.gethostname(), "apt_update": "passed"}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        print((error.stdout or "")[-5000:], flush=True)
        print((error.stderr or "")[-3000:], flush=True)
        raise
