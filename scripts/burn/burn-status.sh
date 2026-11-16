#!/usr/bin/env bash
# GPU power/temperature and CPU load on every node. Run from brainard:
#   ./burn-status.sh            # once
#   watch -n 5 ./burn-status.sh # continuously
# GPU watts come from nvidia-smi; the PDU is the only number that counts.
NODES=("$@")
[[ ${#NODES[@]} -gt 0 ]] || NODES=(cxl05 cxl07 cxl09)

total=0
for h in "${NODES[@]}"; do
    out=$(timeout 10 ssh -n -o BatchMode=yes -o ConnectTimeout=5 "$h" '
        w=$(nvidia-smi --query-gpu=power.draw --format=csv,noheader,nounits | paste -sd" ")
        t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | paste -sd" ")
        echo "$w|$t|$(cut -d" " -f1 /proc/loadavg)|$(nproc)|$(pgrep -c gpu_burn || true)|$(pgrep -c cpu_burn || true)"')
    IFS='|' read -r watts temps load ncpu gb cb <<< "$out"
    sum=$(awk '{s=0; for (i=1; i<=NF; i++) s+=$i; printf "%.0f", s}' <<< "$watts")
    total=$((total + sum))
    printf '%-6s GPU %5s W [%s]  temps [%s] C  load %s/%s  gpu_burn=%s cpu_burn=%s\n' \
        "$h" "$sum" "$watts" "$temps" "$load" "$ncpu" "$gb" "$cb"
done
echo "TOTAL GPU POWER: ${total} W (check the PDU for wall power)"
