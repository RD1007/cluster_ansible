#!/usr/bin/env python3
"""Plan, run-script and parse HPL experiments from a hardware profile.

Stdlib only, so it runs on a freshly installed target node.

  hplgen.py peak         --hw hw.json                  # Rpeak / sizing estimates
  hplgen.py plan         --hw hw.json --mode cpu --stage sweep --root WORKDIR
  hplgen.py plan         --hw hw.json --mode cpu --stage dgemm --root WORKDIR   # BLAS bench
  hplgen.py parse        STAGE_DIR                     # -> results.csv, best.json (dgemm.csv)
  hplgen.py detect       [--hw hw.json]                # detected hardware + warnings (JSON)
  hplgen.py ddr-nodes                                  # NUMA nodes that have CPUs (excludes CXL)
  hplgen.py gpu-affinity --ngpus 4                     # args for NVIDIA hpl.sh

  # multi-node (srun): starts from the launcher's single-node best.json
  hplgen.py plan --hw hw.json --mode gpu --stage sweep --root MULTIDIR \\
                 --hosts node1,node2,node3 --seed-root WORKDIR

Stages per mode (each one builds on best.json of the previous stage):
  cpu: sweep (layout x BLAS x NB x grid) -> fine (panel/bcast/depth) -> final (big N)
  gpu: preflight (does it run at all)    -> sweep (emulation x NB x grid) -> final
  multi-node, both modes: sweep (grids, everything else from the single-node
  best) -> final (big N across all nodes)
"""
import argparse
import csv
import glob
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

GIB = 2 ** 30
TOOL = os.path.abspath(__file__)
STAGES = {"cpu": ["sweep", "fine", "final"], "gpu": ["preflight", "sweep", "final"]}
MULTI_STAGES = {"cpu": ["sweep", "final"], "gpu": ["sweep", "final"]}


# ---------------------------------------------------------------- sizing

def cpu_rpeak(cpu):
    """GFLOPS at base clock (Top500 convention)."""
    return (cpu["sockets"] * cpu["cores_per_socket"] * cpu["dp_flops_per_cycle"]
            * cpu["base_ghz"])


def gpu_rpeak(gpu):
    return gpu["count"] * gpu["fp64_tflops"] * 1000.0


