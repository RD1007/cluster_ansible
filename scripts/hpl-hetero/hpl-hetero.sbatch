#!/bin/bash
#SBATCH -J hpl-hetero
#SBATCH -N 2
#SBATCH -w cxl07,cxl09
#SBATCH --exclusive
#SBATCH -t 02:00:00
#SBATCH -o hpl-hetero-%j.out
#
# CPU HPL across nodes with different CPUs (the cluster: nodes 1-2 2x EPYC 9655,
# node 3 2x EPYC 9355), native build from scripts/hpl-hetero/install.sh, no
# container. Same idea as hpl-ansible's multinode.yml with hpl_multi_cpu_hetero:
# HPL gives every rank the same share of the matrix, so ranks are sized to be about
# equally fast: THREADS cores per rank on the fastest node, fewer on nodes with
# faster cores, as many whole ranks per socket as fit. Each node can run a
# different number of ranks (srun --distribution=arbitrary from a host file); each
# rank pins itself to its own cores and to DDR (never CXL).
#
#   sbatch scripts/hpl-hetero/hpl-hetero.sbatch                  # cxl07 + cxl09, full-memory N
#   NS=200000 NBS="224 256" sbatch scripts/hpl-hetero/hpl-hetero.sbatch
#   sbatch -N 1 -w cxl09 scripts/hpl-hetero/hpl-hetero.sbatch    # one node: its rate
#   sbatch -N 3 -w cxl05,cxl07,cxl09 scripts/hpl-hetero/hpl-hetero.sbatch   # all three
#   RATES=cxl07=11800,cxl09=6100 sbatch ...                      # measured rates
#   DRY_RUN=1 sbatch ...                                         # plan only, no HPL
#
# Without Slurm (the CXL nodes today: Slurm marks them inval), run it with bash from
# one of the nodes, in a checkout every node can see (/projects, not the local ~).
# Ranks then start with mpirun over ssh; HOSTS (default cxl07,cxl09) picks the nodes:
#   bash scripts/hpl-hetero/hpl-hetero.sbatch
#   HOSTS=cxl09 bash ...                    # one node: its rate
#   HOSTS=cxl05,cxl07,cxl09 bash ...        # all three
#
# The split comes from each node's GFLOPS. By default that's its peak (cores x base
# GHz x flops/cycle); real all-core clocks under the cTDP caps differ, so run each
# CPU type alone first (-N 1, same THREADS) and pass the results as RATES.
#
# Tested on PACE (2026-11-16, job 15716929): 3 nodes x 8 cores, one node given half
# the rate (RATES), so 4+4+2 ranks with 2/2/3 threads; NET=ucx, Open MPI 4.1.8,
# OpenBLAS: 1.20 TFLOPS, residuals PASSED. (PACE's openmpi/5.0.9 has a UCX without
# InfiniBand: pml ucx can't start there, and the preflight stops the job.)
#
# Settings (environment variables):
#   HPL_PREFIX  install dir (default /apps/hpl/2.3-blis)
#   NET         opx (default; Omni-Path, Open MPI cm + libfabric opx), ucx (InfiniBand,
#               PACE) or tcp (only on purpose). opx and ucx never fall back to TCP.
#   THREADS     cores per rank on the fastest node (default: cores per L3 = one CCD;
#               4 = half a CCD won single-node on the 9655s)
#   RATES       host=GFLOPS,... per node (default: 0.75 x peak from the CPU model)
#   RANK_MAP    host=ranks:threads,... to set the split yourself
#   NS NBS GRIDS  HPL sizes (default: N for MEM_FRAC of DDR, NB 256, squarest grid)
#   MEM_FRAC    share of (DDR - RESERVE_GIB) per node for the matrix (default 0.80)
#   HPL_DAT     your own HPL.dat (its P x Q must equal the ranks)
#   PREFLIGHT   1 (default): a few-second HPL on all ranks first, to catch MPI trouble
#   SRUN_EXTRA  extra srun options for the HPL steps (Slurm)
#   HOSTS       comma-separated nodes, as `hostname -s` prints them (no Slurm only)
#   MPIRUN_EXTRA  extra mpirun options for the HPL steps (no Slurm only)
set -euo pipefail

