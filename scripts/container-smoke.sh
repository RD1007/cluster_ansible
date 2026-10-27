#!/usr/bin/env bash
# Ubuntu host security requires a VM/bare-metal kernel. Avoid a privileged
# container that could alter the control host's audit/AppArmor state.
set -euo pipefail
echo "Use an Ubuntu 26.04 VM or the staged ubuntu-lab walkthrough instead." >&2
echo "See docs/12-ubuntu-single-node.md; make check performs local static checks." >&2
exit 1