def round_nb(n, nb):
    return max(nb, int(n) // nb * nb)


def n_for_bytes(nbytes, nb):
    return round_nb(math.sqrt(nbytes / 8.0), nb)


def n_for_seconds(seconds, gflops, nb):
    # HPL does 2/3 N^3 flops
    return round_nb((1.5 * gflops * 1e9 * seconds) ** (1.0 / 3.0), nb)


def hpl_seconds(n, gflops):
    return (2.0 / 3.0) * n ** 3 / (gflops * 1e9)


def grids(ranks, max_aspect=4, limit=2):
    """Process grids P<=Q, closest to square first."""
    pairs = [(p, ranks // p) for p in range(1, math.isqrt(ranks) + 1) if ranks % p == 0]
    ok = [g for g in pairs if g[1] / g[0] <= max_aspect] or pairs[-1:]
    ok.sort(key=lambda g: g[1] / g[0])
    return ok[:limit]


def cpu_layouts(cpu, wanted):
    """MPI ranks x OpenMP threads, one rank per core / half-CCD / CCD / NUMA domain / socket.

    "halfccd" = two ranks per CCD (4 cores/rank on an 8-core Zen5 CCD). Measured best on the
    EPYC 9655: more MPI ranks parallelise HPL's panel factorisation and row swaps, while 4
    cores/rank still keeps each rank's DGEMM efficient. 8 (ccd) is close; 16+ (numa/socket)
    and 1 (core) are clearly worse. See hardware/cxl-epyc9655.yml.
    """
    cps = cpu["cores_per_socket"]
    per_socket = {"core": cps, "halfccd": cpu["ccds_per_socket"] * 2,
                  "ccd": cpu["ccds_per_socket"],
                  "numa": cpu.get("nps", 1), "socket": 1}
    out, seen = [], set()
    for name in wanted:
        ranks = cpu["sockets"] * per_socket[name]
        if ranks in seen:
            continue
        seen.add(ranks)
        out.append({"layout": name, "ranks": ranks, "threads": cps // per_socket[name]})
    return out


def cpu_rate(hw):
    return cpu_rpeak(hw["cpu"]) * hw["tuning"]["cpu"]["expected_efficiency"]


def gpu_rate(hw):
    return gpu_rpeak(hw["gpu"]) * hw["tuning"]["gpu"]["expected_efficiency"]


def cpu_final_bytes(hw):
    mem = hw["memory"]
    gib = mem["ddr_gib"] - mem["os_reserve_gib"]
    if mem.get("use_cxl"):
        gib += mem.get("cxl_gib", 0)
    return gib * GIB * hw["tuning"]["cpu"]["final_mem_fraction"]


def gpu_final_bytes(hw):
    g = hw["gpu"]
    return g["count"] * g["usable_mem_gib"] * GIB * hw["tuning"]["gpu"]["final_mem_fraction"]


# ---------------------------------------------------------------- HPL.dat

FINE_DEFAULTS = {"pmap": 0, "pfacts": [2], "nbmins": [4], "ndivs": [2], "rfacts": [1],
                 "bcasts": [1], "depths": [1], "swap": 2, "swap_threshold": 64,
                 "l1": 0, "u": 0, "equil": 1, "align": 8}


def hpl_dat(title, ns, nbs, pqs, p):
    def row(vals, label):
        return "%-12s %s" % (" ".join(str(v) for v in vals), label)

    lines = [
        "HPLinpack benchmark input file",
        title,
        "HPL.out      output file name (if any)",
        "6            device out (6=stdout,7=stderr,file)",
        row([len(ns)], "# of problems sizes (N)"),
        row(ns, "Ns"),
        row([len(nbs)], "# of NBs"),
        row(nbs, "NBs"),
        row([p["pmap"]], "PMAP process mapping (0=Row-,1=Column-major)"),
        row([len(pqs)], "# of process grids (P x Q)"),
        row([g[0] for g in pqs], "Ps"),
        row([g[1] for g in pqs], "Qs"),
        "16.0         threshold",
        row([len(p["pfacts"])], "# of panel fact"),
        row(p["pfacts"], "PFACTs (0=left, 1=Crout, 2=Right)"),
        row([len(p["nbmins"])], "# of recursive stopping criterium"),
        row(p["nbmins"], "NBMINs (>= 1)"),
        row([len(p["ndivs"])], "# of panels in recursion"),
        row(p["ndivs"], "NDIVs"),
        row([len(p["rfacts"])], "# of recursive panel fact."),
        row(p["rfacts"], "RFACTs (0=left, 1=Crout, 2=Right)"),
        row([len(p["bcasts"])], "# of broadcast"),
        row(p["bcasts"], "BCASTs (0=1rg,1=1rM,2=2rg,3=2rM,4=Lng,5=LnM)"),
        row([len(p["depths"])], "# of lookahead depth"),
        row(p["depths"], "DEPTHs (>=0)"),
        row([p["swap"]], "SWAP (0=bin-exch,1=long,2=mix)"),
        row([p["swap_threshold"]], "swapping threshold"),
        row([p["l1"]], "L1 in (0=transposed,1=no-transposed) form"),
        row([p["u"]], "U  in (0=transposed,1=no-transposed) form"),
        row([p["equil"]], "Equilibration (0=no,1=yes)"),
        row([p["align"]], "memory alignment in double (> 0)"),
    ]
    return "\n".join(lines) + "\n"


def n_runs(case):
    p = case["params"]
    n = len(case["ns"]) * len(case["nbs"]) * len(case["grids"])
    for k in ("pfacts", "nbmins", "ndivs", "rfacts", "bcasts", "depths"):
        n *= len(p[k])
    return n


# ---------------------------------------------------------------- run scripts

CPU_RUN = """#!/bin/bash
# generated by hplgen.py: {name}
# Overrides: HPL_SIF="" runs natively, {var}=/path/to/{prog}, DDR_NODES=0,1 (""=no numactl)
set -euo pipefail
cd "$(dirname "$0")"
HPL_SIF=${{HPL_SIF-{sif}}}
# binaries in {bin_dir} (compile.yml, bench.yml) take precedence over the image's own
if [[ -z ${{{var}:-}} ]]; then
    if [[ -x {local_prog} ]]; then {var}={local_prog}; else {var}={image_prog}; fi
fi
DDR_NODES=${{DDR_NODES-$(python3 {tool} ddr-nodes)}}
if [[ -n $HPL_SIF ]]; then EXEC=(apptainer exec --cleanenv --bind {root} "$HPL_SIF"); else EXEC=(); fi
if [[ -n $DDR_NODES ]]; then BIND=(numactl --membind="$DDR_NODES"); else BIND=(); fi
export OMP_NUM_THREADS={threads} BLIS_NUM_THREADS={threads} OPENBLAS_NUM_THREADS={threads}
export OMP_PROC_BIND=close OMP_PLACES=cores
{exports}
# the image starts with a clean environment (host modules would leak compilers and
# libraries into it); forward only what this run needs
for v in OMP_NUM_THREADS BLIS_NUM_THREADS OPENBLAS_NUM_THREADS OMP_PROC_BIND OMP_PLACES{names}; do
    export "APPTAINERENV_$v=${{!v}}"
done
# MPI picks its own transport; force one via tuning.cpu.extra_mpi_args if needed
"${{EXEC[@]}}" mpirun -np {ranks} --map-by ppr:{ppr}:socket:PE={threads} --bind-to core {mca} \\
    -x OMP_NUM_THREADS -x BLIS_NUM_THREADS -x OPENBLAS_NUM_THREADS -x OMP_PROC_BIND -x OMP_PLACES{xenv} \\
    "${{BIND[@]}}" "${var}"{args} 2>&1 | tee {log}
"""

GPU_RUN = """#!/bin/bash
# generated by hplgen.py: {name}
# Overrides: HPL_GPU_SIF=..., HPL_GPU_SCRIPT=..., GPU_AFFINITY="--gpu-affinity ..."
set -euo pipefail
cd "$(dirname "$0")"
HPL_GPU_SIF=${{HPL_GPU_SIF-{sif}}}
HPL_GPU_SCRIPT=${{HPL_GPU_SCRIPT:-{script}}}
GPU_AFFINITY=${{GPU_AFFINITY-$(python3 {tool} gpu-affinity --ngpus {ranks})}}
if [[ -n $HPL_GPU_SIF ]]; then EXEC=(apptainer exec --nv --cleanenv --bind "$PWD" "$HPL_GPU_SIF"); else EXEC=(); fi
{exports}
# clean image environment; forward the GPUs Slurm gave us and the HPL settings
for v in CUDA_VISIBLE_DEVICES{names}; do
    if [[ -v $v ]]; then export "APPTAINERENV_$v=${{!v}}"; fi
done
# shellcheck disable=SC2086
"${{EXEC[@]}}" mpirun -np {ranks} --bind-to none{xenv} \\
    "$HPL_GPU_SCRIPT" --dat "$PWD/HPL.dat" $GPU_AFFINITY 2>&1 | tee hpl.log
"""

# Multi-node: run.sh (on the launcher) starts rank.sh once per MPI rank via srun.
# srun + PMIx is how NVIDIA documents multi-node runs of its container, and it
# avoids needing a host MPI that matches the one inside the image.
MULTI_RUN = """#!/bin/bash
# generated by hplgen.py: {name}
# {nodes} nodes x {rpn} ranks = {ranks} MPI ranks, started by srun; each runs rank.sh.
# Run inside a Slurm allocation holding these nodes (salloc/sbatch), or put
# --jobid=<id> or --reservation=<name> in SRUN_ARGS.
# Overrides: SRUN_ARGS="...", HOSTS=a,b,c, and everything rank.sh reads.
set -euo pipefail
cd "$(dirname "$0")"
SRUN_ARGS=${{SRUN_ARGS-{srun_args}}}
HOSTS=${{HOSTS:-{hosts}}}
# Every node needs HPL.dat and rank.sh at this same path. Copy them unless the node
# already has identical files (shared filesystem, or copied before).
IFS=, read -ra HOST_LIST <<< "$HOSTS"
for h in "${{HOST_LIST[@]}}"; do
    if ! ssh -o BatchMode=yes "$h" cat "$PWD/HPL.dat" "$PWD/rank.sh" 2>/dev/null \\
            | cmp -s - <(cat HPL.dat rank.sh); then
        echo "copying HPL.dat rank.sh to $h:$PWD"
        ssh -o BatchMode=yes "$h" mkdir -p "$PWD"
        scp -q HPL.dat rank.sh "$h:$PWD/"
    fi
done
# shellcheck disable=SC2086
srun $SRUN_ARGS --nodes={nodes} --nodelist="$HOSTS" --ntasks={ranks} --ntasks-per-node={rpn} \\
    {bind} bash "$PWD/rank.sh" 2>&1 | tee hpl.log
"""

# apptainer --cleanenv drops the host environment; forward what PMIx/Slurm, the
# interconnect (libfabric/PSM3/UCX/NCCL) and HPL need.
# PMIx's shared-memory store (gds/shmem) made every rank segfault at startup inside
# the container on some PACE nodes; the hash store works everywhere.
# Each rank is its own container, so ranks can't open each other's /proc/<pid>/fd.
# UCX's shared memory between ranks on a node does that by default ("mm_posix ...
# Permission denied"): with TCP allowed it quietly fell back to TCP, with TCP
# excluded GPU runs hung. Named files in /dev/shm work across containers.
# HPL_NIC_MAP ("host=value,...", from bringup.yml's NIC map) sets HPL_NIC_VAR (the
# variable that picks a NIC, e.g. FI_OPX_HFI_SELECT) per node. Unset behind a
# switch; for a broken port, or a switchless cluster where each NIC reaches only
# the node it's cabled to.
FORWARD = """if [[ -n ${{HPL_NIC_MAP:-}} && -n ${{HPL_NIC_VAR:-}} ]]; then
    for e in ${{HPL_NIC_MAP//,/ }}; do
        if [[ ${{e%%=*}} == "${{SLURMD_NODENAME:-$(hostname -s)}}" ]]; then export "$HPL_NIC_VAR=${{e#*=}}"; fi
    done
fi
export PMIX_MCA_gds=${{PMIX_MCA_gds-hash}}
export UCX_POSIX_USE_PROC_LINK=${{UCX_POSIX_USE_PROC_LINK-n}}
for v in $(compgen -e); do
    case $v in
        PMIX_*|PMI_*|SLURM_*|OMPI_*|PRTE_*|UCX_*|FI_*|PSM3_*|HFI_*|NCCL_*|NVSHMEM_*|HPL_*|CUDA_*|OMP_*|BLIS_*|OPENBLAS_*{names})
            export "APPTAINERENV_$v=${{!v}}" ;;
    esac
done"""

CPU_RANK = """#!/bin/bash
# generated by hplgen.py: {name}; one MPI rank, srun starts {rpn} per node
# Overrides: HPL_SIF="" runs natively, XHPL=..., DDR_NODES=..., HPL_APPTAINER_ARGS="--bind ..."
set -euo pipefail
cd "$(dirname "$0")"
HPL_SIF=${{HPL_SIF-{sif}}}
if [[ -z ${{XHPL:-}} ]]; then
    if [[ -x {local_prog} ]]; then XHPL={local_prog}; else XHPL={image_prog}; fi
fi
DDR_NODES=${{DDR_NODES-$(python3 {tool} ddr-nodes)}}
if [[ -n $DDR_NODES ]]; then BIND=(numactl --membind="$DDR_NODES"); else BIND=(); fi
export OMP_NUM_THREADS={threads} BLIS_NUM_THREADS={threads} OPENBLAS_NUM_THREADS={threads}
export OMP_PROC_BIND=close OMP_PLACES=cores
{exports}
if [[ -z $HPL_SIF ]]; then exec ${{BIND[@]+"${{BIND[@]}}"}} "$XHPL"; fi
# Each rank is its own container here. Open MPI's shared-memory single-copy path
# (CMA) between them hung HPL across nodes on PACE (1xQ grids); plain copies don't.
export OMPI_MCA_btl_vader_single_copy_mechanism=${{OMPI_MCA_btl_vader_single_copy_mechanism-none}}
BINDS={binds}
{bin_bind}{forward}
# shellcheck disable=SC2086
exec apptainer exec --cleanenv ${{HPL_APPTAINER_ARGS-}} --bind "$BINDS" "$HPL_SIF" ${{BIND[@]+"${{BIND[@]}}"}} "$XHPL"
"""

# Multi-node CPU runs on nodes with different CPUs (hpl_multi_cpu_hetero). HPL gives
# every rank the same share of the work, so ranks are sized to be about equally fast:
# fewer cores per rank where cores are faster. HPL_RANK_MAP ("host=ranks:threads,...")
# says how many ranks each node runs, with how many threads each; srun places them
# from a host file, and each rank pins itself to its own cores (rank.sh).
MULTI_RUN_HETERO = """#!/bin/bash
# generated by hplgen.py: {name}
# {ranks} MPI ranks on nodes with different CPUs, started by srun; each runs rank.sh.
# HPL_RANK_MAP=host=ranks:threads,... (the ranks must add up to P x Q in HPL.dat).
# Run inside a Slurm allocation holding these nodes (salloc/sbatch), or put
# --jobid=<id> or --reservation=<name> in SRUN_ARGS.
# Overrides: SRUN_ARGS="...", HPL_RANK_MAP=..., and everything rank.sh reads.
set -euo pipefail
cd "$(dirname "$0")"
SRUN_ARGS=${{SRUN_ARGS-{srun_args}}}
export HPL_RANK_MAP=${{HPL_RANK_MAP:-{rank_map}}}
HOST_LIST=()
: > hostfile
for e in ${{HPL_RANK_MAP//,/ }}; do
    h=${{e%%=*}} n=${{e#*=}}
    HOST_LIST+=("$h")
    for ((i = 0; i < ${{n%%:*}}; i++)); do echo "$h" >> hostfile; done
done
# Every node needs HPL.dat and rank.sh at this same path. Copy them unless the node
# already has identical files (shared filesystem, or copied before).
for h in "${{HOST_LIST[@]}}"; do
    if ! ssh -o BatchMode=yes "$h" cat "$PWD/HPL.dat" "$PWD/rank.sh" 2>/dev/null \
            | cmp -s - <(cat HPL.dat rank.sh); then
        echo "copying HPL.dat rank.sh to $h:$PWD"
        ssh -o BatchMode=yes "$h" mkdir -p "$PWD"
        scp -q HPL.dat rank.sh "$h:$PWD/"
    fi
done
# One line per rank: --distribution=arbitrary puts rank i on line i's host (the host
# file also sets the node list; srun refuses --nodes with it). --whole gives the step
# every core the job holds on each node; rank.sh binds each rank.
export SLURM_HOSTFILE=$PWD/hostfile
# shellcheck disable=SC2086
srun $SRUN_ARGS --ntasks="$(wc -l < hostfile)" --distribution=arbitrary --whole --cpu-bind=none \
    bash "$PWD/rank.sh" 2>&1 | tee hpl.log
"""

CPU_RANK_HETERO = """#!/bin/bash
# generated by hplgen.py: {name}; one MPI rank, on nodes with different CPUs
# This node's threads per rank come from HPL_RANK_MAP; the rank's cores from its place
# on the node (SLURM_LOCALID). Overrides: HPL_SIF="" runs natively, XHPL=...,
# DDR_NODES=..., HPL_APPTAINER_ARGS="--bind ..."
set -euo pipefail
cd "$(dirname "$0")"
HPL_SIF=${{HPL_SIF-{sif}}}
if [[ -z ${{XHPL:-}} ]]; then
    if [[ -x {local_prog} ]]; then XHPL={local_prog}; else XHPL={image_prog}; fi
fi
me=${{SLURMD_NODENAME:-$(hostname -s)}}
N="" T=""
for e in ${{HPL_RANK_MAP//,/ }}; do
    if [[ ${{e%%=*}} == "$me" ]]; then v=${{e#*=}}; N=${{v%%:*}} T=${{v##*:}}; fi
done
if [[ -z $T ]]; then echo "rank.sh: $me is not in HPL_RANK_MAP=$HPL_RANK_MAP" >&2; exit 1; fi
CPUS=$(python3 {tool} rank-cpus --threads "$T" --index "$SLURM_LOCALID" --ranks "$N")
echo "rank ${{SLURM_PROCID:-?}} on $me: cores $CPUS ($T threads)" >&2
DDR_NODES=${{DDR_NODES-$(python3 {tool} ddr-nodes)}}
BIND=(numactl --physcpubind="$CPUS")
if [[ -n $DDR_NODES ]]; then BIND+=(--membind="$DDR_NODES"); fi
export OMP_NUM_THREADS=$T BLIS_NUM_THREADS=$T OPENBLAS_NUM_THREADS=$T
export OMP_PROC_BIND=close OMP_PLACES=cores
{exports}
if [[ -z $HPL_SIF ]]; then exec "${{BIND[@]}}" "$XHPL"; fi
# Each rank is its own container here. Open MPI's shared-memory single-copy path
# (CMA) between them hung HPL across nodes on PACE (1xQ grids); plain copies don't.
export OMPI_MCA_btl_vader_single_copy_mechanism=${{OMPI_MCA_btl_vader_single_copy_mechanism-none}}
BINDS={binds}
{bin_bind}{forward}
# shellcheck disable=SC2086
exec apptainer exec --cleanenv ${{HPL_APPTAINER_ARGS-}} --bind "$BINDS" "$HPL_SIF" "${{BIND[@]}}" "$XHPL"
"""

GPU_RANK = """#!/bin/bash
# generated by hplgen.py: {name}; one MPI rank per GPU, srun starts {rpn} per node
# Overrides: HPL_GPU_SIF=..., HPL_GPU_SCRIPT=..., GPU_AFFINITY="--gpu-affinity ...",
#            HPL_APPTAINER_ARGS="--bind ..."
set -euo pipefail
cd "$(dirname "$0")"
HPL_GPU_SIF=${{HPL_GPU_SIF-{sif}}}
HPL_GPU_SCRIPT=${{HPL_GPU_SCRIPT:-{script}}}
# computed on each node: nodes can differ in CPU count and GPU/NUMA placement
GPU_AFFINITY=${{GPU_AFFINITY-$(python3 {tool} gpu-affinity --ngpus {rpn})}}
{exports}
if [[ -z $HPL_GPU_SIF ]]; then
    # shellcheck disable=SC2086
    exec "$HPL_GPU_SCRIPT" --dat "$PWD/HPL.dat" $GPU_AFFINITY
fi
{forward}
# shellcheck disable=SC2086
exec apptainer exec --nv --cleanenv ${{HPL_APPTAINER_ARGS-}} --bind "$PWD" "$HPL_GPU_SIF" \\
    "$HPL_GPU_SCRIPT" --dat "$PWD/HPL.dat" $GPU_AFFINITY
"""

RUN_ALL = """#!/bin/bash
# generated by hplgen.py: runs every case in this stage, keeps going on failure
cd "$(dirname "$0")"
rc=0
for c in case*/; do
    echo "=== ${c%/} $(date -Is)"
    if bash "$c/run.sh" > "$c/stdout.txt" 2>&1; then echo ok > "$c/status"
    else echo "failed rc=$?" > "$c/status"; rc=1; fi
    cat "$c/status"
done
exit $rc
"""


ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
FILE_NAME = re.compile(r"^[A-Za-z0-9_.+-]+$")


def check_case(case):
    """Names from the profile end up in run.sh and file names; reject anything odd."""
    for k in case.get("env", {}):
        if not ENV_NAME.match(k):
            sys.exit("not a valid environment variable name: %r" % k)
    if "blas" in case and not FILE_NAME.match(case["blas"]):
        sys.exit("BLAS name must be letters, digits, '_.+-': %r" % case["blas"])


def write_case(stage_dir, idx, case, hw, args):
    check_case(case)
    d = os.path.join(stage_dir, "case%02d" % idx)
    os.makedirs(d, exist_ok=True)
    case["name"] = "%s/%s/case%02d" % (case["mode"], case["stage"], idx)
    dgemm = case.get("kind") == "dgemm"
    if not dgemm:
        with open(os.path.join(d, "HPL.dat"), "w") as f:
            f.write(hpl_dat("hplgen " + case["name"], case["ns"], case["nbs"],
                            case["grids"], case["params"]))
    env = case.get("env", {})
    exports = "\n".join("export %s=%s" % (k, shlex.quote(str(v))) for k, v in sorted(env.items()))
    xenv = "".join(" -x " + k for k in sorted(env))
    names = "".join(" " + k for k in sorted(env))
    q = shlex.quote
    if case.get("nodes", 1) > 1:
        return write_multi_case(d, case, hw, args, exports, names)
    if case["mode"] == "cpu":
        prog = ("dgemm-" if dgemm else "xhpl-") + case["blas"]
        bin_dir = os.path.abspath(args.bin_dir or os.path.join(args.root, "bin"))
        script = CPU_RUN.format(
            name=case["name"], sif=q(args.cpu_sif), tool=q(TOOL),
            var="DGEMM" if dgemm else "XHPL", prog=prog,
            local_prog=q(os.path.join(bin_dir, prog)), image_prog=q("/opt/hpl/bin/" + prog),
            args=" %d %d" % (case["n"], case["reps"]) if dgemm else "",
            log="dgemm.log" if dgemm else "hpl.log",
            root=q(os.path.abspath(args.root)), bin_dir=bin_dir,
            threads=case["threads"], ranks=case["ranks"],
            ppr=case["ranks"] // hw["cpu"]["sockets"],
            # deliberately unquoted: a string of MPI options
            mca=hw["tuning"]["cpu"].get("extra_mpi_args", ""),
            exports=exports, xenv=xenv, names=names)
    else:
        script = GPU_RUN.format(
            name=case["name"], sif=q(args.gpu_sif), script=q(hw["tuning"]["gpu"]["hpl_script"]),
            tool=q(TOOL), ranks=case["ranks"], exports=exports, xenv=xenv, names=names)
    with open(os.path.join(d, "run.sh"), "w") as f:
        f.write(script)
    os.chmod(os.path.join(d, "run.sh"), 0o755)
    with open(os.path.join(d, "case.json"), "w") as f:
        json.dump(case, f, indent=2)


def write_multi_case(d, case, hw, args, exports, names):
    q = shlex.quote
    forward = FORWARD.format(names="".join("|" + k for k in sorted(case.get("env", {}))))
    if case["mode"] == "cpu" and case.get("hetero"):
        prog = "xhpl-" + case["blas"]
        bin_dir = os.path.abspath(args.bin_dir or os.path.join(args.seed_root or args.root, "bin"))
        root = os.path.abspath(args.root)
        rank = CPU_RANK_HETERO.format(
            name=case["name"], sif=q(args.cpu_sif), tool=q(TOOL),
            local_prog=q(os.path.join(bin_dir, prog)), image_prog=q("/opt/hpl/bin/" + prog),
            exports=exports, forward=forward, binds=q(root),
            bin_bind="" if bin_dir == root else
            "if [[ -d {0} ]]; then BINDS+=,{0}; fi\n".format(q(bin_dir)))
        run = MULTI_RUN_HETERO.format(name=case["name"], ranks=case["ranks"],
                                      srun_args=q(args.srun_args), rank_map=q(rank_map(case)))
        for fname, text in (("run.sh", run), ("rank.sh", rank)):
            with open(os.path.join(d, fname), "w") as f:
                f.write(text)
            os.chmod(os.path.join(d, fname), 0o755)
        with open(os.path.join(d, "case.json"), "w") as f:
            json.dump(case, f, indent=2)
        return
    if case["mode"] == "cpu":
        prog = "xhpl-" + case["blas"]
        bin_dir = os.path.abspath(args.bin_dir or os.path.join(args.seed_root or args.root, "bin"))
        root = os.path.abspath(args.root)
        rank = CPU_RANK.format(
            name=case["name"], rpn=case["rpn"], sif=q(args.cpu_sif), tool=q(TOOL),
            local_prog=q(os.path.join(bin_dir, prog)), image_prog=q("/opt/hpl/bin/" + prog),
            threads=case["threads"], exports=exports, forward=forward, binds=q(root),
            # bin_dir only exists once compile.yml or bench.yml has run, and apptainer
            # fails (rc 255) on a missing bind source
            bin_bind="" if bin_dir == root else
            "if [[ -d {0} ]]; then BINDS+=,{0}; fi\n".format(q(bin_dir)))
        bind = ("--cpus-per-task=%d --cpu-bind=cores --distribution=block:block"
                % case["threads"])
    else:
        rank = GPU_RANK.format(
            name=case["name"], rpn=case["rpn"], sif=q(args.gpu_sif),
            script=q(hw["tuning"]["gpu"]["hpl_script"]), tool=q(TOOL),
            exports=exports, forward=forward)
        # hpl.sh does the binding (--cpu-affinity); give each rank a share of the cores
        bind = "--cpu-bind=none" + (" --cpus-per-task=%d" % args.cpus_per_rank
                                    if args.cpus_per_rank else "")
    run = MULTI_RUN.format(name=case["name"], nodes=case["nodes"], rpn=case["rpn"],
                           ranks=case["ranks"], srun_args=q(args.srun_args),
                           hosts=q(",".join(case["hosts"])), bind=bind)
    for fname, text in (("run.sh", run), ("rank.sh", rank)):
        with open(os.path.join(d, fname), "w") as f:
            f.write(text)
        os.chmod(os.path.join(d, fname), 0o755)
    with open(os.path.join(d, "case.json"), "w") as f:
        json.dump(case, f, indent=2)


def previous_best(root, mode, stage, stages=STAGES):
    order = stages[mode]
    if stage not in order:
        return None
    for prev in reversed(order[:order.index(stage)]):
        path = os.path.join(root, mode, prev, "best.json")
        if os.path.exists(path):
            with open(path) as f:
                return json.load(f)
    return None


def latest_best(root, mode):
    """best.json of the last single-node stage that has one (final, then earlier)."""
    for stage in reversed(STAGES[mode]):
        path = os.path.join(root, mode, stage, "best.json")
        if os.path.exists(path):
            return load_json(path)
    return None


def best_params(best):
    p = dict(FINE_DEFAULTS)
    for k in ("pmap", "pfacts", "nbmins", "ndivs", "rfacts", "bcasts", "depths"):
        if k in best:
            p[k] = best[k]
    return p


def env_variants(t):
    """tuning.cpu.extra_env merged into each tuning.cpu.env_variants entry."""
    extra = t.get("extra_env") or {}
    return [dict(extra, **v) for v in t.get("env_variants") or [{}]]


def plan_cpu(hw, stage, best):
    t = hw["tuning"]["cpu"]
    nb0 = max(t["nbs"])
    extra = dict(t.get("extra_env") or {})
    if stage == "sweep":
        n = n_for_seconds(t["sweep_seconds"], cpu_rate(hw), nb0)
        return [{"layout": lay["layout"], "ranks": lay["ranks"], "threads": lay["threads"],
                 "blas": blas, "ns": [n], "nbs": t["nbs"],
                 "grids": grids(lay["ranks"], limit=t["grids_per_layout"]),
                 "params": dict(FINE_DEFAULTS), "env": dict(extra)}
                for lay in cpu_layouts(hw["cpu"], t["layouts"]) for blas in t["blas"]]
    if best is None:
        sys.exit("cpu/%s needs best.json from an earlier stage" % stage)
    base = {k: best[k] for k in ("layout", "ranks", "threads", "blas")}
    grid = [[best["p"], best["q"]]]
    if stage == "fine":
        # HPL.dat algorithm lists x runtime BLAS settings, on the winning layout
        p = dict(FINE_DEFAULTS, **{k: t["fine"][k] for k in t["fine"]})
        n = n_for_seconds(t["sweep_seconds"], cpu_rate(hw), best["nb"])
        return [dict(base, ns=[n], nbs=[best["nb"]], grids=grid, params=p, env=env)
                for env in env_variants(t)]
    n = n_for_bytes(cpu_final_bytes(hw), best["nb"])
    return [dict(base, ns=[n], nbs=[best["nb"]], grids=grid, params=best_params(best),
                 env=best.get("env") or extra)]


def plan_dgemm(hw, blas_list=None):
    """DGEMM bench: every layout x BLAS x env variant, all ranks multiplying at once."""
    c, t = hw["cpu"], hw["tuning"]["cpu"]
    blas_list = blas_list or t["blas"]
    d = t.get("dgemm") or {}
    peak_core = c["dp_flops_per_cycle"] * c["base_ghz"]
    cases = []
    for lay in cpu_layouts(c, t["layouts"]):
        rank_rate = lay["threads"] * peak_core * t["expected_efficiency"]
        n = d.get("n") or round_nb((rank_rate * 1e9 * d.get("seconds", 2) / 2.0) ** (1.0 / 3.0), 64)
        # A, B and C for every rank within half of DDR
        cap = round_nb(math.sqrt(0.5 * hw["memory"]["ddr_gib"] * GIB / (24.0 * lay["ranks"])), 64)
        for blas in blas_list:
            for env in env_variants(t):
                cases.append({"kind": "dgemm", "layout": lay["layout"], "ranks": lay["ranks"],
                              "threads": lay["threads"], "blas": blas, "n": min(n, cap),
                              "reps": d.get("reps", 5), "env": env,
                              "fpc": c["dp_flops_per_cycle"], "peak_core_gflops": peak_core,
                              "est_seconds": (d.get("reps", 5) + 1) * 2.0 * min(n, cap) ** 3
                              / (rank_rate * 1e9)})
    return cases


GPU_PARAMS = dict(FINE_DEFAULTS, pfacts=[0], nbmins=[2], rfacts=[0], bcasts=[3],
                  swap=1, l1=1, u=0, equil=0)


def plan_gpu(hw, stage, best):
    t = hw["tuning"]["gpu"]
    ngpu = hw["gpu"]["count"]
    extra = dict(t.get("extra_env", {}))
    if stage == "preflight":
        return [{"ranks": ngpu, "ns": [round_nb(t["preflight_n"], t["nbs"][0])],
                 "nbs": [t["nbs"][0]], "grids": grids(ngpu, limit=1),
                 "params": dict(GPU_PARAMS), "env": dict(extra, HPL_EMULATE_DOUBLE_PRECISION=0)}]
    if stage == "sweep":
        n = n_for_seconds(t["sweep_seconds"], gpu_rate(hw), max(t["nbs"]))
        return [{"ranks": ngpu, "ns": [n], "nbs": t["nbs"],
                 "grids": grids(ngpu, limit=t["grids_per_layout"]),
                 "params": dict(GPU_PARAMS), "env": dict(extra, HPL_EMULATE_DOUBLE_PRECISION=m)}
                for m in t["emulation_modes"]]
    if best is None:
        sys.exit("gpu/final needs best.json from the sweep")
    n = n_for_bytes(gpu_final_bytes(hw), best["nb"])
    return [{"ranks": ngpu, "ns": [n], "nbs": [best["nb"]], "grids": [[best["p"], best["q"]]],
             "params": dict(GPU_PARAMS), "env": best.get("env", extra)}]


def rank_map(case):
    """HPL_RANK_MAP for a hetero case: host=ranks:threads,... in host order."""
    return ",".join("%s=%d:%d" % (h, case["hetero"][h][0], case["hetero"][h][1]) for h in case["hosts"])


def hetero_split(info, hosts, threads):
    """Ranks and threads per node so that every rank is about equally fast.

    info: {"launcher": name, "hosts": {name: {"cores", "sockets", "rate" (GFLOPS), "mem_gib"}}}.
    The launcher keeps its single-node winner's threads per rank; every other node
    gets the threads that match that rank's speed, from its own rate per core, and
    as many whole ranks as fit in each socket (a rank never spans two sockets).
    Returns ({host: [ranks, threads]}, rank GFLOPS)."""
    hi = info["hosts"]
    lead = hi[info["launcher"]]
    per_rank = lead["rate"] * threads / lead["cores"]
    out = {}
    for h in hosts:
        x = hi[h]
        sockets = x.get("sockets", 1)
        per_socket = x["cores"] // sockets
        t = threads if h == info["launcher"] else max(1, min(per_socket, int(round(
            per_rank * x["cores"] / x["rate"]))))
        out[h] = [sockets * (per_socket // t), t]
    # HPL needs P x Q = ranks, roughly square. If the total has no factor pair within
    # 1:4 (e.g. a prime), drop ranks from the node with the most, a few at most.
    for _ in range(8):
        total = sum(n for n, _ in out.values())
        if any(q / p <= 4 for p, q in grids(total, limit=99)):
            break
        busiest = max(hosts, key=lambda h: out[h][0])
        out[busiest][0] -= 1
    # the slowest rank sets the pace
    slowest = min(hi[h]["rate"] * out[h][1] / hi[h]["cores"] for h in hosts)
    return out, slowest


def plan_multi(hw, mode, stage, best, seed, hosts, info=None):
    """Same layout/BLAS/NB/env as the single-node winner, on len(hosts) nodes.
    With info (cpu only), the nodes may have different CPUs: see hetero_split."""
    t = hw["tuning"][mode]
    nodes = len(hosts)
    rate = (cpu_rate(hw) if mode == "cpu" else gpu_rate(hw)) * nodes
    src = seed if stage == "sweep" else best
    if src is None:
        sys.exit("multi-node %s/%s needs %s" % (
            mode, stage, "a single-node best.json under --seed-root (run tune.yml on the "
            "launcher first)" if stage == "sweep" else "best.json from the multi-node sweep"))
    rpn = src.get("rpn") or src["ranks"]
    nb = src["nb"]
    case = {"nodes": nodes, "hosts": hosts, "rpn": rpn, "ranks": rpn * nodes,
            "nbs": [nb], "env": src.get("env") or {},
            "params": best_params(src) if mode == "cpu" else dict(GPU_PARAMS)}
    if mode == "cpu":
        case.update({k: src[k] for k in ("layout", "threads", "blas")})
    if mode == "cpu" and info:
        if stage == "sweep":
            split, rank_rate = hetero_split(info, hosts, src["threads"])
        else:  # keep the split the multi-node sweep ran with
            split = src["hetero"]
            rank_rate = min(info["hosts"][h]["rate"] * split[h][1] / info["hosts"][h]["cores"]
                            for h in hosts)
        ranks = sum(n for n, _ in split.values())
        rate = rank_rate * ranks              # the slowest rank sets the pace
        case.update(hetero=split, ranks=ranks, rpn=None, est_gflops=rate)
        # every rank holds the same share of the matrix: the node with the least
        # memory per rank sets N
        per_rank = min(info["hosts"][h]["mem_gib"] / split[h][0] for h in hosts) * GIB
        if stage == "sweep":
            case["ns"] = [n_for_seconds(t["sweep_seconds"], rate, nb)]
            case["grids"] = grids(ranks, limit=t["grids_per_layout"])
        else:
            case["ns"] = [n_for_bytes(per_rank * ranks * t["final_mem_fraction"], nb)]
            case["grids"] = [[best["p"], best["q"]]]
        return [case]
    if stage == "sweep":
        case["ns"] = [n_for_seconds(t["sweep_seconds"], rate, nb)]
        case["grids"] = grids(case["ranks"], limit=t["grids_per_layout"])
    else:
        fb = cpu_final_bytes(hw) if mode == "cpu" else gpu_final_bytes(hw)
        case["ns"] = [n_for_bytes(fb * nodes, nb)]
        case["grids"] = [[best["p"], best["q"]]]
    return [case]


def emulated(env):
    """True if env asks NVIDIA HPL for FP64 emulation (Ozaki-I/II)."""
    v = str((env or {}).get("HPL_EMULATE_DOUBLE_PRECISION", "0")).strip()
    return v not in ("", "0")


def cmd_plan(args):
    hw = load_json(args.hw)
    hosts = [h for h in args.hosts.split(",") if h]
    multi = len(hosts) > 1
    best = previous_best(args.root, args.mode, args.stage, MULTI_STAGES if multi else STAGES)
    stage_dir = os.path.join(args.root, args.mode, args.stage)
    if os.path.isdir(stage_dir):
        # keep the previous attempt: its logs are what explain a failed stage
        keep = "%s.prev-%s" % (stage_dir, time.strftime("%Y%m%d-%H%M%S"))
        n = 1
        while os.path.exists(keep):
            keep = "%s.prev-%s-%d" % (stage_dir, time.strftime("%Y%m%d-%H%M%S"), n)
            n += 1
        os.rename(stage_dir, keep)
        print("previous %s/%s moved to %s" % (args.mode, args.stage, keep))
    os.makedirs(stage_dir)
    if args.stage == "dgemm":
        cases = plan_dgemm(hw, [b for b in args.blas.split(",") if b])
    elif multi:
        seed = latest_best(args.seed_root, args.mode) if args.seed_root else None
        info = load_json(args.host_info) if args.host_info and args.mode == "cpu" else None
        cases = plan_multi(hw, args.mode, args.stage, best, seed, hosts, info)
    else:
        cases = (plan_cpu if args.mode == "cpu" else plan_gpu)(hw, args.stage, best)
    # Top500/SCC rules: no FP64 emulation with integer arithmetic. setup.yml sets
    # expected.fp64_emulation from hpl_allow_fp64_emulation; absent (offline) = allowed.
    # Also catches a best.json left over from an older sweep that used emulation.
    if hw.get("expected", {}).get("fp64_emulation", True) is False:
        bad = [i for i, c in enumerate(cases) if emulated(c.get("env"))]
        if bad:
            sys.exit("%s/%s: cases %s use HPL_EMULATE_DOUBLE_PRECISION != 0 (Ozaki FP64 "
                     "emulation), which the Top500 rules exclude; hpl_allow_fp64_emulation "
                     "is false. If it comes from an old best.json, delete that stage's results."
                     % (args.mode, args.stage, bad))
    rate = (cpu_rate(hw) if args.mode == "cpu" else gpu_rate(hw)) * max(1, len(hosts))
    # nodes with different CPUs: the planner's own estimate (slowest rank x ranks)
    rate = max([c.get("est_gflops", 0) for c in cases]) or rate
    total = 0.0
    for i, c in enumerate(cases):
        c.update(mode=args.mode, stage=args.stage)
        write_case(stage_dir, i, c, hw, args)
        if c.get("kind") == "dgemm":
            total += c["est_seconds"]
            print("case%02d  %-6s ranks=%-3d threads=%-3d blas=%-8s n=%-6d reps=%d%s"
                  % (i, c["layout"], c["ranks"], c["threads"], c["blas"], c["n"], c["reps"],
                     ("  env=" + json.dumps(c["env"])) if c["env"] else ""))
            continue
        secs = n_runs(c) * hpl_seconds(c["ns"][0], rate)
        total += secs
        if c.get("hetero"):
            print("case%02d  nodes with different CPUs, HPL_RANK_MAP=%s (host=ranks:threads)"
                  % (i, rank_map(c)))
        print("case%02d  %-6s ranks=%-3d threads=%-3s blas=%-8s N=%-7d NB=%-12s grids=%-14s runs=%-3d ~%.0f min%s"
              % (i, c.get("layout", "gpu"), c["ranks"], c.get("threads", "-"), c.get("blas", "-"),
                 c["ns"][0], ",".join(map(str, c["nbs"])),
                 " ".join("%dx%d" % tuple(g) for g in c["grids"]), n_runs(c), secs / 60,
                 ("  env=" + json.dumps(c["env"])) if c.get("env") else ""))
    with open(os.path.join(stage_dir, "run_all.sh"), "w") as f:
        f.write(RUN_ALL)
    os.chmod(os.path.join(stage_dir, "run_all.sh"), 0o755)
    print("%s/%s: %d cases, estimated %.0f min at %.1f TFLOPS (estimate only)"
          % (args.mode, args.stage, len(cases), total / 60, rate / 1000))


def cmd_peak(args):
    hw = load_json(args.hw)
    c, t = hw["cpu"], hw["tuning"]
    nb = max(t["cpu"]["nbs"])
    n = n_for_bytes(cpu_final_bytes(hw), nb)
    print("CPU  Rpeak %.1f TFLOPS (%d cores x %d flop/cyc x %.2f GHz base)"
          % (cpu_rpeak(c) / 1000, c["sockets"] * c["cores_per_socket"],
             c["dp_flops_per_cycle"], c["base_ghz"]))
    print("     expect ~%.1f TFLOPS at %.0f%% efficiency; final N=%d (%.0f GiB) ~%.0f min"
          % (cpu_rate(hw) / 1000, 100 * t["cpu"]["expected_efficiency"], n,
             8.0 * n * n / GIB, hpl_seconds(n, cpu_rate(hw)) / 60))
    if hw.get("gpu", {}).get("count"):
        g = hw["gpu"]
        nb = max(t["gpu"]["nbs"])
        n = n_for_bytes(gpu_final_bytes(hw), nb)
        print("GPU  Rpeak %.1f TFLOPS native FP64 (%d x %.2f TFLOPS)"
              % (gpu_rpeak(g) / 1000, g["count"], g["fp64_tflops"]))
        print("     expect ~%.1f TFLOPS native; final N=%d (%.0f GiB) ~%.0f min; "
              "FP64 emulation can change this a lot"
              % (gpu_rate(hw) / 1000, n, 8.0 * n * n / GIB, hpl_seconds(n, gpu_rate(hw)) / 60))


# ---------------------------------------------------------------- parse

RESULT = re.compile(r"^(W[RC]\S*)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+([\d.]+)\s+([\d.]+(?:[eE][+-]?\d+)?)")
TV = re.compile(r"^W([RC])(\d)(\d)([LCR])(\d)([LCR])(\d+)$")
FACT = {"L": 0, "C": 1, "R": 2}


def parse_log(path):
    rows, pending = [], None
    with open(path, errors="replace") as f:
        for line in f:
            m = RESULT.match(line)
            if m:
                pending = {"tv": m.group(1), "n": int(m.group(2)), "nb": int(m.group(3)),
                           "p": int(m.group(4)), "q": int(m.group(5)),
                           "time": float(m.group(6)), "gflops": float(m.group(7))}
                tv = TV.match(m.group(1))
                if tv:
                    pending.update(pmap=[0 if tv.group(1) == "R" else 1],
                                   depths=[int(tv.group(2))], bcasts=[int(tv.group(3))],
                                   rfacts=[FACT[tv.group(4)]], ndivs=[int(tv.group(5))],
                                   pfacts=[FACT[tv.group(6)]], nbmins=[int(tv.group(7))])
                rows.append(pending)
            elif pending and ("PASSED" in line or "FAILED" in line):
                pending["check"] = "PASSED" if "PASSED" in line else "FAILED"
                pending = None
    return rows


DGEMM = re.compile(r"^dgemm rep=\d+ n=(\d+) ranks=\d+ seconds=[\d.]+ gflops=([\d.]+)")


def parse_dgemm(stage_dir, top):
    """Median aggregate GFLOPS per case, per core, vs base-clock peak."""
    rows = []
    for d in sorted(glob.glob(os.path.join(stage_dir, "case*"))):
        log = os.path.join(d, "dgemm.log")
        if not os.path.exists(log):
            continue
        with open(os.path.join(d, "case.json")) as f:
            case = json.load(f)
        with open(log, errors="replace") as f:
            rates = sorted(float(m.group(2)) for m in map(DGEMM.match, f) if m)
        if not rates:
            continue
        med = rates[len(rates) // 2]
        core = med / (case["ranks"] * case["threads"])
        rows.append({"name": case["name"], "layout": case["layout"], "ranks": case["ranks"],
                     "threads": case["threads"], "blas": case["blas"], "n": case["n"],
                     "env": json.dumps(case["env"]) if case["env"] else "",
                     "gflops": med, "gflops_min": rates[0], "gflops_max": rates[-1],
                     "gflops_per_core": round(core, 2),
                     "pct_base_peak": round(100 * core / case["peak_core_gflops"], 1),
                     # clock the cores must at least be running at to deliver this
                     "min_ghz": round(core / case["fpc"], 2)})
    rows.sort(key=lambda r: -r["gflops"])
    with open(os.path.join(stage_dir, "dgemm.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["name"])
        w.writeheader()
        w.writerows(rows)
    if not rows:
        print("no DGEMM results in %s" % stage_dir)
        return 1
    print("%10s %8s %7s %6s  %-6s %-8s %s" % ("GFLOPS", "/core", "%peak", ">=GHz", "layout",
                                              "blas", "ranks x threads, n, env"))
    for r in rows[:top]:
        print("%10.1f %8.2f %6.1f%% %6.2f  %-6s %-8s %dx%d n=%d %s"
              % (r["gflops"], r["gflops_per_core"], r["pct_base_peak"], r["min_ghz"], r["layout"],
                 r["blas"], r["ranks"], r["threads"], r["n"], r["env"]))
    print("%peak is against the base clock; above 100% means the cores boost past base."
          " >=GHz is the lowest clock that could deliver this rate.")
    return 0


def cmd_parse(args):
    if os.path.basename(os.path.normpath(args.stage_dir)) == "dgemm":
        return parse_dgemm(args.stage_dir, args.top)
    rows = []
    for d in sorted(glob.glob(os.path.join(args.stage_dir, "case*"))):
        log = os.path.join(d, "hpl.log")
        if not os.path.exists(log):
            continue
        with open(os.path.join(d, "case.json")) as f:
            case = json.load(f)
        meta = {k: case[k] for k in ("name", "nodes", "rpn", "layout", "ranks", "threads", "blas", "env",
                                     "hetero") if k in case}
        for r in parse_log(log):
            r.setdefault("check", "UNKNOWN")
            if isinstance(r.get("pmap"), list):
                r["pmap"] = r["pmap"][0]
            rows.append(dict(meta, **r))
    cols = ["name", "nodes", "layout", "ranks", "threads", "blas", "env", "tv", "n", "nb", "p", "q",
            "time", "gflops", "check"]
    with open(os.path.join(args.stage_dir, "results.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in sorted(rows, key=lambda r: -r["gflops"]):
            w.writerow(dict(r, env=json.dumps(r.get("env", {})) if r.get("env") else ""))
    good = [r for r in rows if r["check"] == "PASSED"]
    if not good:
        print("no PASSED results in %s (%d rows)" % (args.stage_dir, len(rows)))
        return 1
    best = max(good, key=lambda r: r["gflops"])
    with open(os.path.join(args.stage_dir, "best.json"), "w") as f:
        json.dump(best, f, indent=2)
    for r in sorted(good, key=lambda r: -r["gflops"])[:args.top]:
        print("%10.1f GFLOPS  %-8s %s ranks=%s thr=%s blas=%s N=%d NB=%d %dx%d %s"
              % (r["gflops"], r["tv"], r.get("layout", "gpu"), r.get("ranks"), r.get("threads", "-"),
                 r.get("blas", "-"), r["n"], r["nb"], r["p"], r["q"],
                 json.dumps(r["env"]) if r.get("env") else ""))
    return 0


# ---------------------------------------------------------------- detect / affinity

def cpulist(s):
    out = []
    for part in s.strip().split(","):
        if not part:
            continue
        a, _, b = part.partition("-")
        out.extend(range(int(a), int(b or a) + 1))
    return out


def ranges(cpus):
    cpus = sorted(cpus)
    out, start = [], None
    for i, c in enumerate(cpus):
        if start is None:
            start = c
        if i + 1 == len(cpus) or cpus[i + 1] != c + 1:
            out.append(str(start) if start == c else "%d-%d" % (start, c))
            start = None
    return ",".join(out)


def read(path, default=""):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def numa_nodes():
    nodes = []
    for d in sorted(glob.glob("/sys/devices/system/node/node[0-9]*"),
                    key=lambda p: int(p.rsplit("node", 1)[1])):
        m = re.search(r"MemTotal:\s+(\d+) kB", read(os.path.join(d, "meminfo")))
        nodes.append({"node": int(d.rsplit("node", 1)[1]),
                      "cpus": cpulist(read(os.path.join(d, "cpulist"))),
                      "mem_gib": round(int(m.group(1)) / 2 ** 20, 1) if m else 0.0})
    return nodes


def cmd_rank_cpus(args):
    """Cores for one rank on this node, out of the physical cores this process may use.
    The node's --ranks are spread evenly over its sockets, whole ranks only (like
    --map-by ppr:N:socket); rank i (SLURM_LOCALID) gets the next --threads cores of
    its socket."""
    t = args.threads
    first = {}
    for cpu in sorted(os.sched_getaffinity(0)):
        topo = "/sys/devices/system/cpu/cpu%d/topology/" % cpu
        key = (int(read(topo + "physical_package_id", "0")), int(read(topo + "core_id", str(cpu))))
        first.setdefault(key, cpu)          # one hardware thread per core
    sockets = {}
    for (pkg, _core) in sorted(first):
        sockets.setdefault(pkg, []).append(first[(pkg, _core)])
    cores = [sockets[s] for s in sorted(sockets)]
    cap = [len(c) // t for c in cores]
    n = args.ranks or sum(cap)
    # even share per socket, then whatever doesn't fit goes to sockets with room
    quota = [min(cap[k], n // len(cores) + (1 if k < n % len(cores) else 0)) for k in range(len(cores))]
    for k in range(len(cores)):
        while sum(quota) < n and quota[k] < cap[k]:
            quota[k] += 1
    if sum(quota) < n or args.index >= n:
        sys.exit("rank %d of %d with %d threads doesn't fit: whole ranks per socket %s"
                 % (args.index, n, t, cap))
    i = args.index
    for k, q in enumerate(quota):
        if i < q:
            print(ranges(cores[k][i * t:(i + 1) * t]))
            return
        i -= q


def cmd_ddr_nodes(args):
    print(",".join(str(n["node"]) for n in numa_nodes() if n["cpus"]))


def nvidia_gpus():
    if not shutil.which("nvidia-smi"):
        return []
    q = "index,name,memory.total,pci.bus_id,power.limit,power.max_limit"
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=" + q, "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, check=True).stdout
    except (subprocess.CalledProcessError, OSError):
        return []
    gpus = []
    for line in out.strip().splitlines():
        idx, name, mem, bus, pl, plmax = [x.strip() for x in line.split(",")]
        dom, rest = bus.lower().split(":", 1)
        sysfs = "/sys/bus/pci/devices/%s:%s" % (dom[-4:], rest)
        gpus.append({"index": int(idx), "name": name, "mem_mib": float(mem), "bus": bus,
                     "power_limit_w": pl, "power_max_w": plmax,
                     "numa": int(read(sysfs + "/numa_node", "-1")),
                     "cpus": cpulist(read(sysfs + "/local_cpulist"))})
    return gpus


def cmd_gpu_affinity(args):
    gpus = nvidia_gpus()[:args.ngpus]
    if not gpus:
        print("")
        return
    # only CPUs this process may use (a Slurm job may hold part of the node)
    allowed = os.sched_getaffinity(0)
    allcpus = sorted(allowed)
    groups = {}
    for g in gpus:
        local = tuple(c for c in g["cpus"] if c in allowed)
        groups.setdefault(local or tuple(allcpus), []).append(g)
    cpu_aff, mem_aff = {}, {}
    for cpus, members in groups.items():
        # GPUs sharing a NUMA domain split its cores evenly
        share = len(cpus) // len(members)
        for i, g in enumerate(members):
            cpu_aff[g["index"]] = ranges(cpus[i * share:(i + 1) * share])
            mem_aff[g["index"]] = max(g["numa"], 0)
    order = [g["index"] for g in gpus]
    print("--gpu-affinity %s --cpu-affinity %s --mem-affinity %s"
          % (":".join(map(str, order)), ":".join(cpu_aff[i] for i in order),
             ":".join(str(mem_aff[i]) for i in order)))


def lscpu():
    try:
        out = subprocess.run(["lscpu"], capture_output=True, text=True, check=True).stdout
    except (subprocess.CalledProcessError, OSError):
        return {}
    kv = dict(line.split(":", 1) for line in out.splitlines() if ":" in line)
    kv = {k.strip(): v.strip() for k, v in kv.items()}

    def num(k):
        try:
            return int(kv.get(k, "0"))
        except ValueError:
            return 0
    return {"model": kv.get("Model name", ""), "sockets": num("Socket(s)"),
            "cores_per_socket": num("Core(s) per socket"),
            "threads_per_core": num("Thread(s) per core")}


def bracketed(s):
    m = re.search(r"\[(\w+)\]", s)
    return m.group(1) if m else s


def cmd_detect(args):
    nodes = numa_nodes()
    det = {"cpu": lscpu(), "numa": [{"node": n["node"], "ncpus": len(n["cpus"]),
                                     "mem_gib": n["mem_gib"]} for n in nodes],
           "gpus": [{k: v for k, v in g.items() if k != "cpus"} for g in nvidia_gpus()],
           "thp": bracketed(read("/sys/kernel/mm/transparent_hugepage/enabled")),
           "numa_balancing": read("/proc/sys/kernel/numa_balancing"),
           "demotion_enabled": read("/sys/kernel/mm/numa/demotion_enabled"),
           "governor": read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"),
           "apptainer": shutil.which("apptainer") or ""}
    ddr = [n for n in nodes if n["cpus"]]
    cxl = [n for n in nodes if not n["cpus"] and n["mem_gib"] > 0]
    det["ddr_gib"] = round(sum(n["mem_gib"] for n in ddr), 1)
    det["cxl_gib"] = round(sum(n["mem_gib"] for n in cxl), 1)
    det["cxl_nodes"] = [n["node"] for n in cxl]
    warn = []
    if args.hw:
        hw = load_json(args.hw)
        c, d = hw["cpu"], det["cpu"]
        if (d.get("sockets"), d.get("cores_per_socket")) != (c["sockets"], c["cores_per_socket"]):
            warn.append("CPU topology %sx%s differs from profile %sx%s (%s)" % (
                d.get("sockets"), d.get("cores_per_socket"), c["sockets"],
                c["cores_per_socket"], d.get("model")))
        if d.get("threads_per_core", 1) > 1:
            warn.append("SMT is on; AMD recommends SMT off for HPL (BIOS)")
        want_numa = c["sockets"] * c.get("nps", 1)
        if len(ddr) != want_numa:
            warn.append("%d CPU NUMA nodes, profile expects NPS%d (%d); check BIOS NPS setting"
                        % (len(ddr), c.get("nps", 1), want_numa))
        m = hw["memory"]
        if det["ddr_gib"] < 0.95 * m["ddr_gib"]:
            warn.append("DDR %.0f GiB < profile %d GiB" % (det["ddr_gib"], m["ddr_gib"]))
        if m.get("cxl_gib") and not cxl:
            warn.append("no CPU-less (CXL) NUMA nodes found; CXL memory may be off or "
                        "interleaved with DDR (check BIOS / daxctl)")
        g = hw.get("gpu", {})
        if g.get("count") and len(det["gpus"]) != g["count"]:
            warn.append("%d GPUs visible, profile expects %d" % (len(det["gpus"]), g["count"]))
        # prep.yml caps GPU power on purpose (gpu_power_limit_w); check the cap took
        want = str(hw.get("expected", {}).get("gpu_power_limit_w", ""))
        for x in det["gpus"]:
            try:
                pl, plmax = float(x["power_limit_w"]), float(x["power_max_w"])
                target = plmax if want == "max" else float(want) if want else None
                if target is not None and abs(pl - target) > 1:
                    warn.append("GPU %d power limit %s W, expected %s W (gpu_power_limit_w)"
                                % (x["index"], x["power_limit_w"], want))
            except ValueError:
                pass
    if det["thp"] and det["thp"] != "always":
        warn.append("transparent hugepages = %s (want always)" % det["thp"])
    if det["numa_balancing"] not in ("", "0"):
        warn.append("kernel.numa_balancing=%s (want 0)" % det["numa_balancing"])
    if det["demotion_enabled"] == "true":
        warn.append("NUMA demotion to CXL tier is enabled (want false)")
    if det["governor"] and det["governor"] != "performance":
        warn.append("cpufreq governor = %s (want performance)" % det["governor"])
    if not det["apptainer"]:
        warn.append("apptainer not found in PATH")
    det["warnings"] = warn
    print(json.dumps(det, indent=2))


# ---------------------------------------------------------------- main

def load_json(path):
    with open(path) as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--hw", required=True)
    p.add_argument("--mode", choices=STAGES, required=True)
    p.add_argument("--stage", required=True)
    p.add_argument("--root", required=True)
    p.add_argument("--cpu-sif", default="")
    p.add_argument("--gpu-sif", default="")
    p.add_argument("--bin-dir", default="", help="compile.yml binaries (default ROOT/bin)")
    p.add_argument("--blas", default="", help="dgemm stage: comma list (default tuning.cpu.blas)")
    p.add_argument("--hosts", default="", help="multi-node: Slurm node names, comma list (2+)")
    p.add_argument("--seed-root", default="", help="multi-node: single-node workdir to start from")
    p.add_argument("--srun-args", default="--mpi=pmix", help="multi-node: extra srun options")
    p.add_argument("--cpus-per-rank", type=int, default=0,
                   help="multi-node gpu: srun --cpus-per-task (0 = Slurm default)")
    p.add_argument("--host-info", default="",
                   help="multi-node cpu on nodes with different CPUs: JSON with the launcher's "
                        "name and each node's cores, rate (GFLOPS) and mem_gib")
    p = sub.add_parser("peak")
    p.add_argument("--hw", required=True)
    p = sub.add_parser("parse")
    p.add_argument("stage_dir")
    p.add_argument("--top", type=int, default=10)
    p = sub.add_parser("detect")
    p.add_argument("--hw")
    sub.add_parser("ddr-nodes")
    p = sub.add_parser("gpu-affinity")
    p.add_argument("--ngpus", type=int, default=64)
    p = sub.add_parser("rank-cpus")
    p.add_argument("--threads", type=int, required=True)
    p.add_argument("--index", type=int, required=True)
    p.add_argument("--ranks", type=int, default=0, help="ranks on this node (default: as many as fit)")
    args = ap.parse_args()
    if args.cmd == "plan":
        if len([h for h in args.hosts.split(",") if h]) > 1:
            allowed = MULTI_STAGES[args.mode]
        else:
            allowed = STAGES[args.mode] + (["dgemm"] if args.mode == "cpu" else [])
        if args.stage not in allowed:
            ap.error("stage for %s must be one of %s" % (args.mode, allowed))
    fn = {"plan": cmd_plan, "peak": cmd_peak, "parse": cmd_parse, "detect": cmd_detect,
          "ddr-nodes": cmd_ddr_nodes, "gpu-affinity": cmd_gpu_affinity,
          "rank-cpus": cmd_rank_cpus}[args.cmd]
    sys.exit(fn(args) or 0)


if __name__ == "__main__":
    main()