HPL_PREFIX=${HPL_PREFIX:-/apps/hpl/2.3-blis}
NET=${NET:-opx}
NBS=${NBS:-256}
MEM_FRAC=${MEM_FRAC:-0.80}
RESERVE_GIB=${RESERVE_GIB:-32}
LIBFABRIC_CPU=${LIBFABRIC_CPU:-/apps/libfabric-nocuda/lib}
PREFLIGHT=${PREFLIGHT:-1}
DRY_RUN=${DRY_RUN:-0}
SRUN_EXTRA=${SRUN_EXTRA:-}
MPIRUN_EXTRA=${MPIRUN_EXTRA:-}
export NBS MEM_FRAC RESERVE_GIB          # read by the planner below

die() { echo "ERROR: $*" >&2; exit 1; }
# Inside a Slurm job: srun. Otherwise: mpirun over ssh on HOSTS.
# pam_slurm_adopt exports only SLURM_JOB_ID into an ssh session; a real job step has the nodelist
if [[ -n ${SLURM_JOB_NODELIST:-} ]]; then
    LAUNCH=srun
    NODES=$SLURM_JOB_NUM_NODES
    JOB=$SLURM_JOB_ID
else
    LAUNCH=mpirun
    HOSTS=${HOSTS:-cxl07,cxl09}
    NODES=$(tr ',' '\n' <<<"$HOSTS" | grep -c .)
    JOB=$(date +%Y%m%d-%H%M%S)
fi

SUBMIT=${SLURM_SUBMIT_DIR:-$PWD}
REPO=$(git -C "$SUBMIT" rev-parse --show-toplevel 2>/dev/null || echo "$SUBMIT")
HPLGEN=$REPO/hpl-ansible/tools/hplgen.py
OUT=$SUBMIT/results/hpl-hetero-$JOB
[[ -f $HPLGEN ]] || die "no $HPLGEN: submit from the cluster_ansible checkout"
mkdir -p "$OUT"

# --- environment: binary, MPI, network --------------------------------------------------
[[ -r $HPL_PREFIX/env.sh ]] || die "no $HPL_PREFIX/env.sh: run scripts/hpl-hetero/install.sh"
# shellcheck disable=SC1091
source "$HPL_PREFIX/env.sh"
XHPL=$HPL_PREFIX/bin/xhpl
MPI_PREFIX=$(dirname "$(dirname "$(command -v mpirun)")")
# PRRTE/external PMIx rewrites Open MPI's component path (CLAUDE.md): pin it
if [[ -z ${OMPI_MCA_mca_base_component_path:-} && -d $MPI_PREFIX/lib/openmpi ]]; then
    export OMPI_MCA_mca_base_component_path=$MPI_PREFIX/lib/openmpi
fi

# Only NET=tcp may carry HPL's data over TCP: the others name the transport, so
# one that can't start fails the run instead of falling back.
for v in OMPI_MCA_btl OMPI_MCA_pml OMPI_MCA_mtl FI_PROVIDER UCX_TLS; do
    if [[ $NET != tcp && ${!v:-} == *tcp* && ${!v:-} != ^* ]]; then
        die "$v=${!v} would use TCP; unset it or set NET=tcp on purpose"
    fi
done
case $NET in
    opx)
        export OMPI_MCA_pml=cm OMPI_MCA_mtl=ofi OMPI_MCA_mtl_ofi_provider_include=opx FI_PROVIDER=opx
        # the vendor libfabric is CUDA-built and aborts without a GPU in the job
        # (docs/16-mpi-fabric.md): CPU runs load the build without CUDA first
        [[ -d $LIBFABRIC_CPU ]] || die "no CUDA-free libfabric at LIBFABRIC_CPU=$LIBFABRIC_CPU (roles/libfabric_cpu)"
        export LD_LIBRARY_PATH=$LIBFABRIC_CPU:$LD_LIBRARY_PATH ;;
    ucx) export OMPI_MCA_pml=ucx UCX_TLS=^tcp ;;
    tcp)  # shared memory is "sm" in Open MPI 5, "vader" in 4
        sm=vader; ompi_info 2>/dev/null | grep -q 'MCA btl: sm ' && sm=sm
        export OMPI_MCA_pml=ob1 OMPI_MCA_btl=self,$sm,tcp ;;
    *) die "NET must be opx, ucx or tcp" ;;
esac
echo "== network $NET: $(env | grep -E '^(OMPI_MCA_|FI_PROVIDER|UCX_TLS)' | sort | tr '\n' ' ')"

# srun steps must not inherit the batch's task layout; each step sets its own
unset SLURM_NTASKS SLURM_NPROCS SLURM_NTASKS_PER_NODE SLURM_TASKS_PER_NODE SLURM_CPUS_PER_TASK \
      SRUN_CPUS_PER_TASK SLURM_NTASKS_PER_SOCKET SLURM_TRES_PER_TASK

