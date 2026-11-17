> cxl09 was permanently retired on November 17, 2026. Active compute nodes are cxl05 and cxl07 (384 CPUs, 8 GPUs). The NUC serves all shared storage. Old cxl09 data is unavailable.

# Application agent handoff: Team Phoenix / ValQyriE

Live details checked on November 16, 2026, Chicago time. Recheck availability,
allocations, paths and power settings before launching an application. This is
an application-development handoff, not authorization to reconfigure the cluster.
No passwords, API keys or private key material are included.

## Your workspace and application

Application repository on Ryan's laptop:

```text
/home/ryan/School-Assignments/super-computing/team_phoenix_mystery
origin: git@github.com:ssh51117/team_phoenix_mystery.git
GitHub SSH authentication / local commit identity: RD1007
```

Read its own instructions before editing. The source package is nested under
`ValQyriE-scc-2026.5/`; the outer README describes the competition stages and
submission layout. The source project requires Python >=3.10 and lists NumPy,
SciPy and PySCF, with optional mpi4py, threadpoolctl, pytest and PyTorch extras.
The supplied implementation describes itself as CPU-only. GPU acceleration must
be implemented and verified; having GPUs does not make this starter GPU-enabled.
Inspect the Python version and wheel support before choosing a virtualenv or
container. Do not change the system Python or install packages with sudo pip.

The challenge requires FP64, energy agreement within 1e-10 Ha, every gradient
component within 1e-8, and energies never below E_FCI. Follow the supplied PDF and
harness if details differ. Do not edit generated JSON reports to make them pass.
Each ministage needs `notes.md` describing changes and exact build/run commands.
Use `python -m bench submit-check <submission_dir>` to verify submission layout.
Keep original code, test cases, baselines and reference values available.

Infrastructure repository:

```text
/home/ryan/School-Assignments/super-computing/cluster_ansible
```

It contains current infrastructure changes; do not reset, clean, overwrite or
deploy it as part of application work. The other neighboring `team_phoenix`
directory is an older Georgia Tech course submodule with its own remote and
rdillon9 identity; it is not this application repository.

## Access and host roles

| Host | Private address | Current role |
|---|---|---|
| brainard-6 | 10.0.0.1 | NUC login/gateway, NFS server, sole Slurm controller, slurmdbd/MariaDB, monitoring |
| cxl05 | 10.0.0.5 | Available compute node; teammates are using it |
| cxl07 | 10.0.0.7 | Available compute node; teammates are using it |
| cxl09 | 10.0.0.9 | Offline; do not rely on its files, CPUs, GPUs or services |

Use `rdillon9` for Ryan's application jobs. GitHub username RD1007 is not a Linux
login. As of November 17, Ryan approved passwordless sudo for all six team users
on the NUC and online compute nodes; additional guest accounts remain unprivileged.
Application jobs should still run under personal accounts without host sudo.
`gatech` is the shared administrative account; use it for diagnostics only
when necessary, not as a reason to run applications as host root.

```bash
ssh rdillon9@10.0.0.1
```

Compute SSH goes through the NUC. PAM/Slurm adoption can require an active job
allocation belonging to the connecting personal account. Prefer `srun` for work.
The NUC is the current login node, with no guest VM involved. Never access retired
bigbang0. Private networking, DNS and outbound NAT already work; do not change
firewalls, routes, DNS, DHCP, fabric configuration, drivers or authentication.

An SSH key created on the cluster is not automatically registered with GitHub.
Do not copy laptop private keys to the NUC to solve Git access. Sync your local
checkout or arrange an authorized deploy key instead.

## Hardware currently present

Both online compute nodes have two AMD EPYC 9655 96-core CPUs: 192 physical cores
per node, SMT currently off, and 10 NUMA nodes reported by Linux. Memory includes
CXL domains, so investigate locality with `numactl --hardware` and `lscpu`; do not
assume all capacity has identical latency/bandwidth. Slurm can represent NUMA
domains as sockets; its configured socket count need not equal physical sockets.
Do not change the scheduler's topology to match a superficial `lscpu` comparison.

| Node | Memory reported by `slurmd -C` (MiB) | GPUs |
|---|---:|---|
| cxl05 | 4,639,835 | 4 x NVIDIA RTX PRO 6000 Blackwell Server Edition |
| cxl07 | 2,575,453 | 4 x NVIDIA RTX PRO 6000 Blackwell Server Edition |

Each GPU reports 97,887 MiB, with CUDA compute capability 12.0 (`sm_120`). Use the
right architecture for compiled kernels. The nodes have different memory sizes;
use scheduler-reported available memory for requests rather than copying the
detected total into a job. Query again if hardware changes.

