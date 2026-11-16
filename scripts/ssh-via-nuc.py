#!/usr/bin/env python3
"""Run Ansible's SSH command from the reviewed NUC using its existing keys."""

import os
import shlex
import sys


def arguments(inner):
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
            "-o", "StrictHostKeyChecking=yes", "-o",
            "HostKeyAlias=brainard-6.cc.gatech.edu", "gatech@10.0.0.1",
            shlex.join(["ssh", *inner])]


if __name__ == "__main__":
    os.execvp("ssh", arguments(sys.argv[1:]))
