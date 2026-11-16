#!/usr/bin/env python3
"""Run Ansible's SSH command from the reviewed NUC using its existing keys."""

import os
import json
from pathlib import Path
import shlex
import sys


def arguments(inner):
    controller = json.loads((Path(__file__).resolve().parents[1] / 'vars/competition-cluster.json').read_text())['controller']
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
            "-o", "StrictHostKeyChecking=yes", "-o",
            "HostKeyAlias=" + controller["host_key_alias"], "gatech@" + controller["address"],
            shlex.join(["ssh", *inner])]


if __name__ == "__main__":
    os.execvp("ssh", arguments(sys.argv[1:]))
