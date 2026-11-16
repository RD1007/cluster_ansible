# How hpl-ansible works

A guide to everything in this repo: what HPL is, how the playbooks, the
planner and the containers fit together, and what happened in the two PACE
test runs. Read it top to bottom the first time; after that, use the section
headings to jump around.

If you have the offline zip, it holds this folder (`hpl-ansible/`) next to an
`examples/` folder with real run directories from PACE and the hardware
profiles as JSON, plus `hpl-2.3.tar.gz` (HPL's source; its `www/` folder has
the official HTML docs, including `tuning.html`).

---

## 1. The big picture

The goal is to get the best HPL score out of a new machine, repeatably,
without hand-editing `HPL.dat` files for days. The work is split across three
layers:

| Layer | Files | Job |
|---|---|---|
| **Ansible** (orchestration) | `*.yml`, `tasks/`, `group_vars/`, `inventory.yml` | Decides what runs where and in what order, copies files around, brings results back |
| **Planner** (`tools/hplgen.py`) | one stdlib-only Python script | Does the maths: sizes N, picks process grids, writes `HPL.dat` + `run.sh` for every test case, parses the output |
| **Containers** (Apptainer) | `containers/hpl-cpu.def`, NVIDIA's image | Hold the actual software: `xhpl`, BLAS libraries, MPI, CUDA |

Ansible never runs HPL directly. It asks the planner to write a directory of
shell scripts, runs those scripts, and asks the planner to read the logs. That
means **every test case is a standalone `run.sh` you can rerun by hand**,
without Ansible. That's the easiest way to experiment.

```
 controller (where you type ansible-playbook)        benchmark node (group hpl_nodes)
 ───────────────────────────────────────────        ─────────────────────────────────
 build.yml   apptainer build / pull → build/*.sif ──copy──▶ ~/hpl-work/images/*.sif
 prep.yml    hardware/<profile>.yml → hw.json ──────copy──▶ ~/hpl-work/hw.json, hplgen.py
                                                            hplgen.py detect  (check hardware)
                                                            hplgen.py peak    (estimate)
 compile.yml (optional) ───────────────────────────────────▶ make → ~/hpl-work/bin/xhpl-<name>
 bench.yml   ──────────────────────────────────────────────▶ DGEMM speed per layout/BLAS
 tune.yml    for each stage:                                hplgen.py plan  → case*/run.sh
                                                            bash run_all.sh (runs HPL)
                                                            hplgen.py parse → best.json
 results/<host>/<mode>/<stage>/  ◀────────fetch──────────── results.csv, best.json
```

`site.yml` runs all five playbooks in that order. You can also run them one at
a time.

---

## 2. HPL in 10 minutes

### What it does
`xhpl` builds a random dense N×N matrix A, solves **Ax = b** by LU
factorisation with partial pivoting, then checks the answer. It does about
**⅔·N³ floating-point operations**, almost all of them inside DGEMM
(double-precision matrix multiply) from a BLAS library. So HPL speed is mostly
"how fast can this machine run DGEMM while also passing data between processes".

### The numbers people quote
- **Rpeak**: theoretical peak = cores × FLOPs per cycle × base clock.
  EPYC 9655 node: 192 × 32 × 2.6 GHz = **16.0 TFLOPS**.
  `hplgen.py peak` prints this.
- **Rmax**: what HPL actually measured (the `Gflops` column).
- **Efficiency**: Rmax / Rpeak. CPUs usually reach 75–90%. The PACE Genoa run
  hit 4.44 / 5.0 = 89%. That's above 75% because the cores boost past base clock.

### Memory and time
- The matrix takes **8·N² bytes**. N = 206848 → 342 GB (319 GiB).
- Run time ≈ ⅔·N³ / rate. N = 206848 at 69.28 TFLOPS → 85 s, which is what the
  GPU final run took.
- Bigger N = better score. Work grows as N³ while communication grows as N², so
  a bigger matrix hides communication better. That's why the **final** stage
  fills most of memory, and the earlier stages use small, quick N.

### The knobs in `HPL.dat`

| Knob | Meaning | Typical |
|---|---|---|
| **N** | matrix size | as big as memory allows (final run) |
| **NB** | block size: the matrix is cut into NB×NB tiles | CPU 200–400, GPU 512–1024 |
| **P × Q** | MPI ranks arranged as a P-row × Q-column grid; tiles are dealt out 2D block-cyclically | near-square, P ≤ Q |
| **PFACT / RFACT** | panel factorisation algorithm: 0 Left, 1 Crout, 2 Right | small effect |
| **NBMIN, NDIV** | when/how the recursive panel factorisation splits | small effect |
| **BCAST** | how a factored panel is broadcast along a row: 0 1ring, 1 1ringM, 2 2ring, 3 2ringM, 4 long, 5 longM | 1 or 3 |
| **DEPTH** | look-ahead: 1 = factor the next panel while updating the rest | 1 |
| **SWAP** | row-swap algorithm (0 binary exchange, 1 long, 2 mix) | 2 |

Each line in an `HPL.dat` can hold a *list* of values. HPL then runs every
combination, which is how one `HPL.dat` can describe 24 runs.

### Reading HPL's output
```
T/V                N    NB     P     Q               Time                 Gflops
WR11R2C4      137760   224     8    16             392.51             4.4405e+03
||Ax-b||_oo/(eps*(||A||_oo*||x||_oo+||b||_oo)*N)=   1.81343668e-03 ...... PASSED
```
The **T/V code** `WR11R2C4` encodes the settings of that run:
`W` wall time · `R` row-major process map · `1` depth · `1` bcast ·
`R` rfact Right · `2` ndiv · `C` pfact Crout · `4` nbmin.
`hplgen.py parse` decodes it back into numbers so the next stage can reuse the
winner.

**PASSED** means the scaled residual is below 16, i.e. the answer is correct.
The planner ignores any result that didn't pass.

### CPU layout: ranks × threads
On a CPU you choose how many MPI ranks to run and how many OpenMP threads each
gets. The planner tries four layouts (for a 2-socket node):

| Layout | Ranks | Threads/rank | EPYC 9655 (NPS1) |
|---|---|---|---|
| `core` | one per core | 1 | 192 × 1 |
| `ccd` | one per CCD (8-core chiplet sharing an L3) | 8 | 24 × 8 |
| `numa` | one per NUMA domain | cores/NPS | 2 × 96 (same rank count as `socket` at NPS1, so only one of the two runs) |
| `socket` | one per socket | all cores | 2 × 96 |

More ranks means more MPI traffic; more threads means more threading
overhead inside BLAS. Which wins is hardware-specific, so it's measured, not
guessed. On PACE Genoa, `core` (128 × 1) won narrowly over `ccd`.

### GPU HPL is a different program
NVIDIA's HPL (in the `hpc-benchmarks` container) reads the same `HPL.dat`
format but keeps the matrix in GPU memory. It runs one MPI rank per GPU and
uses cuBLAS for the maths, NCCL and NVSHMEM to move data between GPUs. It
**ignores most panel/broadcast settings** (its log lists which). It's started
through a wrapper, `/workspace/hpl.sh`, which takes `--gpu-affinity`,
`--cpu-affinity` and `--mem-affinity` to pin each rank to its GPU and the
nearby CPU cores. `hplgen.py gpu-affinity` works those out.

**FP64 emulation.** The RTX PRO 6000 (GB202 chip) does native FP64 at about
1/64 of its FP32 rate, roughly 2 TFLOPS per GPU, but its tensor cores are
enormously fast at low precision. NVIDIA's HPL can rebuild FP64 matrix
multiplies out of many low-precision ones (the "Ozaki scheme"):
- `HPL_EMULATE_DOUBLE_PRECISION=0`: native FP64.
- `=1`: Ozaki-I. Slices each FP64 number into several low-precision pieces,
  multiplies the pieces, adds the results back up exactly.
- `=2`: Ozaki-II. Converts to integers and does the multiplies modulo several
  small numbers, then reconstructs (Chinese Remainder Theorem). Fewer multiplies,
  so faster. NVIDIA marks it experimental.

