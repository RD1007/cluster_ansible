#!/usr/bin/env bash
# Kill the GPU and CPU burns on every node immediately (SIGKILL, all nodes in
# parallel). Run from brainard:  ./burn-stop.sh  [nodes...]
NODES=("$@")
[[ ${#NODES[@]} -gt 0 ]] || NODES=(cxl05 cxl07 cxl09)

for h in "${NODES[@]}"; do
    ssh -n -o BatchMode=yes -o ConnectTimeout=5 "$h" "pkill -9 -f '[g]pu_burn|[c]pu_burn'" &
done
wait
sleep 2

for h in "${NODES[@]}"; do
    left=$(ssh -n -o BatchMode=yes -o ConnectTimeout=5 "$h" "pgrep -c -f '[g]pu_burn|[c]pu_burn' || true")
    echo "$h: $left burn processes left"
done
"$(dirname "$0")/burn-status.sh" "${NODES[@]}"
