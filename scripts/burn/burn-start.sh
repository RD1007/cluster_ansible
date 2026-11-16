#!/usr/bin/env bash
# Start a GPU burn (gpu-burn, tensor cores) and a CPU burn (AVX-512 FMA, all
# cores) on every node, for a fixed time. Run from brainard (the NUC):
#
#   ./burn-start.sh                      # both burns, 300 s, cxl05 cxl07 cxl09
#   ./burn-start.sh 600                  # 600 s
#   ./burn-start.sh 300 cxl05 cxl09      # only these nodes
#   MODE=gpu ./burn-start.sh             # GPU only (MODE=cpu: CPU only)
#
# Both burns stop by themselves after the duration. Stop early with
# ./burn-stop.sh. Watch the PDU: only its reading counts (>= 10,000 W
# invalidates running benchmarks, > 11,000 W risks disqualification).
set -euo pipefail

DURATION=${1:-300}
shift || true
NODES=("$@")
[[ ${#NODES[@]} -gt 0 ]] || NODES=(cxl05 cxl07 cxl09)
MODE=${MODE:-both}
HERE=$(cd "$(dirname "$0")" && pwd)
SSH=(ssh -n -o BatchMode=yes -o ConnectTimeout=5)

[[ $MODE == both || $MODE == gpu || $MODE == cpu ]] || { echo "MODE must be both, gpu or cpu" >&2; exit 1; }
[[ -r $HERE/cpu_burn.c ]] || { echo "cpu_burn.c must be next to this script" >&2; exit 1; }

for h in "${NODES[@]}"; do
    # refuse to burn a node someone is already using (CLAUDE.md rule 2)
    busy=$("${SSH[@]}" "$h" "nvidia-smi --query-compute-apps=pid --format=csv,noheader | wc -l; pgrep -c -f '[g]pu_burn|[c]pu_burn' || true" | paste -sd' ')
    if [[ $busy != "0 0" ]]; then
        echo "$h: GPU processes or a burn already running ($busy); skipping" >&2
        continue
    fi

    if [[ $MODE != gpu ]]; then
        ssh -o BatchMode=yes "$h" 'mkdir -p ~/burn && cat > ~/burn/cpu_burn.c' < "$HERE/cpu_burn.c"
        "${SSH[@]}" "$h" 'cd ~/burn && { [ cpu_burn -nt cpu_burn.c ] || gcc -O3 -march=native -fopenmp cpu_burn.c -o cpu_burn; }'
        # ssh -f: the remote side keeps no fds open, so ssh returns at once
        ssh -f -n -o BatchMode=yes "$h" \
            "cd ~/burn && OMP_PROC_BIND=spread OMP_PLACES=cores exec setsid ./cpu_burn $DURATION > ~/burn/cpu_burn.log 2>&1 < /dev/null"
    fi

    if [[ $MODE != cpu ]]; then
        "${SSH[@]}" "$h" '[ -x ~/gpu-burn/gpu_burn ] || {
            cd ~ && git clone -q https://github.com/wilicc/gpu-burn &&
            make -C gpu-burn COMPUTE=120 CUDAPATH=/usr/local/cuda-13.3 > ~/gpu-burn/build.log 2>&1; }'
        ssh -f -n -o BatchMode=yes "$h" \
            "cd ~/gpu-burn && exec setsid ./gpu_burn -tc $DURATION > ~/burn/gpu_burn.log 2>&1 < /dev/null"
    fi
    echo "$h: started ($MODE, ${DURATION}s)"
done

sleep 10
"$HERE/burn-status.sh" "${NODES[@]}"