# --- probe every node -----------------------------------------------------------------
# Cores, sockets, CCD size, DDR, base clock, and whether the binary and this
# directory are there. One line of JSON per node.
cat > "$OUT/probe.py" <<'PY'
import glob, json, os, re, subprocess, sys
xhpl, out = sys.argv[1], sys.argv[2]
def read(p, d=""):
    try:
        return open(p).read().strip()
    except OSError:
        return d
def cpulist(s):
    r = []
    for part in filter(None, s.split(",")):
        a, _, b = part.partition("-")
        r.extend(range(int(a), int(b or a) + 1))
    return r
allowed = sorted(os.sched_getaffinity(0))
cores = {}                                      # (socket, core) -> first hw thread
for c in allowed:
    t = "/sys/devices/system/cpu/cpu%d/topology/" % c
    cores.setdefault((int(read(t + "physical_package_id", "0")), int(read(t + "core_id", str(c)))), c)
sockets = sorted({s for s, _ in cores})
per_socket = min(sum(1 for s, _ in cores if s == k) for k in sockets)
l3 = cpulist(read("/sys/devices/system/cpu/cpu%d/cache/index3/shared_cpu_list" % allowed[0]))
l3_cores = len({k for k, c in cores.items() if c in l3}) or per_socket
ddr_kib = 0
for n in glob.glob("/sys/devices/system/node/node[0-9]*"):
    if read(n + "/cpulist"):                    # CXL nodes have no CPUs
        m = re.search(r"MemTotal:\s+(\d+) kB", read(n + "/meminfo"))
        ddr_kib += int(m.group(1)) if m else 0
