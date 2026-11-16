#!/bin/bash
# Writes cert-N-configuration.txt for an HPL run, from facts read on the nodes.
#
#   CLUSTER_NAME=... PEAK_WATTS=... bash collect-config.sh 1     # in the run dir
#
# PEAK_WATTS = the highest wall power (PDU, nodes + switch) seen during the HPL run;
# nothing on the nodes knows it, so it has to be given. Same for CLUSTER_NAME.
# Everything else is detected; override any field with the variables below.
#   HOSTS (default cxl05,cxl07: the nodes HPL ran on), SYSTEM_MODEL, VENDOR,
#   INTERCONNECT, HPL_ORIGIN, ACCEL_NOTE
set -eo pipefail

NUMBER=${1:-${NUMBER:-1}}
HOSTS=${HOSTS:-cxl05,cxl07}
OUT=cert-${NUMBER}-configuration.txt
die() { echo "ERROR: $*" >&2; exit 1; }
[[ -n ${CLUSTER_NAME:-} ]] || die "set CLUSTER_NAME"
[[ -n ${PEAK_WATTS:-} ]] || die "set PEAK_WATTS (peak wall power during the HPL run, incl. networking)"

q() { ssh -o BatchMode=yes "$1" "$2" 2>/dev/null; }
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

cat > "$OUT" <<EOF
1) Cluster Name: $CLUSTER_NAME
2) Model Name of the System: ${SYSTEM_MODEL:-$(same "system model" "${PROD[@]}")}
3) Vendor: ${VENDOR:-$(same vendor "${VEND[@]}")}
4) Number of compute nodes in the cluster: $NNODES nodes ($(sed 's/,/, /g' <<<"$HOSTS"))
5) Compute node processor name and model: $(same "CPU model" "${MODEL[@]}")
6) Sockets per compute node: $(same sockets "${SOCK[@]}")
7) Cores per socket: $(same "cores per socket" "${CPS[@]}")
8) Processor speed: $(same "base clock" "${MHZ[@]}") MHz (base)
9) Accelerator/Co-Processor: ${ACCEL_NOTE:-None used (CPU-only HPL run; nodes also have $(same GPUs "${GPUS[@]}"), idle during HPL)}
10) Number and type of accelerator(s)/co-processor(s) per node HPL was executed on: 0
11) FP64 Cores Per Accelerator/Co-Processor that HPL was executed on: N/A
12) System peak power used in watts, including networking equipment: ${PEAK_WATTS}W
13) Number of compute node cores that HPL was executed on: $(same "cores per node" $(for i in "${!SOCK[@]}"; do echo $((SOCK[i] * CPS[i])); done)) cores per node ($CORES total)
14) Primary Operating System and version: $(same OS "${OS[@]}")
15) Primary high speed network interconnect: ${INTERCONNECT:-Cornelis Networks CN5000 Omni-Path 400G (OPX, libfabric 2.0 opx provider)}
16) Memory per Compute node: $(same memory "${MEM[@]}")
17) Origin of HPL binary: ${HPL_ORIGIN:-AMD Zen HPL 2024_10_08 prebuilt binary from AMD (HPL 2.3, statically linked AOCL-BLIS), run with Open MPI 5.0.8 (built by the team) over libfabric OPX}
EOF
cat "$OUT"