OS is Ubuntu 26.04.1 LTS. Live NVIDIA driver: 610.57.04. GPU power limits at this
inspection were **600 W per GPU on both nodes**, differing from the earlier
500 W policy discussed in the infrastructure work. Flag this to Ryan before
high-power all-GPU runs; do not silently change caps or assume 500 W is enforced.

## Shared storage and local scratch

The NUC now serves storage. Older instructions naming cxl09 as the NFS server are
historical. Paths are consistent on the online nodes:

| Path | Purpose |
|---|---|
| `/shared/home/<username>` | Private personal home (0700), including per-account SSH keys |
| `/projects/phoenix` | Shared team project area, group `phoenix` GID 20000 |
| `/projects/apps` | Shared software installations |
| `/apps` | Symlink to `/projects/apps` |
| `/utilities` | Shared Slurm installation; read-only on compute clients |
| `/var/tmp` | Local disk on each host; not shared or backed up as application data |

Home and project exports are read/write and root-squashed. Do not disable
root-squashing or make private data world-readable to solve a container problem.
Use a distinct directory such as `/projects/phoenix/mystery-rdillon9` and a private
virtualenv. Do not replace teammates' projects or shared software. For example,
from the laptop application checkout, after confirming the destination is yours:

```bash
rsync -a --exclude='.venv/' --exclude='__pycache__/' --exclude='.env*' \
  ./ rdillon9@10.0.0.1:/projects/phoenix/mystery-rdillon9/
```

Do not use `--delete` on shared directories. Important outputs/checkpoints must
reach shared storage; local builds and scratch do not follow a job to another node.

## Software and MPI

Current shared versions: GCC/G++/GFortran 13.4.0, CUDA Toolkit 13.3, OpenMPI 5.0.8,
Slurm 26.05.6, and a CPU-only OPX libfabric under `/apps/libfabric-nocuda`.
The vendor CUDA-enabled libfabric is the default system library. System GCC is
different from the selected GCC module; use `which` and version checks.

Initialize modules explicitly in non-login batch shells:

```bash
source /usr/share/lmod/lmod/init/bash
module use /apps/modulefiles
module load gcc/13.4.0 openmpi/5.0.8
```

Do not depend on old documentation's
`/etc/profile.d/z00-scc26-modulepath.sh`; it was absent on the NUC at inspection.

For CPU-only MPI, load the CPU provider **after** OpenMPI:

```bash
module load libfabric-cpu
```

For GPU-aware MPI, allocate GPUs and use `openmpi/5.0.8` with `cuda/13.3`; do not
load `libfabric-cpu`, since that removes CUDA/HMEM support. OpenMPI's module
currently sets `FI_PROVIDER=opx`, `OMPI_MCA_pml=cm`, `OMPI_MCA_mtl=ofi` and
`FI_HMEM_CUDA_USE_GDRCOPY=0`. Preserve these reviewed workload settings initially.
Do not load a conflicting conda/pip/container MPI or export the CPU libfabric
into a GPU job. If using mpi4py, verify it links to this MPI; build against the
loaded `mpicc` when needed.

Cornelis CN5000 uses the OPX provider over Omni-Path. The RDMA devices are
`hfi1_0` and `hfi1_1`; the `hfi1` module reports version 10.14. The Ethernet-like
`ibp...` interfaces have no IP addresses. That alone does not mean raw OPX is
down; do not invent IPoIB addresses or switch to TCP without investigating.
PMIx uses `gds=hash`. Slurm advertises `pmi2`, `pmix` and specifically `pmix_v5`;
`srun --mpi=pmix` is the established launcher. Job 247's memlock was unlimited
even though the NUC login shell showed 8192 KiB: check the actual job environment.

Earlier two-node CPU MPI and GPU-buffer MPI smoke jobs completed. Those do not
prove this application's MPI, NCCL or GPU performance; validate it separately.

## Scheduling and a safe first smoke job

The Slurm executables are under `/utilities/slurm/26.05.6/{bin,sbin}`. brainard-6
is the sole active controller. `rdillon9` has account `phoenix`, QOS `normal`, and
the default partition is `compute`. The team has no individual caps configured;
that does not make resources reserved by other users available to you.

Check before running:

```bash
/utilities/slurm/26.05.6/bin/scontrol ping
/utilities/slurm/26.05.6/bin/sinfo -Nel
/utilities/slurm/26.05.6/bin/squeue -o '%.18i %.12u %.10T %.12M %.20N %.30j'
```

At inspection job 247 (`gatech`, interactive) was on cxl05 and job 264 (`sshi77`,
base24) on cxl07. These are transient facts. Do not cancel them, attach application
work to someone else's allocation, restart daemons, reboot, or request exclusive
multi-node runs without coordinating with Ryan.

