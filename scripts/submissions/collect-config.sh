#!/bin/bash
# Writes cert-N-configuration.txt for an HPL run, from facts read on the nodes.
#
#   PEAK_WATTS=... bash collect-config.sh 1     # in the run dir
#
# PEAK_WATTS = the highest wall power (PDU, nodes + switch) seen during the HPL run;
# nothing on the nodes knows it, so it has to be given. CLUSTER_NAME defaults to Team Phoenix.
# Everything else is detected; override any field with the variables below.
#   HOSTS (default cxl05,cxl07: the nodes HPL ran on), SYSTEM_MODEL, VENDOR,
#   INTERCONNECT, HPL_ORIGIN, ACCEL_NOTE
# BENCH=hplmxp describes an HPL-MxP run instead (GPUs used, the cores the ranks were
# pinned to, the NVIDIA binary); run it in that run's directory, where mxp-rank.sh
# records each rank's --cpu-affinity. Overrides: ACCEL_PER_NODE, ACCEL_FP64_CORES,
# CORES_USED.
set -eo pipefail

NUMBER=${1:-${NUMBER:-1}}
BENCH=${BENCH:-hpl}
HOSTS=${HOSTS:-cxl05,cxl07}
OUT=cert-${NUMBER}-configuration.txt
die() { echo "ERROR: $*" >&2; exit 1; }
[[ $BENCH == hpl || $BENCH == hplmxp ]] || die "BENCH must be hpl or hplmxp"
CLUSTER_NAME=${CLUSTER_NAME:-Team Phoenix}
[[ -n ${PEAK_WATTS:-} ]] || die "set PEAK_WATTS (peak wall power during the HPL run, incl. networking)"

# a query that finds nothing prints nothing (the fallbacks below handle it); under
# set -e a non-zero ssh would otherwise end the script silently
q() { ssh -o BatchMode=yes "$1" "$2" 2>/dev/null || true; }
same() {  # $1 = label, rest = one value per node -> the value, or "a (cxl05), b (cxl07)"
    local label=$1; shift
    if [[ $(printf '%s\n' "$@" | sort -u | wc -l) -eq 1 ]]; then echo "$1"; return; fi
    local vals=("$@") hosts out="" i
    IFS=, read -ra hosts <<<"$HOSTS"
    for i in "${!vals[@]}"; do out+="${out:+, }${vals[i]} (${hosts[i]})"; done
    echo "$out"
    echo "   note: $label differs between nodes" >&2
}

MODEL=() SOCK=() CPS=() MHZ=() MEM=() OS=() VEND=() PROD=() GPUS=()
for h in ${HOSTS//,/ }; do
    MODEL+=("$(q "$h" "lscpu | sed -n 's/^Model name: *//p'")")
    SOCK+=("$(q "$h" "lscpu | sed -n 's/^Socket(s): *//p'")")
    CPS+=("$(q "$h" "lscpu | sed -n 's/^Core(s) per socket: *//p'")")
    # base clock: sysfs if the driver exports it, else the part's nameplate below
    MHZ+=("$(q "$h" 'f=/sys/devices/system/cpu/cpu0/cpufreq/base_frequency; [ -r $f ] && echo $(( $(cat $f) / 1000 ))')")
    # DDR = NUMA nodes with CPUs; CXL expanders are CPU-less nodes
    MEM+=("$(q "$h" 'd=0; c=0; for n in /sys/devices/system/node/node[0-9]*; do k=$(awk "/MemTotal/ {print \$4}" $n/meminfo); if [ -n "$(cat $n/cpulist)" ]; then d=$((d+k)); else c=$((c+k)); fi; done; echo "$((d/1048576)) GiB DDR5 (+ $((c/1048576)) GiB CXL memory, not used by HPL)"')")
    OS+=("$(q "$h" '. /etc/os-release; echo "$PRETTY_NAME, kernel $(uname -r)"')")
    VEND+=("$(q "$h" 'sudo -n dmidecode -s system-manufacturer')")
    PROD+=("$(q "$h" 'sudo -n dmidecode -s system-product-name')")
    GPUS+=("$(q "$h" 'nvidia-smi --query-gpu=name --format=csv,noheader | sort | uniq -c | sed "s/^ *\([0-9]*\) /\1x /"')")
done
NNODES=${#MODEL[@]}
[[ -n ${MODEL[0]} ]] || die "couldn't read lscpu over ssh from ${HOSTS%%,*}"
for i in "${!MHZ[@]}"; do   # nameplate base clocks if sysfs has none
    if [[ -z ${MHZ[i]} ]]; then
        case ${MODEL[i]} in *9655*) MHZ[i]=2600 ;; *9355*) MHZ[i]=3550 ;; *) MHZ[i]=unknown ;; esac
    fi