Emulated results pass HPL's correctness check, but **they are not valid runs
for SCC26**, which uses the Top500 definition: it excludes "methods that emulate
floating-point arithmetic in software using integer arithmetic" (Ozaki-II, and
Ozaki-I as NVIDIA implements it on INT8 tensor cores), along with Strassen-type
GEMM and lower-precision solves refined iteratively (HPL-MxP). So
`hpl_allow_fp64_emulation` defaults to false: `tasks/setup.yml` refuses any
nonzero `emulation_modes` or `HPL_EMULATE_DOUBLE_PRECISION`, and `hplgen.py
plan` refuses to plan an emulated case (e.g. from an old sweep's best.json).
The cluster profiles sweep `[0]`; only the PACE GPU tests allow emulation.

---

## 3. Ansible in 15 minutes, using this repo as the example

Ansible runs **tasks** on **hosts**. You run it on a *controller* (your
laptop, a head node, or, in the PACE tests, the compute node itself). It
connects to the hosts over SSH (or locally) and runs modules there.

### Inventory: which hosts exist
[`inventory.yml`](inventory.yml) defines two **groups**:
- `build`: where container images are built (needs Apptainer + internet).
- `hpl_nodes`: the machines to benchmark.

Plays target groups, not host names, so you can point them at any machine.
[`tests/pace/inventory.yml`](tests/pace/inventory.yml) puts `localhost` in both
groups with `ansible_connection: local`, meaning "don't SSH, just run here".
[`ansible.cfg`](ansible.cfg) sets the default inventory and output format.

### Playbooks, plays, tasks, modules
- A **playbook** is a YAML list of **plays**. [`site.yml`](site.yml) just
  `import_playbook`s the five others.
- A **play** = `hosts:` + `tasks:`. E.g. [`build.yml`](build.yml) is one play on `build`.
- A **task** calls one **module**. The ones used here:

| Module | Example here | Does |
|---|---|---|
| `command` | build.yml "Build CPU image(s)" | runs a program (no shell features) |
| `shell` | prep.yml "Apply system tuning" | runs through `/bin/sh` (pipes, redirects) |
| `file` | "Create build dir" | make directories |
| `copy` | setup.yml "Install planner and profile" | push a file or literal content to the host |
| `fetch` | stage.yml "fetch results" | pull a file from the host back to the controller |
| `template` | compile_one.yml | render a Jinja2 file (`templates/Make.hpl.j2`) onto the host |
| `get_url`, `unarchive` | compile.yml | download (with checksum) and unpack HPL source |
| `stat` | stage.yml "already done?" | does a file exist? |
| `include_vars` | setup.yml | load a YAML file (the hardware profile) into a variable |
| `set_fact` | setup.yml "Merge tuning overrides" | compute a new variable |
| `assert` | guard.yml | fail unless a condition holds |
| `debug` | "Show estimate" | print something |
| `include_tasks` | tune.yml → stage.yml | run another task file (can loop) |

### Variables and where they come from
- [`group_vars/all.yml`](group_vars/all.yml): defaults for every host. Most
  settings live here, each with a comment.
- `hardware/<hw_profile>.yml`: loaded at run time by `tasks/setup.yml` into
  the variable `hw`. The profile drives every HPL parameter.
- `-e` on the command line ("extra vars"): **highest priority, overrides
  everything**. The PACE tests pass a whole file: `-e @tests/pace/gpu-rtxpro.yml`.
- Facts and magic variables: `ansible_env`, `playbook_dir`,
  `inventory_hostname`, gathered or provided by Ansible.

### Templating: `{{ ... }}`
Values in `{{ }}` are Jinja2 expressions:
- `"{{ hpl_workdir }}/hw.json"`: substitute a variable.
- `| bool`, `| split`, `| from_json`, `| to_nice_json`, `| default(x)`,
  `| combine(...)`, `| quote`: **filters** that transform values.
- `~` joins strings: `'MARCH=' ~ item.march`.

### Control flow
- `when:`: only run if true. stage.yml skips CPU stages when `hpl_run_cpu` is false.
- `loop:` + `item`: repeat a task. `loop_control: {loop_var: st, label: ...}`
  renames `item` and shortens the printed label.
- `register: x`: save a task's result (`x.stdout`, `x.rc`, `x is skipped`, ...).
- `block:`: group tasks so one `when:` / `vars:` applies to all of them.
- `changed_when` / `failed_when`: override Ansible's idea of "changed" and
  "failed". The HPL run uses `failed_when: false` so one failed case doesn't
  abort the whole stage.
- `creates: path`: skip the command if that file already exists. That's how
  image builds avoid rebuilding (**idempotency**: running twice is safe).
- `become: true`: run as root (sudo). Only the optional system tuning needs it.
- `delegate_to: localhost` + `run_once: true`: run this one task on the
  controller, once. compile.yml downloads HPL that way.
- `async: N` + `poll: 30`: run in the background for up to N seconds and check
  every 30 s. That's the `ASYNC POLL ... finished=False` lines in the logs.
  Long HPL stages would otherwise hit SSH timeouts.

### Commands worth knowing
```bash
ansible-playbook site.yml --syntax-check          # parse only
ansible-playbook site.yml --list-tasks            # what would run, in order
ansible-playbook tune.yml -v                      # more output (-vvv for a lot)
ansible-playbook tune.yml -e hpl_run_cpu=false    # override a variable
ansible-playbook tune.yml --start-at-task "gpu/final | plan"
ansible-inventory --graph                         # show groups and hosts
```

---

## 4. Map of the repo

```
hpl-ansible/
├── README.md, HOW-IT-WORKS.md
├── ansible.cfg            default inventory, YAML output
├── inventory.yml          groups: build, hpl_nodes (node1-3; fill in addresses)
├── group_vars/all.yml     every setting, commented
├── hardware/              one profile per machine
│   ├── epyc9655-rtxpro6000.yml   nodes 1-2 (default)
│   ├── epyc9355-rtxpro6000.yml   node 3
│   ├── cxl-epyc9655.yml          the team's cxl nodes (measured; Omni-Path)
│   ├── pace-genoa.yml            PACE EPYC 9534 node (CPU test)
│   ├── pace-rtxpro.yml           PACE RTX PRO 6000 node (GPU test)
│   ├── pace-small.yml, pace-rtxpro-2gpu.yml   slices of shared PACE nodes (multi-node tests)
│   └── smoke-test.yml            4-core toy profile, any x86 box
├── site.yml               build → prep → compile → bench → tune → multinode
├── build.yml              build/pull container images
├── prep.yml               copy images, check hardware, print estimates
├── compile.yml            optional extra xhpl builds
├── bench.yml              DGEMM benchmark
├── tune.yml               the HPL stages, one node at a time
├── multinode.yml          HPL across nodes via srun
├── bringup.yml            first-day checks on new nodes, with a report (not in site.yml)
├── tasks/
│   ├── guard.yml          refuse to run outside a Slurm job (PACE)
│   ├── setup.yml          load profile → hw, install hplgen.py + hw.json
│   ├── stage.yml          one stage: plan → run → parse → fetch
│   ├── node_sets.yml      launcher and the nodes each mode runs on
│   ├── libfabric_check.yml  does the host libfabric load in an image?
│   └── compile_one.yml    build one xhpl variant
├── templates/
│   ├── Make.hpl.j2        HPL's classic Makefile, filled in by Ansible
│   └── bringup-report.j2  bringup.yml's report
├── containers/hpl-cpu.def recipe for the CPU image
├── tools/
│   ├── hplgen.py          the planner
│   ├── dgemm_bench.c      DGEMM-under-load benchmark
│   ├── mpi_ping.c         MPI ping-pong (bringup.yml)
│   ├── bringup_node.py    per-node facts: NICs, verbs, file system, libfabric
│   ├── bringup_net.py     MPI tests across nodes, NIC map
│   └── bringup-rank.sh    one rank of those tests (like rank.sh)
├── tests/pace/            Slurm jobs + vars used to test on PACE
├── tests/cxl/             Slurm jobs for the team's cxl nodes (incl. the AMD-binary multi-node runs)
├── results/               results of the two worked examples (section 10); new ones aren't committed
└── hpl-test-*.out         their Slurm logs (same rule)
```

---

## 5. The playbooks, step by step

### build.yml: make the container images (`hosts: build`)
1. `guard.yml`: if `hpl_required_env` lists variables (PACE sets
   `SLURM_JOB_ID`), fail unless they're set.
2. Check `apptainer --version`, create `build_dir`.
3. **Build CPU image(s)**: for each entry in `cpu_image_variants` (default
   `znver5` for the target, `portable` = `x86-64-v4` for any AVX-512 CPU):
   `apptainer build --build-arg MARCH=... hpl-cpu-<name>.sif containers/hpl-cpu.def`.
   Skipped if the `.sif` already exists (`creates:`) unless `force_rebuild`.
4. **Pull NVIDIA image**: `apptainer pull hpc-benchmarks.sif docker://nvcr.io/...@sha256:...`.
   Pinned by digest, so it's always the exact same image.

### prep.yml: get the node ready (`hosts: hpl_nodes`)
1. **`tasks/setup.yml`** (shared by prep/compile/bench/tune):
   load `hardware/<hw_profile>.yml` → merge `hpl_tuning_overrides` into its
   `tuning:` section → variable `hw` → write it to the node as `hw.json`, and
   copy `hplgen.py` next to it. The planner only ever reads `hw.json`.
2. Copy images to the node (if `hpl_copy_images`; PACE uses shared storage, so no).
3. **System tuning** (only if `apply_system_tuning`, needs sudo): transparent
   hugepages on, NUMA auto-balancing off, CXL demotion off, CPU governor
   `performance`, GPU persistence mode. Lost on reboot.
   Separately, and even without `apply_system_tuning`: GPU power cap
   (`gpu_power_limit_w`, default 450 W) and optional clock lock
   (`gpu_clock_lock_mhz`), so the cluster stays under its 10 kW limit.
4. **`hplgen.py detect`**: reads `lscpu`, `/sys/devices/system/node`,
   `nvidia-smi`, and compares with the profile. Prints warnings like
   "SMT is on" or "8 CPU NUMA nodes, profile expects NPS1 (2)".
5. **`hplgen.py peak`**: Rpeak and expected run times.
6. Strict check: fail on any warning if `hpl_strict_hw_check`.

### compile.yml: optional extra xhpl builds
Only runs when `hpl_compile_variants` is non-empty. It's a backup if the image's
`xhpl` is broken, and a way to try other compiler flags or BLAS builds without
rebuilding the image.
1. Download `hpl-2.3.tar.gz` on the controller (SHA-256 checked), unpack on the node.
2. For each variant (`tasks/compile_one.yml`): render
   `templates/Make.hpl.j2` → `Make.<profile>-<name>`, run
   `make arch=...` **inside the CPU image** (so the compiler and libraries match
   the run environment), install as `~/hpl-work/bin/xhpl-<name>`, check `ldd`.
3. Run scripts prefer `bin/xhpl-<name>` over the image's `/opt/hpl/bin/xhpl-<name>`.
   Add `<name>` to `tuning.cpu.blas` to include it in the sweep.

The PACE CPU test built `blis-native` (same BLIS, `-march=native`) this way,
and it won the sweep.

### bench.yml: is BLAS the bottleneck?
Compiles `tools/dgemm_bench.c` against each BLAS, then runs it with **every
rank busy at once** (like HPL loads the machine), for every layout × BLAS × env
variant. Output `dgemm.csv` columns worth knowing:
- `pct_base_peak`: DGEMM rate vs base-clock peak. Above 100% means the cores
  are boosting.
- `min_ghz`: the lowest clock that could produce this rate.

PACE Genoa: 108.7% of base peak, so cores ran ≥ 2.66 GHz (base is 2.45). If
DGEMM is slow here, no HPL tuning will help.

### tune.yml: the HPL stages
Loops over `hpl_stages` and runs [`tasks/stage.yml`](tasks/stage.yml) for each:

1. **already done?** If `best.json` exists and `hpl_resume` is true, skip
   planning and running (re-parse only). Rerunning tune.yml resumes where it
   stopped. To redo a stage, delete its `best.json` or pass `-e hpl_resume=false`.
2. **plan**: `hplgen.py plan --mode M --stage S`. Writes `case00/`, `case01/`, ...
   and `run_all.sh`. An existing stage dir is moved to `<stage>.prev-<timestamp>`
   first, so old logs are never lost.
3. **drop caches** (only with system tuning).
4. **run**: `bash run_all.sh` in the background (`async`, up to
   `hpl_stage_timeout` = 8 h). It runs each case, writes `status` = `ok` or
   `failed rc=N`, and **keeps going** after a failure.
5. **parse**: `hplgen.py parse` → `results.csv` (every run) + `best.json`
   (fastest PASSED run).
6. **results**: print the top runs plus any `failed` lines.
7. **fetch**: copy `results.csv` and `best.json` back to
   `results/<host>/<mode>/<stage>/`.
8. **mark mode failed** if nothing PASSED. Later stages of that mode are
   skipped, because they need a `best.json`.

Then it prints one summary line per mode from each `final/best.json`.

> A stage with *some* failed cases still counts as success. That's how the
> Ozaki-I crash in the GPU run only showed up as `failed rc=1` in the stage
> output, with `failed=0` in the play recap.

### bringup.yml: first-day checks on new nodes
Everything cheap and safe that the bring-up procedure checks by hand, in order,
then one report. No tuning, no full-size HPL: the HPL part is a few seconds per
mode. Run it after the images exist and the GPU cap is applied, inside an
allocation that holds all the nodes:

```bash
salloc -N 3 --exclusive                      # + --gpus-per-node=4 if Slurm has GPU gres
ansible-playbook build.yml prep.yml bringup.yml
less results/bringup/report.txt
```

| Part | Checks | How |
|---|---|---|
| each node | CPU and NUMA (NPS1, DDR nodes 0-1) against the profile, SMT, DDR size, CXL nodes, GPU count, **GPU power cap on every GPU** (and that the card's minimum allows it), system tuning, images start, work dir on local disk, RDMA NICs and port states, verbs device, host libfabric (2.x? `fi_info -p opx` lists NICs?) and that it loads in both images | `hplgen.py detect`, `nvidia-smi`, `tools/bringup_node.py`, `tasks/libfabric_check.yml` |
| across nodes | Slurm has PMIx, the allocation holds every node, SSH between nodes, PMIx reaches the container on every node, **MPI between every pair of nodes**, unpinned and with every NIC combination, MPI across each node set, MPI in the GPU image (HPC-X) too | `tools/bringup_net.py` on the launcher: `tools/mpi_ping.c` inside the images, started like HPL (`srun --mpi=pmix` → `bringup-rank.sh` → `apptainer exec`, with `--nv` and the job's `CUDA_VISIBLE_DEVICES` for the GPU image, as GPU ranks get) with the `hpl_multi_net` settings |
| tiny HPL | one multi-node sweep case per mode, N sized for ~3 s, through the real `multinode` code path (`tasks/stage.yml`, `rank.sh`), including the "not over TCP" check. GPU only if the power cap was confirmed on every GPU | seeds in `<workdir>/bringup/seed`, sizes in `<workdir>/bringup/hw-smoke.json` |

**The NIC map.** Each MPI test pins one NIC per node (`HPL_NIC_VAR`:
`FI_OPX_HFI_SELECT` for `opx`, `UCX_NET_DEVICES` for `ucx`) and tries every
combination. Behind the cluster's CN5000 switch every combination should
connect; one that doesn't points at a port, cable or the switch (WARN). A NIC
map is only written if MPI fails without pinning but one NIC per node reaches
every other node of a set: then the CPU map goes to
`results/bringup/nic-map.yml`, and `multinode.yml -e @results/bringup/nic-map.yml`
sets each node's NIC in `rank.sh`. Otherwise nothing is pinned (pinning puts
all of a node's ranks on one NIC) and an old `nic-map.yml` is removed. The same
tests would find the cabling on a switchless cluster, where each NIC reaches
only one node: one NIC per node can link 2 nodes there, but not 3.

Checks never stop the playbook; every result lands in the report with PASS,
WARN, FAIL or SKIP, FAILs first, then what to run next. Each MPI test's full
output is in `<workdir>/bringup/net-logs/` on the launcher. Turn parts off with
`-e bringup_net=false` or `-e bringup_smoke=false`; `bringup_step_minutes`
(3) caps each MPI test, since a link that doesn't work can hang.

---

## 6. The planner: `tools/hplgen.py`

Stdlib-only Python (3.8+), so it runs on a bare node. Subcommands:

| Command | Does |
|---|---|
| `peak --hw hw.json` | Rpeak, expected rate, final N and run time |
| `plan --hw hw.json --mode cpu\|gpu --stage S --root DIR` | write the case directories for a stage |
| `parse STAGE_DIR` | logs → `results.csv`, `best.json` (or `dgemm.csv`) |
| `detect [--hw hw.json]` | detected hardware + warnings, as JSON |
| `ddr-nodes` | NUMA nodes that have CPUs, e.g. `0,1` (used to keep HPL off CXL memory) |
| `gpu-affinity --ngpus 4` | `--gpu-affinity ... --cpu-affinity ... --mem-affinity ...` for NVIDIA's `hpl.sh` |

### Sizing maths
- `n_for_seconds(s, rate)`: N so one run takes about `s` seconds:
  N = (1.5 · rate · s)^(1/3), rounded down to a multiple of NB.
  Target CPU sweep: (1.5 × 12 TFLOPS × 60 s)^(1/3) ≈ 102528.
- `n_for_bytes(bytes)`: N = √(bytes / 8), rounded to NB.
  - CPU final: `(ddr_gib − os_reserve_gib) × final_mem_fraction` (plus CXL only if `use_cxl`).
  - GPU final: `count × usable_mem_gib × final_mem_fraction` = 4 × 94 × 0.85 GiB → N = 206848.
- `grids(ranks)`: factor pairs P ≤ Q with Q/P ≤ 4, closest to square first;
  `grids_per_layout` keeps the first one or two. 4 ranks → 2×2, 1×4.
- "Expected rate" = Rpeak × `expected_efficiency`. **It's only used for sizing
  and time estimates.** It doesn't know about FP64 emulation, which is why the
  GPU final was estimated at 18 min and took 85 s.

### Stages and how they chain
Each stage reads the previous stage's `best.json` and narrows the search.

| Stage | What varies | N | Takes from previous |
|---|---|---|---|
| **cpu/sweep** | layout × BLAS × NB × 2 grids | ~`sweep_seconds` per run | — |
| **cpu/fine** | PFACT × RFACT × BCAST × DEPTH (lists in one HPL.dat) × `env_variants` | same | layout, BLAS, NB, grid |
| **cpu/final** | nothing | `final_mem_fraction` of DDR | everything incl. panel settings decoded from T/V |
| **gpu/preflight** | nothing: does NVIDIA HPL run at all? | `preflight_n` (20480) | — |
| **gpu/sweep** | emulation mode × NB × 2 grids | ~`sweep_seconds` at native rate | — |
| **gpu/final** | nothing | `final_mem_fraction` of GPU memory | emulation mode, NB, grid |

### What a case directory holds
```
cpu/sweep/case00/
  case.json    what the planner intended (layout, ranks, threads, blas, N, NBs, grids, env)
  HPL.dat      HPL's input file
  run.sh       standalone launcher; rerun by hand with `bash run.sh`
  hpl.log      HPL's output (tee'd)
  stdout.txt   everything run.sh printed
  status       ok  |  failed rc=N
```

### The generated `run.sh`
**CPU** (template `CPU_RUN`):
```bash
apptainer exec --cleanenv --bind WORKDIR image.sif \
  mpirun -np 128 --map-by ppr:64:socket:PE=1 --bind-to core -x OMP_NUM_THREADS ... \
  numactl --membind=0,1 xhpl-blis-native
```
- `--map-by ppr:64:socket:PE=1`: 64 ranks per socket, 1 core each. With
  `ccd` layout it'd be `ppr:12:socket:PE=8`.
- `numactl --membind=<ddr-nodes>`: keep the matrix in local DDR, never on CXL.
- `--cleanenv` + `APPTAINERENV_*`: start the container with an empty
  environment and forward only the thread/BLAS variables. Without this, host
  modules leaked their compiler settings into the image and broke builds.
- Overrides at the top: `HPL_SIF=""` runs without a container,
  `XHPL=/path/to/xhpl` swaps the binary, `DDR_NODES=""` drops numactl.

**GPU** (template `GPU_RUN`):
```bash
export HPL_EMULATE_DOUBLE_PRECISION=2
apptainer exec --nv --cleanenv --bind $PWD hpc-benchmarks.sif \
  mpirun -np 4 --bind-to none -x HPL_EMULATE_DOUBLE_PRECISION \
  /workspace/hpl.sh --dat $PWD/HPL.dat --gpu-affinity 0:1:2:3 --cpu-affinity ... --mem-affinity ...
```
`--nv` makes the host's NVIDIA driver and GPUs visible inside the container.

Note that **`mpirun` runs inside the container**, using the container's own
MPI. That's simple and works on one node, but it's the main thing standing in
the way of multi-node runs, which use `srun` instead (next subsection).

### Multi-node runs: `multinode.yml`

The cluster has 3 nodes. Each node is first tuned **on its own** with
`tune.yml` (all three in parallel). Then `multinode.yml` runs HPL **across**
nodes as one MPI job, reusing what the single-node runs found.

**Which nodes take part.** GPU HPL needs every node to have the same number of
GPUs, which all three do (4 each), so GPU runs use all 3 nodes (12 GPUs). CPU
HPL gives every rank the same share of the matrix, so the run goes at the
speed of the slowest node. Node 3's EPYC 9355 (64 cores) would hold back the
EPYC 9655 nodes (192 cores each), so CPU runs only use nodes 1 and 2: the
hosts with the launcher's `hw_profile`. Override with `hpl_multi_gpu_hosts` /
`hpl_multi_cpu_hosts`. A mode with fewer than 2 hosts is skipped, so a
1-node inventory (like the PACE tests) runs nothing here.

**Nodes with different CPUs (`hpl_multi_cpu_hetero: true`).** CPU runs then use
every node, and the planner sizes ranks per node so each rank is about equally
fast. The launcher keeps its single-node winner's threads per rank; every other
node gets the threads per rank that match that speed, from its own GFLOPS per
core, and as many whole ranks as fit in each socket (no rank spans two sockets).
If the total has no roughly square P×Q (a prime, say), a rank or two is dropped
from the busiest node. With the expected mix (9655 nodes at 12.7 TFLOPS with
48 ranks × 4 threads, as measured on the team's cxl nodes; a 9355 node at about
5.4): `HPL_RANK_MAP=n1=47:4,n2=47:4,n3=20:3`, 114 ranks on a 6×19 grid. HPL runs
at the slowest rank's pace (here the 9355's, about 255 GFLOPS), so that's about
29 TFLOPS, roughly 15% more than nodes 1-2 alone (25.4). Worth it only if the
measured speeds agree; the planner prints its estimate. Speeds come from each node's own
`tune.yml` result (`results/<host>/cpu/<stage>/best.json`, the deepest stage all
nodes have), else from the profiles' Rpeak × efficiency; they're written to
`<multi workdir>/cpu-nodes.json`. Memory: every rank holds the same share of the
matrix, so the node with the least memory per rank sets N.

How it runs: `run.sh` writes one line per rank to a host file and starts
`srun --distribution=arbitrary --whole --cpu-bind=none`; each `rank.sh` reads its
node's ranks and threads from `HPL_RANK_MAP` and pins itself with `numactl
--physcpubind` (`hplgen.py rank-cpus`): the node's ranks are spread evenly over
its sockets, each taking the next t physical cores of its socket, like
`--map-by ppr:N:socket` in single-node runs. Each rank logs its cores to `hpl.log`. `HPL_RANK_MAP` can be overridden by hand,
but its ranks must add up to P×Q in `HPL.dat`. The split isn't swept yet: only
the grid is. Tested on PACE with a node claiming half its cores (section 10).

**Stages.** Per mode, two stages under `hpl_multi_workdir` (`~/hpl-work/multi`):

| Stage | What varies | N | Takes from |
|---|---|---|---|
| `multi/<mode>/sweep` | process grid only (2 shapes) | ~`sweep_seconds` at all nodes' rate | the launcher's single-node best (final, else earlier stage): layout, threads, BLAS, NB, panel settings, emulation mode |
| `multi/<mode>/final` | nothing | `final_mem_fraction` of all nodes' memory | the multi-node sweep's best grid |

Re-sweeping layouts and NB at full scale would cost hours for little gain, so
only the grid is re-tuned: it's the one setting whose best value depends on
the rank count. 12 GPU ranks try 3×4 and 2×6; 2 nodes × 24 CCD ranks try 6×8
and 4×12. GPU final N with 3 nodes is ≈ √3 × the single-node N (358400 vs
206848).

**How a run starts.** Everything is driven from one node, the **launcher**
(`hpl_multi_launcher`, default: first host in `hpl_nodes`):

```
multinode.yml
  ├─ on every node: tasks/setup.yml (hw.json + hplgen.py, used by rank.sh there)
  └─ on the launcher: tasks/stage.yml for each multi stage
       plan  → hplgen.py plan --hosts node1,node2,node3 --seed-root ~/hpl-work ...
               writes run.sh + rank.sh + HPL.dat per case
       run   → run.sh:
                 1. copy HPL.dat + rank.sh to every node (skipped where identical:
                    shared filesystem, or already copied)
                 2. srun --mpi=pmix --nodes=3 --nodelist=... --ntasks-per-node=4 ... bash rank.sh
                       └─ on each node, once per rank: rank.sh
                            apptainer exec --nv --cleanenv image hpl.sh --dat HPL.dat <affinity>
       parse → results.csv, best.json (same as single-node)
       fetch → results/multi/<mode>/<stage>/
```

**Why `srun` and not `mpirun`.** Single-node runs start `mpirun` *inside* the
container. Across nodes that breaks: `mpirun` would have to start its helper
daemons on the other nodes, outside the container. The usual fixes are a host
MPI that matches the one in the image (hard: Debian's Open MPI 5 vs the
images' own builds) or letting Slurm start every rank. `srun --mpi=pmix`
does the latter: Slurm starts each rank on its node, and the MPI library
inside the container connects to Slurm's PMIx server to find the other ranks.
That's how NVIDIA documents multi-node runs of its HPC-Benchmarks image.

**`rank.sh` (one per MPI rank, runs on that rank's node):**
- Works out per-node settings on the node itself: `ddr-nodes` (CPU: keep the
  matrix out of CXL) or `gpu-affinity` (GPU: which cores and NUMA node go with
  each GPU). Node 3 has a different core count, so these can't be computed once
  on the launcher.
- Starts the container with `--cleanenv`, forwarding only variables whose names
  start with `PMIX_ PMI_ SLURM_ OMPI_ PRTE_` (MPI needs these to find the other
  ranks), `FI_ PSM3_ HFI_ UCX_ NCCL_ NVSHMEM_` (network settings),
  `HPL_ CUDA_ OMP_ BLIS_ OPENBLAS_`, plus the case's own env.
- Overrides like single-node `run.sh`: `HPL_SIF`/`HPL_GPU_SIF`, `XHPL`,
  `DDR_NODES`, `GPU_AFFINITY`, plus `HPL_APPTAINER_ARGS` for extra
  `--bind` mounts (the `opx` network preset uses it for the host's libfabric).

**CPU binding.** CPU runs ask srun for `--cpus-per-task=<threads>
--cpu-bind=cores --distribution=block:block`, so each rank gets whole cores and
ranks fill socket 0 before socket 1 (like `--map-by ppr:N:socket` single-node).
GPU runs use `--cpu-bind=none` and let `hpl.sh --cpu-affinity` bind, with
`--cpus-per-task` = cores ÷ GPUs on the smallest node (64 ÷ 4 = 16, from node 3).

**What it needs (not set up by these playbooks):**
- Slurm with PMIx: `srun --mpi=list` must show `pmix`.
- The same `hpl_workdir` path and images on every node (`prep.yml` does this),
  and `hpl_workdir` on node-local disk. Each node writes its own `hw.json` there,
  so one shared directory for all nodes would mix them up.
- Passwordless SSH between nodes, for the copy step (or a shared
  `hpl_multi_workdir`, then nothing is copied).
- An allocation holding the nodes: run the playbook inside
  `salloc -N 3 --exclusive` or an sbatch job, or add `--jobid=<id>` /
  `--reservation=<name>` to `hpl_srun_args`. If the controller is inside the
  allocation, multinode.yml passes its `SLURM_JOB_ID` to the launcher, so this
  also works when Ansible reaches the launcher over SSH from a head node. If the
  cluster has GPU gres configured, add `--gpus-per-node=4` too.
- For Omni-Path (`hpl_multi_net: opx`, the default): the host's libfabric with
  the `opx` provider, at `hpl_host_libfabric` on every node. See "The network
  between nodes" below.

**Defaults `rank.sh` sets** (set the variable in the environment to override):
- `OMPI_MCA_btl_vader_single_copy_mechanism=none` (CPU): with one container per
  rank, Open MPI's shared-memory single-copy (CMA) path hung 1×Q grids across
  nodes.
- `PMIX_MCA_gds=hash` (CPU and GPU): PMIx's shared-memory store (`gds/shmem`)
  made every rank segfault at startup inside the container on some PACE nodes
  (`PMIX_ERR_FILE_OPEN_FAILURE` in `pmix_shmem.c`).
- `UCX_POSIX_USE_PROC_LINK=n` (CPU and GPU): UCX's shared memory between ranks
  on a node opens the other rank's `/proc/<pid>/fd/N`, which a separate
  container may not (`mm_posix ... Permission denied`). With TCP allowed UCX
  quietly fell back to TCP inside the node; with TCP excluded GPU runs hung.
  Named files in `/dev/shm` work across containers.
- With `HPL_NIC_MAP` set (`host=value,...`, from `hpl_nic_map`), each node sets
  `HPL_NIC_VAR` (the preset's NIC selector) to its own value: the NIC map from
  `bringup.yml`.

**The network between nodes (`hpl_multi_net`).** One setting picks the
transport for both modes. Each value is an entry in `hpl_multi_net_presets`
(`group_vars/all.yml`) holding environment for that mode's ranks;
`multinode.yml` merges it into the stage environment, and `hpl_run_env`
overrides single variables on top (for both modes).

**HPL's data never goes over TCP unless you set `hpl_multi_net: tcp`.** Every
other preset names the MPI transport and, for GPU runs, NCCL's network where it
can, with TCP excluded, so a transport that can't start stops the run with an
error ("PML cm cannot be selected", a UCX "unreachable" error, NCCL "net not
found") instead of quietly falling back. On top of that, `multinode.yml`:
- before running, refuses merged settings (preset + `hpl_run_env`) that select
  TCP: `OMPI_MCA_pml=ob1`, `tcp` in `OMPI_MCA_btl`, a `tcp`/`sockets`/`udp`
  libfabric provider, `NCCL_NET=Socket`, or `UCX_TLS` allowing `tcp`;
- after each stage, prints a "network used" line (the settings plus NCCL's
  `Using network ...`) and stops the play if NCCL used `Socket`.

Start-up still uses IP: Slurm/PMIx and NCCL's bootstrap exchange addresses over
TCP. That is a few small messages, not HPL's traffic.

| `hpl_multi_net` | CPU image (Ubuntu's Open MPI 4.1) | GPU image (HPC-X Open MPI + NCCL) | For |
|---|---|---|---|
| `opx` (default) | `pml=cm`, `mtl=ofi`, provider `opx`; host libfabric bound in | NCCL: its OFI plugin (aws-ofi-nccl) over `opx`, `NCCL_NET=Libfabric`; MPI: UCX with `UCX_TLS=^tcp`; host libfabric bound in | the team's cluster (CN5000 Omni-Path) |
| `ucx` | `pml=ucx`, `UCX_TLS=^tcp` (InfiniBand `rc_mlx5` on PACE) | NCCL: HPC-X's IB plugin (`IBext`), checked after the stage; MPI: UCX with `UCX_TLS=^tcp` | PACE |
| `tcp` | `pml=ob1`, `btl=self,vader,tcp` | `NCCL_NET=Socket` | only on purpose: slow |

There is no "image defaults" setting any more: for the CPU image that meant TCP
on every fabric.

Why each image needs telling:
- **CPU image: TCP by default, on any fabric.** Ubuntu's
  `/etc/openmpi/openmpi-mca-params.conf` in the image turns off UCX, libfabric
  and openib (`pml = ^ucx`, `mtl = ^ofi`, `btl = ^uct,openib,ofi`), so Open MPI
  uses ob1 + TCP. Environment variables override that file, which is what the
  presets do.
- **GPU image:** HPL's bulk traffic goes through NCCL. NCCL's only route to
  Omni-Path is its OFI plugin (`/opt/amazon/aws-ofi-nccl`, loaded with
  `NCCL_NET_PLUGIN`), so `opx` uses it and names its network (`NCCL_NET=Libfabric`):
  without that, NCCL falls back to sockets when it finds no InfiniBand.
  HPC-X's Open MPI (HPL's smaller messages, e.g. pivoting) has only UCX and TCP;
  `UCX_TLS=^tcp` leaves UCX its RDMA transports. On the CN5000 that needs the
  verbs interface; if the CN5000 has none, MPI stops with an error (see below).

**Omni-Path (`opx`) in detail.** Neither image's libfabric has `opx`: the CPU
image has Ubuntu's 1.17 (`psm2`, `psm3`, `verbs`, `tcp`, ...), the GPU image an
AWS EFA build of libfabric 2.1 under `/opt/amazon/efa` (`verbs`, `tcp`, ...).
So `rank.sh` binds a host libfabric with `opx` over the image's copy, through
`HPL_APPTAINER_ARGS`, at the path the image loads it from (`hpl_image_libfabric`):
`/usr/lib/x86_64-linux-gnu/libfabric.so.1` (CPU) and
`/opt/amazon/efa/lib/libfabric.so.1` (GPU). Each mode gets its own host build
(`hpl_host_libfabric.cpu`, `.gpu`), because the vendor's CUDA build of `opx`
forces `FI_HMEM` and aborts at startup unless a GPU is visible. The team found
that on its Omni-Path test nodes (cluster_ansible `docs/16-mpi-fabric.md`):
- `cpu` (default `/apps/libfabric-nocuda/lib/libfabric.so.1`): a build
  without CUDA, as cluster_ansible's `roles/libfabric_cpu` installs;
- `gpu` (default `/usr/lib/x86_64-linux-gnu/libfabric.so.1`): the vendor's CUDA
  build. It must be libfabric 2.x: NCCL's OFI plugin needs symbol version
  `FABRIC_1.8` (PACE's libfabric 1.22 fails with "version `FABRIC_1.8' not
  found"). Without a working GDRCopy it also aborts ("GDRCopy cannot be used"),
  so the GPU preset sets `FI_HMEM_CUDA_USE_GDRCOPY=0`; set it to 1 in
  `hpl_run_env` once gdrdrv is installed and verified.

Both must load under the images' glibc 2.39 (Ubuntu 24.04). A libfabric built
on a newer OS (Debian 13: 2.41, Ubuntu 26.04 newer still) can need symbols the
images don't have.

Before any stage, `multinode.yml` checks this on every node in the node set, for
each mode: the file exists, and `ldd` of the library that loads libfabric
(`mca_mtl_ofi.so`, `libnccl-net-ofi.so`) inside each image, with the bind in
place, finds everything. The host also needs the CN5000 driver loaded (the
container uses the host's `/dev`).

What PACE could test without Omni-Path (section 10):
- CPU: the `opx` route end to end with InfiniBand `verbs` (an RDMA provider,
  like `opx`) standing in, from a host copy of the CPU image's own libfabric
  1.17 bound in. It's the only libfabric on PACE with an RDMA provider: PACE's
  1.22 has `tcp`/`udp`/`sockets` only, the GPU image's 2.1 `efa`/`tcp`/`udp`/`shm`.
- GPU: only that the `opx` preset fails cleanly when its provider is missing
  (no socket fallback). NCCL's OFI plugin needs libfabric 2.x, and there is no
  2.x with an RDMA provider on PACE, so the plugin over RDMA is untested. It
  hung earlier with libfabric's `tcp` provider, which no preset uses now.

If `opx` won't start on the cluster:
- CPU "PML cm cannot be selected": libfabric or the `opx` provider didn't load
  (`fi_info -p opx` on the host; the preflight check's output).
- GPU NCCL "net not found" or a plugin error: same, for the GPU image's bind.
- GPU UCX "unreachable"/"no transport": the CN5000 offers UCX no RDMA transport
  (no verbs device, `ibv_devices`). HPC-X's MPI can't use libfabric, so the
  options are verbs on the CN5000 or a different MPI in the image; running HPL's
  MPI over IP means deciding to (`hpl_run_env: {UCX_TLS: ...}` with `tcp` is
  refused unless `hpl_multi_net: tcp`).

**Running a case by hand:** `bash ~/hpl-work/multi/gpu/sweep/case00/run.sh` on
the launcher, inside the allocation. `SRUN_ARGS=... HOSTS=a,b bash run.sh`
overrides the srun options or node list.

---

## 7. The containers

**Apptainer** (formerly Singularity) is the HPC-friendly container tool: an
image is one read-only `.sif` file, you run it as yourself (no daemon, no
root), and your home/scratch directories are visible inside.

- `apptainer build out.sif recipe.def`: build from a recipe.
- `apptainer pull out.sif docker://...`: convert a Docker image.
- `apptainer exec image.sif cmd`: run a command inside.
- `--bind dir`: make a host directory visible. `--nv`: expose NVIDIA GPUs.
  `--cleanenv`: don't inherit host environment variables.

### CPU image: [`containers/hpl-cpu.def`](containers/hpl-cpu.def)
- Ubuntu 24.04 base, **pinned by digest** so a rebuild gets the same base.
- Installs gcc-14, Open MPI, numactl, hwloc (OpenBLAS only at the end, see below).
- Builds **AOCL-BLIS** (AMD's BLAS) from git at a pinned commit. The build
  fails if the tag moved. `amdzen` config = picks Zen 2/3/4/5 kernels at run time.
- Downloads HPL 2.3 (SHA-256 checked) and builds three binaries:
  `/opt/hpl/bin/xhpl-blis` (gcc-14 + AOCL-BLIS), `xhpl-blis-aocc` (AMD's AOCC
  compiler, LTO, BLIS linked in statically) and `xhpl-openblas`.
- **HPL 2.3's `configure` ignores the BLAS you pass** and links the first one it
  finds from its own list, OpenBLAS first. Images built before 2026-11-03 had
  OpenBLAS installed up front, so their `xhpl-blis` may really have run OpenBLAS
  (the 2026-10-25 PACE `blis` HPL numbers are suspect; `blis-native` from
  compile.yml, the winner there, linked BLIS correctly). The recipe now rewrites
  configure's first BLAS entry, installs OpenBLAS only after the BLIS builds, and
  checks each binary's libraries with `ldd`/`nm`. (Found by the team on the cxl
  nodes, from cluster_ansible.)
- `MARCH` only affects HPL's own code (pivoting, panel work). DGEMM speed comes
  from the BLAS. So `znver5` targets the EPYC 9655, and `x86-64-v4` gives a
  portable image for testing on other AVX-512 machines.
- `%test` checks every binary's libraries resolve.

### GPU image: NVIDIA HPC-Benchmarks 26.02.01
Prebuilt by NVIDIA (pinned digest in `group_vars/all.yml`). `/workspace`
holds `hpl.sh` (HPL-NVIDIA), `hpl-mxp.sh` (mixed-precision HPL-MxP),
`hpcg.sh` and `stream-gpu-test.sh`. FP64 emulation needs ≥ 25.04; Ozaki-II
needs ≥ 26.02.

---

## 8. Hardware profiles

Everything the planner knows about a machine comes from `hardware/<name>.yml`.
Pick one with `hw_profile` (default `epyc9655-rtxpro6000`). `cxl-epyc9655` is
measured on the team's cxl nodes (NPS1, ~755 GiB DDR, 3 TB CXL, tuned layouts
with `halfccd` = two ranks per CCD, and `blis-aocc` first). The competition 9655
profile sweeps those two as well, since they won on the same CPU.

| Field | Used for |
|---|---|
| `cpu.sockets`, `cores_per_socket`, `ccds_per_socket`, `nps` | layouts (ranks × threads), hardware check |
| `cpu.base_ghz`, `dp_flops_per_cycle` | Rpeak (Zen 5 = 32, Zen 4 = 16 FLOPs/cycle) |
| `cpu.march` | compiler flag for compile.yml builds |
| `memory.ddr_gib`, `os_reserve_gib`, `cxl_gib`, `use_cxl` | CPU final N |
| `gpu.count`, `usable_mem_gib`, `fp64_tflops` | GPU final N, GPU Rpeak |
| `tuning.cpu.layouts`, `blas`, `nbs`, `grids_per_layout` | CPU sweep search space |
| `tuning.cpu.fine` | lists of PFACT/RFACT/BCAST/DEPTH for the fine stage |
| `tuning.cpu.env_variants` | runtime BLAS settings to compare (bench + fine) |
| `tuning.*.sweep_seconds` | how long each sweep run should take |
| `tuning.*.final_mem_fraction` | how much memory the final run uses |
| `tuning.*.expected_efficiency` | sizing/time estimates only |
| `tuning.gpu.emulation_modes` | which `HPL_EMULATE_DOUBLE_PRECISION` values to sweep |
| `tuning.gpu.extra_env` | extra env for every GPU run (e.g. `HPL_OOC_MODE: 1`) |

Change tuning without editing the profile:
```bash
ansible-playbook tune.yml -e '{"hpl_tuning_overrides": {"gpu": {"nbs": [256, 512]}}}'
```

---

## 9. The PACE test harness

Before the real hardware arrived, the pipeline was tested on Georgia Tech's
PACE Phoenix cluster. There, Ansible runs **inside a Slurm job**, against
`localhost`:

```
sbatch tests/pace/gpu-rtxpro.sbatch
  └─ #SBATCH: partition, 4 GPUs, 4 tasks × 8 cpus, 256 GB, 2 h
  └─ . tests/pace/common.sh
       HPL_TEST_ROOT=~/scratch/hpl-test     (work + images on scratch, not $HOME)
       module load apptainer
       create .venv with ansible-core 2.19.14 (first time only)
  └─ run_playbooks tests/pace/gpu-rtxpro.yml build.yml
  └─ run_playbooks tests/pace/gpu-rtxpro.yml prep.yml tune.yml
       = ansible-playbook -i tests/pace/inventory.yml -e @tests/pace/gpu-rtxpro.yml ...
```

The vars file (`tests/pace/gpu-rtxpro.yml`) switches profile (`pace-rtxpro`),
points paths at scratch, turns off CPU stages, and sets
`hpl_required_env: [SLURM_JOB_ID, HPL_TEST_ROOT]`. With that, `guard.yml`
refuses to start HPL on a login node by accident.

`tests/pace/multi-cpu.sbatch` and `multi-gpu.sbatch` test `multinode.yml` on
2 shared nodes (8 cores each, or 2 GPUs each, with the `pace-small` and
`pace-rtxpro-2gpu` profiles). They write an inventory of the job's nodes, all
reached over SSH like from a head node, use a node-local
`/tmp/hpl-$USER-<job>` work dir, run `prep.yml tune.yml multinode.yml`, and
copy each node's work dir to `$HPL_TEST_ROOT/<job name>-<job id>/` at the end
(PACE wipes a job's `/tmp`). Both use `hpl_multi_net: ucx` (InfiniBand).
The cluster's `hpl_multi_net: opx` is tested with InfiniBand `verbs` standing in
for the `opx` provider (both RDMA; no TCP):
- `tests/pace/multi-opx.sbatch` (CPU): a host copy of the CPU image's own
  libfabric 1.17 stands in for the host's. Checks the preflight test, the bind
  and Open MPI's `cm`/`ofi` path. Results in `results/pace-multi-opx/`.
- `tests/pace/multi-gpu.sbatch`, second part (GPU): asks for `verbs`, which the
  GPU image's libfabric doesn't have, so it is expected to fail. Checks the
  preflight test and the bind, and that the preset stops instead of falling
  back to sockets.

`tests/pace/bringup-cpu.sbatch` (3 cpu-small nodes) and `bringup-gpu.sbatch`
(2 RTX PRO 6000 nodes, 2 GPUs each) run `prep.yml bringup.yml` with the same
vars files; reports in `results/pace-bringup-{cpu,gpu}/bringup/report.txt`.

---

## 10. What actually happened (worked examples)

### GPU job 14519677: 4× RTX PRO 6000 Blackwell Server Edition, Oct 28 2026
Log: [`hpl-test-gpu-rtxpro-14519677.out`](hpl-test-gpu-rtxpro-14519677.out).
Results: `results/pace-gpu-rtxpro/`. Run directories: `examples/pace-runs/gpu-rtxpro/`.

| Time | Step | Outcome |
|---|---|---|
| 07:27 | build.yml | pulled NVIDIA image (5.4 GB) |
| 07:29 | prep.yml | detected 2× Xeon 6737P + 4 GPUs; estimate 5.5 TFLOPS native |
| 07:30 | gpu/preflight | N=20480 native: **4.05 TFLOPS, PASSED**, so HPL-NVIDIA runs on sm_120 |
| 07:30–07:44 | gpu/sweep | native ~6.1 TFLOPS; **Ozaki-I crashed** ("GPU architecture could not identified"); Ozaki-II 39.2 TFLOPS (NB 512, 2×2) |
| 07:44–07:47 | gpu/final | N=206848, NB 512, 2×2, Ozaki-II: **69.28 TFLOPS in 85 s, PASSED**; 94.6 of 95.6 GiB used per GPU |

Lessons: 2×2 beat 1×4 by about 27%; NB 512 beat 1024; native FP64 was only
measured at N=78848.

### CPU job 14394558: 2× EPYC 9534 (Zen 4, 128 cores), Oct 25 2026
Log: [`hpl-test-cpu-amd-14394558.out`](hpl-test-cpu-amd-14394558.out).
Results: `results/pace-cpu-amd/`.

| Stage | Best | Notes |
|---|---|---|
| dgemm | 5.46 TFLOPS aggregate (ccd, blis) | 108.7% of base peak, cores ≥ 2.66 GHz |
| cpu/sweep | 3.92 TFLOPS: core 128×1, blis-native, NB 224, 8×16 | 3 distinct layouts × 3 BLAS = 9 cases (`numa` and `socket` are both 2 ranks at NPS1, so one is dropped) |
| cpu/fine | 3.91 TFLOPS, `WR11R2C4` | 24 combos × 2 env variants; no real gain over defaults |
| cpu/final | **4.44 TFLOPS** (89% of Rpeak), N=137760 | only 5% of memory (`final_mem_fraction: 0.05`) to keep it short |

### Multi-node jobs on PACE, Nov 14 2026 (Slurm 26.05.4, PMIx v4/v5, InfiniBand)
Logs and results of these runs aren't in git; copies are in this folder on
PACE (`hpl-ansible/hpl-test-*-<job>.out`, `results/pace-multi-*`; work dirs in
`~/scratch/hpl-test/`). Shared nodes, so the numbers check the mechanics, not
performance.

| Job | What | Outcome |
|---|---|---|
| 15643289 | GPU: 2 nodes × 2 RTX PRO 6000 (Server Ed.), Ozaki-II | single-node preflight 2.6 and sweep 18.3–18.5 TFLOPS per node; **multi sweep 25.3 (1×4) / 22.9 (2×2), final N=158720 1×4: 62.1 TFLOPS, PASSED**. One rank per GPU; NCCL over InfiniBand with GPUDirect RDMA |
| 15643288 | CPU: 2 cpu-small nodes × 8 cores | single-node sweeps OK; **multi sweep failed rc=255**: `rank.sh` bound `$hpl_workdir/bin`, which only exists after compile/bench.yml, and Apptainer refuses a missing bind source. Fixed |
| 15643835 | same, after the fix | multi 2×2 **PASSED 599 GFLOPS**, then 1×4 **hung** (ranks in MPI send/recv, nothing on the wire); stuck step cancelled; final 2×2 N=32640 **756 GFLOPS, PASSED** |
| 15644547, 15644920, 15645485 | 1×4 hang, by hand (`~/scratch/hpl-test/b{4,5,6}-<job>/`) | hangs with ob1 + vader + TCP on either interface; passes with TCP only (no vader), with `pml=ucx`, or with `btl_vader_single_copy_mechanism=none` (700 GFLOPS). Ubuntu's MCA config is why TCP was used at all (section 6) |
| 15645557 | full playbook with both fixes | multi sweep 2×4 418 GFLOPS, final N=32640 **724 GFLOPS, PASSED**. That seed had 8 ranks, so no 1×Q grid; the 1×4 fix is only checked by hand. Still TCP: nothing set the transport yet |
| 15647883, 15647947 | network routes, by hand (`~/scratch/hpl-test/b{7,8}-<job>/`) | every rank segfaulted at startup (`PMIX_ERR_FILE_OPEN_FAILURE`, PMIx `gds/shmem`) until `PMIX_MCA_gds=hash`, now a `rank.sh` default. Then 2×2 N=18240 PASSED with `pml=ucx` (515 GFLOPS); with `cm`/`ofi` over PACE's libfabric 1.22 bound in (`tcp` provider, 491); and over the image's own (`verbs`, 545). `opx` with no host libfabric: "PML cm cannot be selected" in 3 s. GPU image: NCCL's OFI plugin rejects libfabric 1.22 ("version `FABRIC_1.8' not found") |
| 15648120 | full playbook, `hpl_multi_net: ucx` | multi sweep 2×4 713.5 GFLOPS, final N=32768 **826 GFLOPS, PASSED** over InfiniBand (TCP final was 724) |
| 15648234 | full playbook, `hpl_multi_net: opx` with PACE's libfabric 1.22 as `hpl_host_libfabric` and `FI_PROVIDER=tcp` in `hpl_run_env` | preflight check passed; multi sweep **1×4 702.6 / 2×2 543.0 GFLOPS, both PASSED**: the `opx` preset's path end to end, with `tcp` standing in for `opx`. Now `tests/pace/multi-opx.sbatch`; results in `results/pace-multi-opx/` |
| 15648119 | GPU network routes through the current `run.sh`/`rank.sh`, by hand (`~/scratch/hpl-test/g1-<job>/`), 2 nodes × 2 GPUs, 1×4 N=54784 | `ucx` preset: **23.1 TFLOPS PASSED**, `Using network IBext_v11`. OFI plugin (`NCCL_NET_PLUGIN` path, image libfabric, `FI_PROVIDER=tcp`): loaded (`Using network Libfabric`, SENDRECV protocol, no GPUDirect over tcp), then **hung** while connecting channels until the 30 min limit; the `tcp` (`NCCL_NET=Socket`) run never started. That made the plugin opt-in for a while; `opx` now uses it, with `NCCL_NET=Libfabric` so NCCL can't fall back to sockets (section 6) |
| 15653739, 15653740 | "no TCP" presets, first try | cancelled: for about 15 min Apptainer couldn't mount any image on PACE (`squashfuse_ll failed to mount ... in 10s`, also on a fresh node); unrelated to the change |
| 15654021 | full playbook, `hpl_multi_net: ucx` with `UCX_TLS=^tcp` | multi sweep 1×4 799.5 / 2×2 503.2, final N=32640 1×4 **735.2 GFLOPS, PASSED**; TCP guard passed |
| 15654022 | full playbook, `opx` with PACE's libfabric 1.22 and `FI_PROVIDER=verbs` | "PML cm cannot be selected" within seconds: 1.22 has no `verbs` (only `tcp`/`udp`/`sockets`). It stopped instead of falling back to TCP |
| 15654385 | full playbook, `opx` with a host copy of the CPU image's libfabric 1.17 and `FI_PROVIDER=verbs` | host-libfabric check passed; multi sweep 1×4 **607.7** / 2×2 **215.1 GFLOPS, both PASSED** (shared nodes, noisy): the `opx` CPU route end to end over RDMA, no TCP |
| 15653741 | GPU, both "no TCP" presets (`ucx`, then `opx`) | **both hung** before HPL started: `UCX ERROR mm_posix ... open(/proc/<pid>/fd/N) Permission denied` between the two ranks on each node. Each rank is its own container, so UCX's shared memory can't open the other rank's `/proc` entry. The earlier passing GPU runs logged the same errors and had fallen back to TCP inside the node. `UCX_POSIX_USE_PROC_LINK=n` (now a `rank.sh` default) removes the errors (`ucx_perftest` between two containers, job 15674066); GPU HPL with it is queued |
| 15674461 | `bringup.yml`, 3 cpu-small nodes, `ucx` | ran end to end. One hung MPI test blocked the following ones (each step asked for all the job's memory): fixed with `srun --overlap` and a clean stop on timeout |
| 15675076 | `bringup.yml` again | 33 PASS, 3 FAIL (the CPU check: `pace-small` describes 8 of 24 cores; now a WARN when the profile matches the job's share). MPI between every pair and across 3 nodes PASSED; tiny CPU HPL on 3 nodes **990.9 GFLOPS, PASSED**; about 5 min in all |
| 15680222, 15680530 | `multinode.yml` with `hpl_multi_cpu_hetero`, 2 cpu-small nodes, the second claiming 4 of its 8 cores (`pace-small-half`) | first try: `srun` refuses `--nodes` with `--distribution=arbitrary` (fixed), and the test's vars file overrode the per-node profile (fixed). Then speeds from each node's sweep (400 vs 226 GFLOPS), `HPL_RANK_MAP=a=8:1,b=4:1`, 12 ranks: 3×4 **403.3** and 2×6 **402.5 GFLOPS, both PASSED** |
| 15681640 | the same on 3 nodes like the cluster (two alike, one claiming half its cores), `ccd` layout (2 threads per rank), sweep and final | `HPL_RANK_MAP=a=4:2,b=4:2,c=2:2`, 10 ranks on 2×5: sweep **752.7**, final N=36480 **942.0 GFLOPS, both PASSED**, each rank on its own cores. But ranks filled socket 0 first (the half node's two ranks both on socket 0; a 9355 rank would have spanned both sockets): now spread per socket |
| 15682043 | again, with per-socket pinning | same split: sweep **788.8**, final N=36608 **856.9 GFLOPS, both PASSED**; the half node's ranks on cores 0-1 and 12-13, one per socket |
Also seen: the PACE Server Edition cards report `power.min_limit` 300 W (and
were set to 480 W), so a 300 W cap is allowed on that SKU. Over SSH, PACE nodes
already see the job's `SLURM_JOB_ID`, so the job-ID pass-through wasn't needed there.

---

## 11. Things that don't exist yet

- **Multi-node on the team's hardware.** `multinode.yml` ran on PACE (2 nodes,
  switched InfiniBand, section 10), not yet on the cluster. Unknowns:
  - PMIx through Apptainer under the team's Slurm.
  - The `opx` provider from inside the images. The CPU route is tested with
    `verbs` standing in; NCCL's OFI plugin over an RDMA provider isn't tested
    anywhere (PACE has no libfabric 2.x with one).
  - Whether HPC-X's UCX finds a verbs device on the CN5000 (GPU runs' MPI).
  - **The CN5000 switch.** The team chose a switch over direct links
    (2026-11-15), so all six NICs share one fabric and every NIC reaches
    every node. Without it, each NIC would reach only the node it's cabled to,
    and nothing in the stack picks a NIC per peer: Open MPI's `cm`/`ofi` and
    NCCL use one NIC per rank or GPU, and OPX's dual-plane mode (on by default
    for CN5000) sends on a second NIC but receives only on its first. Still to
    check: that `bringup.yml` sees every NIC combination connect, where the
    fabric manager runs, and the switch's wall power (it isn't in the 10 kW
    budget in CLAUDE.md).
  - **Both NICs per node at once.** Each rank uses one NIC (the nearest). Using
    both for one rank's traffic (OPX `FI_OPX_MULTI_HFI_STRIPING`, NCCL across
    two NICs) is untested; worth trying once single-NIC runs work.
- **Hybrid CPU+GPU HPL.** CPU and GPU runs are separate; nothing uses both at once.
- **GPU monitoring.** Clocks, temperatures and throttling aren't recorded during
  runs. That matters for four GPUs per chassis near the power cap.
- **Failure reporting.** A failed case inside a stage doesn't fail the
  playbook; look for `failed rc=` in the stage output.
- **Known gaps found reviewing the GPU path (2026-11-15), not fixed yet:**
  - GPU-only runs still need the CPU images: `build.yml` builds both CPU
    images whatever `hpl_run_cpu` says, and `prep.yml` always copies
    `hpl-cpu-znver5.sif` (fails if it wasn't built).
  - The `opx` GPU preset has no `HPL_NIC_VAR`, so a `gpu` entry in
    `hpl_nic_map` does nothing, and `bringup.yml` only maps CPU NICs. Behind
    the switch no map should be needed.
  - `bringup.yml` checks the NVIDIA driver is `gpu_driver_version`
    (610.57.04) and reports the CUDA version it supports, but doesn't compare
    that with the image's CUDA: `apptainer exec --nv hpc-benchmarks.sif nvcc
    --version` must not be newer.
  - **FP64 emulation is off** (2026-11-16): not valid under the Top500 rules
    (section 2, "FP64 emulation"). The PACE profiles still sweep it, behind
    `hpl_allow_fp64_emulation: true`; Ozaki-I crashed on sm_120 there.

---

## 12. Trying things offline

`hplgen.py` only needs Python 3.8+, so you can explore planning on any
laptop. It just writes files and runs nothing. From inside `hpl-ansible/`
in the zip:

```bash
HW=../examples/hw-json/epyc9655-rtxpro6000.json

# Rpeak and estimates for the target box
python3 tools/hplgen.py peak --hw $HW

# Plan the CPU sweep, then look at what it wrote
python3 tools/hplgen.py plan --hw $HW --mode cpu --stage sweep --root /tmp/hpl-try
cat /tmp/hpl-try/cpu/sweep/case00/HPL.dat /tmp/hpl-try/cpu/sweep/case00/run.sh

# Plan the GPU final as if the PACE sweep had run on the target
mkdir -p /tmp/hpl-try/gpu/sweep
cp ../examples/pace-runs/gpu-rtxpro/gpu/sweep/best.json /tmp/hpl-try/gpu/sweep/
python3 tools/hplgen.py plan --hw $HW --mode gpu --stage final --root /tmp/hpl-try

# Re-parse a real run (rewrites results.csv/best.json in that folder; same content)
python3 tools/hplgen.py parse ../examples/pace-runs/gpu-rtxpro/gpu/sweep

# What does this machine look like? (Linux only)
python3 tools/hplgen.py detect
```

Ideas to try: edit a copy of a profile JSON (change `nps`, `final_mem_fraction`,
`nbs`, `layouts`) and see how the plan changes. Compare the generated
`HPL.dat` with the real ones in `examples/pace-runs/`. Read a real `hpl.log`
next to its `case.json`.

For Ansible itself, install it once (`pip install ansible-core==2.19.14`),
then `ansible-playbook site.yml --list-tasks` and `--syntax-check` work
without any hardware. Actually running the playbooks also needs Linux, Apptainer
and internet access the first time (to build or pull the images). The
`smoke-test` profile is meant for a full run on a small x86 machine, but it
hasn't been tried on a laptop.

---

## 13. Glossary

| Term | Meaning |
|---|---|
| **BLAS** | standard linear-algebra library interface; DGEMM is its double-precision matrix multiply |
| **AOCL-BLIS / OpenBLAS** | two BLAS implementations; AOCL-BLIS is AMD's, tuned for Zen |
| **CCD** | Core Complex Die: an 8-core chiplet on EPYC sharing one L3 cache |
| **NUMA / NPS** | Non-Uniform Memory Access; NPS = NUMA nodes per socket (BIOS setting: 1, 2 or 4) |
| **CXL** | Compute Express Link; extra memory that shows up as NUMA nodes without CPUs |
| **THP** | transparent hugepages: 2 MB pages, fewer TLB misses for HPL's big matrix |
| **MPI rank** | one MPI process; HPL's grid is P×Q ranks |
| **OpenMP thread** | a thread inside a rank; BLAS uses them for DGEMM |
| **SIF** | Apptainer's single-file image format |
| **SM 120** | the compute capability of GB202 Blackwell GPUs (RTX PRO 6000, RTX 5090) |
| **NCCL / NVSHMEM** | NVIDIA libraries for moving data between GPUs |
| **Ozaki scheme** | building FP64-accurate matrix multiplies from low-precision tensor-core ones |
| **T/V** | HPL's code for the variant a result line used (e.g. `WR11R2C4`) |
| **Residual check** | HPL's correctness test; scaled residual < 16 → PASSED |
| **Idempotent** | safe to run twice; the second run changes nothing |