After creating your own Python environment in the nested source directory, adapt
this small import/CLI check before attempting a long benchmark:

```bash
#!/bin/bash
#SBATCH --job-name=mystery-smoke
#SBATCH --account=phoenix
#SBATCH --partition=compute
#SBATCH --nodelist=cxl05
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=4G
#SBATCH --time=00:05:00
#SBATCH --output=mystery-smoke-%j.out
set -euo pipefail
source /usr/share/lmod/lmod/init/bash
module use /apps/modulefiles
module load gcc/13.4.0 openmpi/5.0.8 libfabric-cpu
cd /projects/phoenix/mystery-rdillon9/ValQyriE-scc-2026.5
source .venv/bin/activate
export OMP_NUM_THREADS="$SLURM_CPUS_PER_TASK"
export OPENBLAS_NUM_THREADS="$SLURM_CPUS_PER_TASK"
export MKL_NUM_THREADS="$SLURM_CPUS_PER_TASK"
srun --cpu-bind=cores python -m bench --help
```

Choose cxl07 instead if appropriate, or omit `--nodelist` to let Slurm select an
available online node. Do not submit the template without reviewing its paths.
Use `sbatch` for actual work and inspect `sacct` exit codes afterward. For a GPU
job, request GPUs explicitly, remove `libfabric-cpu`, and verify
`CUDA_VISIBLE_DEVICES`/`nvidia-smi` inside the allocation. One rank per GPU is the
challenge's multi-GPU target, not an appropriate first test.

## Apptainer and bind mounts

Apptainer 1.4.5 is installed locally without setuid. Ubuntu AppArmor has a
path-specific user-namespace profile on cxl05; do not disable AppArmor globally.
Build writable sandboxes on local disk, not in NFS homes. The helper is deployed
on cxl05/cxl07 and works for the six team users:

```bash
apptainer-build-local --sandbox-only Build_final.def
apptainer-build-local --shell /printed/local/sandbox/path --bind "$PWD:/work"
```

Use your own definition file. The helper preserves the caller's working directory
for relative `%files` inputs. Its `--bind` works during builds or shells, supports
files/directories and `:ro`, and prepares missing destinations inside the sandbox.
It uses private local temp/cache/build directories under
`/var/tmp/apptainer/uid-<uid>/`. Slurm's job-private `/tmp` can be 0700, so ordinary
`_apt` inside a fakeroot container cannot write there. The helper supplies separate
container temp directories with appropriate permissions beneath a private parent.
Build-time mount preparation supports single-stage definitions with normal shell
`%setup` sections; unsupported multi-stage/custom-interpreter cases are rejected
rather than rewriting their semantics. Build first and add shell bindings, or
create mount points explicitly, for those advanced definitions.

For native Apptainer, prepare mounts and print the complete native command:

```bash
apptainer-build-local --prepare-bind /printed/local/sandbox/path --bind "$PWD:/work"
```

Run the printed command; replace `shell` with `exec` and append the application
command if appropriate. Keep its temporary mounts. Missing bind destinations are
not automatically created by native `--writable`. Keep data mounts away from
`/tmp`, `/var/tmp`, `/proc`, `/sys` and `/dev`. Container fakeroot is not host sudo
and does not bypass shared-filesystem permissions. Build/open under the same
account on the same node; UID 1000 is `gatech`, not `mdong72` (UID 20005).
Use `set -e` at the start of shell `%post` scripts so a failed apt command does
not turn into hundreds of misleading missing-package/build errors.

## Power, monitoring and deliverables

Team rack limit is **10,000 W**; PDU warning/severe are 9,000/9,500 W. The dedicated
team PDU is the authoritative source, polled every second, not the sum of GPU TDPs.
GPU power caps at this inspection were 600 W each; coordinate high-load work.
Prometheus is local on the NUC at `127.0.0.1:9090`; Grafana at `127.0.0.1:3000`.
The booth URL on the NUC is `http://localhost:3000/d/phoenix-booth?kiosk`.
Do not alter monitoring/alert thresholds as part of optimization. The GPU phoenix
is an activity visualization, not a power-safety control.

The competition fileserver is `140.221.169.150`, SSH username **gtech**, not gatech.
Credentials are supplied privately by Ryan; do not put them in code, scripts or
reports. Confirm required datasets and hidden-case filenames with the challenge
documents rather than inventing paths.

First inspect the code and build a reproducible environment; verify the smallest
valid case and numerical gate, then profile and scale one axis at a time. Record
Slurm job IDs, CPU/GPU counts, affinity, module/environment versions, command lines,
exit codes, correctness results, repeated timings, power trace and code commit.
Put outputs in a unique user-owned directory. Do not claim that a successful
infrastructure smoke test proves application correctness or performance.