done
CORES=0
for i in "${!SOCK[@]}"; do CORES=$((CORES + SOCK[i] * CPS[i])); done

GPU_DESC=$(same GPUs "${GPUS[@]}")
if [[ $BENCH == hplmxp ]]; then
    # cores the ranks were pinned to: sum the --cpu-affinity ranges of one node's ranks
    used=$(sed -n 's/.*--cpu-affinity \([0-9:,-]*\).*/\1/p' mxp-rank.sh 2>/dev/null | head -n 1 | tr ':,' '\n\n' |
           awk -F- 'NF { n += (NF == 2 ? $2 - $1 + 1 : 1) } END { print n + 0 }')
    ranks=$(sed -n 's/.*--gpu-affinity \([0-9:]*\).*/\1/p' mxp-rank.sh 2>/dev/null | head -n 1 | tr ':' '\n' | grep -c .)
    [[ ${used:-0} -gt 0 ]] || die "BENCH=hplmxp: no mxp-rank.sh with --cpu-affinity here (run in the HPL-MxP run dir) or set CORES_USED"
    F9="${ACCEL_NOTE:-$GPU_DESC per node, used by HPL-MxP: FP16 LU on the tensor cores, FP64 iterative refinement}"
    F10="${ACCEL_PER_NODE:-$GPU_DESC}"
    # GB202 (RTX PRO 6000 Blackwell): 188 SMs x 2 FP64 units = 376 (FP64 at 1/64 of FP32)
    F11="${ACCEL_FP64_CORES:-376 FP64 units per GPU (188 SMs x 2; HPL-MxP does its LU in FP16 on the tensor cores)}"
    F13="${CORES_USED:-$used cores per node ($ranks MPI ranks, one per GPU, each pinned to the NUMA node of its GPU; $((used * NNODES)) total)}"
    F17="${HPL_ORIGIN:-NVIDIA HPC-Benchmarks 26.02.04 prebuilt xhpl_mxp (cuda13, bare-metal hpl-mxp.sh), run with Open MPI 5.0.8 (built by the team) and system NCCL 2.31.2 with aws-ofi-nccl 1.22.0 over libfabric OPX; FP16 (--sloppy-type 2)}"
else
    F9="${ACCEL_NOTE:-None used (CPU-only HPL run; nodes also have $GPU_DESC, idle during HPL)}"
    F10="${ACCEL_PER_NODE:-0}"
    F11="${ACCEL_FP64_CORES:-N/A}"
    F13="${CORES_USED:-$(same "cores per node" $(for i in "${!SOCK[@]}"; do echo $((SOCK[i] * CPS[i])); done)) cores per node ($CORES total)}"
    F17="${HPL_ORIGIN:-AMD Zen HPL 2024_10_08 prebuilt binary from AMD (HPL 2.3, statically linked AOCL-BLIS), run with Open MPI 5.0.8 (built by the team) over libfabric OPX}"
fi

cat > "$OUT" <<EOF
1) Cluster Name: $CLUSTER_NAME
2) Model Name of the System: ${SYSTEM_MODEL:-$(same "system model" "${PROD[@]}")}
3) Vendor: ${VENDOR:-$(same vendor "${VEND[@]}")}
4) Number of compute nodes in the cluster: $NNODES nodes ($(sed 's/,/, /g' <<<"$HOSTS"))
5) Compute node processor name and model: $(same "CPU model" "${MODEL[@]}")
6) Sockets per compute node: $(same sockets "${SOCK[@]}")
7) Cores per socket: $(same "cores per socket" "${CPS[@]}")
8) Processor speed: $(same "base clock" "${MHZ[@]}") MHz (base)
9) Accelerator/Co-Processor: $F9
10) Number and type of accelerator(s)/co-processor(s) per node HPL was executed on: $F10
11) FP64 Cores Per Accelerator/Co-Processor that HPL was executed on: $F11
12) System peak power used in watts, including networking equipment: ${PEAK_WATTS}W
13) Number of compute node cores that HPL was executed on: $F13
14) Primary Operating System and version: $(same OS "${OS[@]}")
15) Primary high speed network interconnect: ${INTERCONNECT:-Cornelis Networks CN5000 Omni-Path 400G (OPX, libfabric 2.0 opx provider)}
16) Memory per Compute node: $(same memory "${MEM[@]}")
17) Origin of HPL binary: $F17
EOF
cat "$OUT"
