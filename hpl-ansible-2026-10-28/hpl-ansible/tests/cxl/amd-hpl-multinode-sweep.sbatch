#!/bin/bash
#SBATCH -J amd-hpl-mn-sweep
#SBATCH -A phoenix
#SBATCH -p compute
#SBATCH -q normal
#SBATCH -N 2
#SBATCH --exclusive
#SBATCH --mem=0
#SBATCH -t 01:00:00
#SBATCH -o %x-%j.out
#
# Inter-node tuning sweep for AMD Zen HPL (cxl05+cxl07) over opx. Fixed N (multiple of
# NB*lcm(P,Q) for every grid tested) varies rank layout / grid / BCAST / DEPTH, since those
# dominate multi-node performance. Append-only summary. See docs/17-multinode-hpl.md.
#
# How the winning config was found (job 47, N=199680):
#   r4_2x2_bc7_d1_t96 -> 24,136   (WINNER: hybrid ShMem/Ibcast; rows are intra-node)
#   r4_2x2_bc6_d1_t96 -> 22,019   (non-blocking Ibcast)
#   r4_2x2_bc4_d1_t96 -> 21,309   (long)
#   r8_2x4_bc6_d1_t48 -> 21,584   (more ranks / 48-thread: worse)
#   r4_2x2_bc6_d2_t96 -> 20,691   (DEPTH=2 hurts)
#   r4_2x2_bc2_d1     -> ~18,050  (default 2ring baseline: 68% scaling)
#   AMD_HPL_DIR=/shared/home/$USER/amd-hpl sbatch tests/cxl/amd-hpl-multinode-sweep.sbatch
set -eo pipefail

AMD_HPL_DIR=${AMD_HPL_DIR:-$HOME/amd-hpl}
[ -x "$AMD_HPL_DIR/xhpl" ] || { echo "AMD xhpl not found at $AMD_HPL_DIR/xhpl" >&2; exit 1; }
cd "$AMD_HPL_DIR"

N=${N:-199680}
NB=384

if ! command -v module >/dev/null 2>&1; then
    for f in /etc/profile.d/lmod.sh /etc/profile.d/z00_lmod.sh /usr/share/lmod/lmod/init/bash; do
        [ -r "$f" ] && . "$f" && break
    done
fi
[ -r /etc/profile.d/z00-scc26-modulepath.sh ] && . /etc/profile.d/z00-scc26-modulepath.sh
module load openmpi/5.0.8 libfabric-cpu

cat > dmap.sh <<'EOF'
#!/bin/bash
exec numactl --localalloc "$@"
EOF
chmod +x dmap.sh

SUM=sweep-summary-${SLURM_JOB_ID}.txt
: > "$SUM"

# config: ranks threads ppr(per socket) pe P Q bcast depth
CONFIGS=(
  "4 96 1 96 2 2 7 1"
  "4 96 1 96 2 2 6 1"
  "4 96 1 96 2 2 6 2"
  "4 96 1 96 2 2 4 1"
  "8 48 2 48 2 4 6 1"
  "8 48 2 48 2 4 7 1"
)

for cfg in "${CONFIGS[@]}"; do
  read -r RANKS TH PPR PE P Q BC DP <<< "$cfg"
  tag="r${RANKS}_${P}x${Q}_bc${BC}_d${DP}_t${TH}"
  echo "=================== $tag ==================="
  cat > HPL.dat <<DAT
HPLinpack benchmark input file
sweep $tag
HPL.out
6
1
${N}
1
${NB}
0
1
${P}
${Q}
16.0
1
1
1
4
1
2
1
2
1
${BC}
1
${DP}
2
64
0
0
1
8
DAT
  log="sweep-${tag}.log"
  if mpirun -np "${RANKS}" --map-by "ppr:${PPR}:socket:PE=${PE}" --bind-to core \
        -x OMP_NUM_THREADS="${TH}" -x OMP_PROC_BIND=close -x OMP_PLACES=cores \
        ./dmap.sh ./xhpl -f HPL.dat > "$log" 2>&1; then
    line=$(grep -aE '^W[RC]' "$log" | tail -1)
    chk=$(grep -aoE 'PASSED|FAILED' "$log" | tail -1)
    printf '%-28s %s  [%s]\n' "$tag" "$line" "${chk:-NORESULT}" | tee -a "$SUM"
  else
    printf '%-28s RUN-FAILED (rc=%d)\n' "$tag" "$?" | tee -a "$SUM"
  fi
done

echo "================= SWEEP SUMMARY ================="
cat "$SUM"
