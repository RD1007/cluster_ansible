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
#
# Without Slurm, run it with bash from one of the nodes (mpirun over ssh on HOSTS,
# default cxl05,cxl07). Choose what to sweep:
#   NBS="256 384 448 512" DEPTHS="0 1" bash ...   # NB x DEPTH on the tuned layout (2x2, BCAST=7, 96 thr)
#   CONFIGS="4 96 1 96 2 2 7 1 384" bash ...      # explicit configs, ';'-separated
set -eo pipefail

AMD_HPL_DIR=${AMD_HPL_DIR:-$HOME/amd-hpl}
[ -x "$AMD_HPL_DIR/xhpl" ] || { echo "AMD xhpl not found at $AMD_HPL_DIR/xhpl" >&2; exit 1; }
cd "$AMD_HPL_DIR"

N=${N:-199680}
NB=${NB:-384}                        # default NB for configs that don't name one

if ! command -v module >/dev/null 2>&1; then
    for f in /etc/profile.d/lmod.sh /etc/profile.d/z00_lmod.sh /usr/share/lmod/lmod/init/bash; do
        [ -r "$f" ] && . "$f" && break
    done
fi
[ -r /etc/profile.d/z00-scc26-modulepath.sh ] && . /etc/profile.d/z00-scc26-modulepath.sh
module load openmpi/5.0.8 libfabric-cpu
MPI_PREFIX=$(dirname "$(dirname "$(command -v mpirun)")")
# PRRTE/external PMIx rewrites Open MPI's component path (CLAUDE.md): pin it
if [ -z "${OMPI_MCA_mca_base_component_path:-}" ] && [ -d "$MPI_PREFIX/lib/openmpi" ]; then
    export OMPI_MCA_mca_base_component_path=$MPI_PREFIX/lib/openmpi
fi

# Inside Slurm, mpirun uses the allocation. Otherwise ranks go to HOSTS over ssh, which
# passes no environment: forward the module's MPI/fabric settings explicitly.
# pam_slurm_adopt exports only SLURM_JOB_ID into an ssh session; a real job step has the nodelist
if [ -n "${SLURM_JOB_NODELIST:-}" ]; then
    NNODES=$SLURM_NNODES
    JOB=$SLURM_JOB_ID
    LAUNCH=()
else
    HOSTS=${HOSTS:-cxl05,cxl07}
    NNODES=$(tr ',' '\n' <<< "$HOSTS" | grep -c .)
    JOB=$(date +%Y%m%d-%H%M%S)
    LAUNCH=(--prefix "$MPI_PREFIX" -x PATH -x LD_LIBRARY_PATH)
    for v in $(compgen -e | grep -E '^(OMPI_MCA_|FI_)'); do LAUNCH+=(-x "$v"); done
fi
hosts_arg() {  # $1 = ranks per node -> mpirun -H list (nothing under Slurm)
    [ -n "${SLURM_JOB_NODELIST:-}" ] || printf -- '-H %s' "$(sed "s/,/:$1,/g; s/\$/:$1/" <<< "$HOSTS")"
}

cat > dmap.sh <<'EOF'
#!/bin/bash
exec numactl --localalloc "$@"
EOF
chmod +x dmap.sh

SUM=sweep-summary-${JOB}.txt
: > "$SUM"

# config: ranks threads ppr(per socket) pe P Q bcast depth [nb]
if [ -n "${CONFIGS:-}" ]; then
  IFS=';' read -ra CONFIGS <<< "$CONFIGS"
elif [ -n "${NBS:-}${DEPTHS:-}" ]; then
  CONFIGS=()
  for nb in ${NBS:-$NB}; do
    for dp in ${DEPTHS:-1}; do CONFIGS+=("4 96 1 96 2 2 7 $dp $nb"); done
  done
else
  CONFIGS=(
    "4 96 1 96 2 2 7 1"
    "4 96 1 96 2 2 6 1"
    "4 96 1 96 2 2 6 2"
    "4 96 1 96 2 2 4 1"
    "8 48 2 48 2 4 6 1"
    "8 48 2 48 2 4 7 1"
  )
fi
echo "== $NNODES nodes, N=$N, ${#CONFIGS[@]} configs, summary $AMD_HPL_DIR/$SUM =="

for cfg in "${CONFIGS[@]}"; do
  read -r RANKS TH PPR PE P Q BC DP CNB <<< "$cfg"
  CNB=${CNB:-$NB}
  tag="r${RANKS}_${P}x${Q}_bc${BC}_d${DP}_t${TH}_nb${CNB}"
  echo "=================== $tag ==================="
  cat > HPL.dat <<DAT
HPLinpack benchmark input file
sweep $tag
HPL.out
6
1
${N}
1
${CNB}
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
  # shellcheck disable=SC2046  # hosts_arg is an option list
  if mpirun "${LAUNCH[@]}" $(hosts_arg $((RANKS / NNODES))) -np "${RANKS}" --map-by "ppr:${PPR}:socket:PE=${PE}" --bind-to core \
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