# a job that doesn't hold the whole node may have a memory limit (cgroup v2)
cg = read("/proc/self/cgroup").rpartition("::")[2]
while cg:
    lim = read("/sys/fs/cgroup%s/memory.max" % cg)
    if lim.isdigit():
        ddr_kib = min(ddr_kib, int(lim) // 1024)
    cg = cg.rpartition("/")[0]
info = open("/proc/cpuinfo").read()
model = re.search(r"model name\s*:\s*(.*)", info).group(1).strip()
flags = re.search(r"flags\s*:\s*(.*)", info).group(1).split()
# base clock: known parts, then sysfs, then the model name, then lscpu's max
known = {"EPYC 9655": 2.6, "EPYC 9355": 3.55}
ghz = next((g for k, g in known.items() if k in model), None)
if ghz is None and read("/sys/devices/system/cpu/cpu0/cpufreq/base_frequency"):
    ghz = int(read("/sys/devices/system/cpu/cpu0/cpufreq/base_frequency")) / 1e6
if ghz is None:
    m = re.search(r"@\s*([\d.]+)\s*GHz", model)
    ghz = float(m.group(1)) if m else None
if ghz is None:
    m = re.search(r"CPU max MHz:\s*([\d.]+)", subprocess.run(["lscpu"], capture_output=True, text=True).stdout)
    ghz = float(m.group(1)) / 1000 if m else 2.0
fpc = 32 if "avx512f" in flags else 16 if "fma" in flags else 8
ldd = subprocess.run(["ldd", xhpl], capture_output=True, text=True)
host = os.environ.get("SLURMD_NODENAME") or os.uname().nodename.split(".")[0]
print(json.dumps({
    "host": host, "model": model, "sockets": len(sockets), "cores_per_socket": per_socket,
    "l3_cores": l3_cores, "ddr_gib": round(ddr_kib / 2**20, 1), "base_ghz": ghz,
    "peak_gflops": round(len(sockets) * per_socket * ghz * fpc, 1),
    "xhpl_missing": "" if ldd.returncode == 0 and "not found" not in ldd.stdout
                    else (ldd.stdout + ldd.stderr).strip()[-300:],
    "out_visible": os.path.isdir(out),
    "numactl": subprocess.run(["sh", "-c", "command -v numactl"], capture_output=True).returncode == 0,
}))
PY
echo "== probing $NODES node(s)"
if [[ $LAUNCH == srun ]]; then
    srun -N "$NODES" --ntasks-per-node=1 --whole python3 "$OUT/probe.py" "$XHPL" "$OUT" > "$OUT/nodes.jsonl" \
        || die "probe failed on some node"
else
    mpirun --prefix "$MPI_PREFIX" -np "$NODES" -H "$(sed 's/,/:1,/g; s/$/:1/' <<<"$HOSTS")" \
        --map-by slot --bind-to none -x PATH -x LD_LIBRARY_PATH \
        python3 "$OUT/probe.py" "$XHPL" "$OUT" > "$OUT/nodes.jsonl" \
        || die "probe failed on some node (mpirun over ssh to $HOSTS)"
fi
python3 - "$OUT/nodes.jsonl" <<'PY' || die "node checks failed (above)"
import json, sys
bad = 0
for line in open(sys.argv[1]):
    n = json.loads(line)
    print("   %-16s %s: %d x %d cores, %d per L3, %.0f GiB DDR, %.2f GHz base, peak %.0f GFLOPS%s"
          % (n["host"], n["model"], n["sockets"], n["cores_per_socket"], n["l3_cores"],
             n["ddr_gib"], n["base_ghz"], n["peak_gflops"], "" if n["numactl"] else ", no numactl (taskset)"))
    if n["xhpl_missing"]:
        print("ERROR %s: xhpl doesn't load: %s" % (n["host"], n["xhpl_missing"])); bad = 1
    if not n["out_visible"]:
        print("ERROR %s: can't see the results dir (needs a shared filesystem: run from a"
              " checkout under /projects, not the node-local ~)" % n["host"]); bad = 1
sys.exit(bad)
PY

# --- plan: ranks per node, N, grids, HPL.dat -----------------------------------------------
PLAN=$(python3 - "$HPLGEN" "$OUT" <<'PY'
import json, os, shlex, sys
sys.path.insert(0, os.path.dirname(sys.argv[1]))
import hplgen as g
out = sys.argv[2]
env = os.environ.get
nodes = [json.loads(l) for l in open(os.path.join(out, "nodes.jsonl"))]
hosts = [n["host"] for n in nodes]
# default: peak x 0.75 (only the ratio sets the split; the 0.75 is for the time estimate)
rates = {n["host"]: round(n["peak_gflops"] * 0.75, 1) for n in nodes}
if env("RATES"):
    for e in env("RATES").split(","):
        h, _, r = e.partition("=")
        if h not in rates:
            sys.exit("RATES names %s, not in this job (%s)" % (h, ",".join(hosts)))
        rates[h] = float(r)
lead = max(hosts, key=lambda h: rates[h])         # fastest node keeps THREADS per rank
ln = next(n for n in nodes if n["host"] == lead)
threads = int(env("THREADS") or ln["l3_cores"])
info = {"launcher": lead, "hosts": {
    n["host"]: {"cores": n["sockets"] * n["cores_per_socket"], "sockets": n["sockets"],
                "rate": rates[n["host"]], "mem_gib": n["ddr_gib"] - float(env("RESERVE_GIB"))}
    for n in nodes}}
if env("RANK_MAP"):
    split = {}
    for e in env("RANK_MAP").split(","):
        h, _, v = e.partition("=")
        r, _, t = v.partition(":")
        split[h] = [int(r), int(t)]
    if sorted(split) != sorted(hosts):
        sys.exit("RANK_MAP must name every node of the job: %s" % ",".join(hosts))
    hi = info["hosts"]
    rank_rate = min(hi[h]["rate"] * split[h][1] / hi[h]["cores"] for h in hosts)
else:
    split, rank_rate = g.hetero_split(info, hosts, threads)
for h in hosts:
    if split[h][0] < 1:
        sys.exit("%s gets no ranks of %d threads (%d cores per socket): lower THREADS or set RANK_MAP"
                 % (h, split[h][1], info["hosts"][h]["cores"] // info["hosts"][h]["sockets"]))
    if split[h][0] * split[h][1] > info["hosts"][h]["cores"]:
        sys.exit("%s: %d ranks x %d threads > %d cores" % (h, split[h][0], split[h][1], info["hosts"][h]["cores"]))
ranks = sum(split[h][0] for h in hosts)
nbs = [int(x) for x in env("NBS").split()]
# every rank holds the same share of the matrix: the node with the least memory per rank sets N
per_rank = min(info["hosts"][h]["mem_gib"] / split[h][0] for h in hosts) * g.GIB
ns = [int(x) for x in (env("NS") or "").split()] or \
     [g.n_for_bytes(per_rank * ranks * float(env("MEM_FRAC")), max(nbs))]
if env("GRIDS"):
    grids = [[int(x) for x in s.split("x")] for s in env("GRIDS").split()]
else:
    grids = [list(x) for x in g.grids(ranks, limit=1)]
for p, q in grids:
    if p * q != ranks:
        sys.exit("grid %dx%d != %d ranks" % (p, q, ranks))
est = rank_rate * ranks
rank_map = ",".join("%s=%d:%d" % (h, split[h][0], split[h][1]) for h in hosts)
dat = env("HPL_DAT")
if dat:
    text = open(dat).read()
else:
    text = g.hpl_dat("hpl-hetero " + rank_map, ns, nbs, grids, dict(g.FINE_DEFAULTS))
os.makedirs(os.path.join(out, "run"), exist_ok=True)
open(os.path.join(out, "run", "HPL.dat"), "w").write(text)
# preflight: a few seconds on every rank, same grid and NB
pre_n = g.n_for_seconds(5, est, nbs[0])
os.makedirs(os.path.join(out, "preflight"), exist_ok=True)
open(os.path.join(out, "preflight", "HPL.dat"), "w").write(
    g.hpl_dat("hpl-hetero preflight", [pre_n], nbs[:1], grids[:1], dict(g.FINE_DEFAULTS)))
with open(os.path.join(out, "hostfile"), "w") as f:     # line i = host of rank i
    for h in hosts:
        f.write((h + "\n") * split[h][0])
plan = {"rank_map": rank_map, "ranks": ranks, "lead": lead, "threads": threads,
        "rates": rates, "ns": ns, "nbs": nbs, "grids": grids, "est_gflops": est,
        "est_min": sum(g.hpl_seconds(n, est) for n in ns) * len(nbs) * len(grids) / 60,
        "hpl_dat": dat or "generated"}
json.dump(plan, open(os.path.join(out, "plan.json"), "w"), indent=2)
for k in ("rank_map", "ranks", "est_gflops", "est_min"):
    print("%s=%s" % (k.upper(), shlex.quote(str(round(plan[k], 1) if isinstance(plan[k], float) else plan[k]))))
print("SUMMARY=%s" % shlex.quote("N %s, NB %s, grids %s, HPL.dat %s" % (
    " ".join(map(str, ns)), " ".join(map(str, nbs)), " ".join("%dx%d" % tuple(x) for x in grids), plan["hpl_dat"])))
# mpirun -H with --map-by slot: same rank order as the host file
print("MPI_HOSTS=%s" % shlex.quote(",".join("%s:%d" % (h, split[h][0]) for h in hosts)))
PY
) || die "planning failed"
eval "$PLAN"
echo "== HPL_RANK_MAP=$RANK_MAP (host=ranks:threads), $RANKS ranks"
echo "== $SUMMARY"
echo "== rates (GFLOPS): $(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["rates"])' "$OUT/plan.json")${RATES:+ (from RATES)}"
echo "== estimate: ~$EST_GFLOPS GFLOPS (slowest rank x ranks), ~$EST_MIN min"

# --- rank wrapper ------------------------------------------------------------------------
cat > "$OUT/rank.sh" <<EOF
#!/bin/bash
# One HPL rank. This node's ranks and threads come from HPL_RANK_MAP, this rank's
# cores from its place on the node (SLURM_LOCALID under srun, Open MPI's local rank
# under mpirun).
set -euo pipefail
cd "\$HPL_RUN_DIR"
LOCAL=\${SLURM_LOCALID:-\${OMPI_COMM_WORLD_LOCAL_RANK:-}}
if [[ -z \$LOCAL ]]; then echo "rank.sh: no SLURM_LOCALID or OMPI_COMM_WORLD_LOCAL_RANK" >&2; exit 1; fi
me=\${SLURMD_NODENAME:-\$(hostname -s)}
N="" T=""
for e in \${HPL_RANK_MAP//,/ }; do
    if [[ \${e%%=*} == "\$me" ]]; then v=\${e#*=}; N=\${v%%:*}; T=\${v##*:}; fi
done
if [[ -z \$T ]]; then echo "rank.sh: \$me is not in HPL_RANK_MAP=\$HPL_RANK_MAP" >&2; exit 1; fi
CPUS=\$(python3 $HPLGEN rank-cpus --threads "\$T" --index "\$LOCAL" --ranks "\$N")
if [[ \${HPL_VERBOSE:-0} == 1 ]]; then echo "rank \${SLURM_PROCID:-\${OMPI_COMM_WORLD_RANK:-?}} on \$me: cores \$CPUS" >&2; fi
export OMP_NUM_THREADS=\$T BLIS_NUM_THREADS=\$T OPENBLAS_NUM_THREADS=\$T
export OMP_PROC_BIND=close OMP_PLACES=cores
if command -v numactl >/dev/null; then
    DDR=\$(python3 $HPLGEN ddr-nodes)       # NUMA nodes with CPUs: DDR, not CXL
    exec numactl --physcpubind="\$CPUS" \${DDR:+--membind="\$DDR"} $XHPL
fi
exec taskset -c "\$CPUS" $XHPL
EOF
chmod +x "$OUT/rank.sh"

[[ $DRY_RUN == 1 ]] && { echo "== DRY_RUN: plan in $OUT (plan.json, hostfile, run/HPL.dat)"; exit 0; }

# --- runs --------------------------------------------------------------------------------
export HPL_RANK_MAP=$RANK_MAP
hpl() {  # $1 = run dir (HPL.dat there, log to $1/hpl.log), $2 = time limit in minutes (optional)
    local dir=$1 limit=${2:-}
    export HPL_RUN_DIR=$dir
    if [[ $LAUNCH == srun ]]; then
        # one line per rank in the host file: --distribution=arbitrary puts rank i on
        # line i's host; --whole gives the step all of the job's cores, rank.sh binds
        # SRUN_EXTRA is an option list: split on purpose
        # shellcheck disable=SC2086
        SLURM_HOSTFILE=$OUT/hostfile srun --mpi=pmix --ntasks="$RANKS" \
            --distribution=arbitrary --whole --cpu-bind=none --kill-on-bad-exit=1 \
            ${limit:+--time=$limit} $SRUN_EXTRA \
            bash "$OUT/rank.sh" > "$dir/hpl.log" 2>&1
    else
        # -H host:ranks in plan order + --map-by slot = the host file's rank order.
        # mpirun forwards nothing by default over ssh: pass MPI/fabric/HPL settings.
        local fwd=(-x PATH -x LD_LIBRARY_PATH) v
        for v in $(compgen -e | grep -E '^(OMPI_MCA_|FI_|UCX_|HPL_|BLIS_|OPENBLAS_)'); do fwd+=(-x "$v"); done
        # shellcheck disable=SC2086
        mpirun --prefix "$MPI_PREFIX" -np "$RANKS" -H "$MPI_HOSTS" --map-by slot --bind-to none \
            ${limit:+--timeout $((limit * 60))} "${fwd[@]}" $MPIRUN_EXTRA \
            bash "$OUT/rank.sh" > "$dir/hpl.log" 2>&1
    fi
}
results() { grep -E '^W[RC][0-9]' "$1" || true; }

if [[ $PREFLIGHT == 1 ]]; then
    echo "== preflight ($(date +%T)): all $RANKS ranks, a few seconds"
    rc=0; hpl "$OUT/preflight" 10 || rc=$?     # a hang costs 10 min, not the job
    results "$OUT/preflight/hpl.log"
    if [[ $rc -ne 0 ]] || ! grep -q PASSED "$OUT/preflight/hpl.log"; then
        tail -30 "$OUT/preflight/hpl.log"
        # an MPI transport that can't start often exits 1 with no message at all
        echo "hint: nothing from HPL usually means MPI's transport didn't start. Check with" \
             "OMPI_MCA_pml_ucx_verbose=10 (ucx) or FI_LOG_LEVEL=warn (opx), and" \
             "ompi_info | grep -E 'pml|mtl'. NET=tcp tells whether the rest works." >&2
        die "preflight failed (rc=$rc): log $OUT/preflight/hpl.log"
    fi
fi

echo "== HPL ($(date +%T))"
rc=0; hpl "$OUT/run" || rc=$?
{
    echo "### $JOB  HPL_RANK_MAP=$RANK_MAP  NET=$NET  rc=$rc"
    results "$OUT/run/hpl.log"
    echo "residual checks: $(grep -c PASSED "$OUT/run/hpl.log" || true) passed, $(grep -c FAILED "$OUT/run/hpl.log" || true) failed"
    best=$(results "$OUT/run/hpl.log" | sort -k7 -g | tail -1)
    if [[ -n $best ]]; then
        echo "best: $(awk '{printf "%.2f TFLOPS  N=%s NB=%s %sx%s  %ss", $7/1000, $2, $3, $4, $5, $6}' <<<"$best")"
    fi
} | tee "$OUT/summary.txt"
[[ $rc -eq 0 ]] || { tail -30 "$OUT/run/hpl.log"; die "HPL failed (rc=$rc)"; }
echo "== logs and summary: $OUT"
