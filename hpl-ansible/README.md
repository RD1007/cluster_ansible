# hpl-ansible

Ansible playbooks that build HPL in Apptainer images, then tune and run it on a
node: CPU HPL (AOCL-BLIS / OpenBLAS) and GPU HPL (NVIDIA HPC-Benchmarks image).
All HPL parameters (N, NB, P×Q, rank/thread layout, BLAS settings) are planned
from a hardware profile and refined by a staged sweep on the real machine.

Target: 2× EPYC 9655, 4× RTX PRO 6000 Blackwell Server Edition, 768 GB DDR5 + 1.5 TB CXL
([hardware/epyc9655-rtxpro6000.yml](hardware/epyc9655-rtxpro6000.yml)), nodes 1 and 2 of a
3-node cluster; node 3 has 2× EPYC 9355 ([hardware/epyc9355-rtxpro6000.yml](hardware/epyc9355-rtxpro6000.yml)).
Each node is tuned on its own, then `multinode.yml` runs across nodes (see below).

## Status

| Part | Tested | Result |
|---|---|---|
| CPU pipeline, end to end | PACE EPYC 9534 (Zen 4, 128 cores), Apptainer 1.5.4, under Slurm | 4.44 TFLOPS final (88% of base-clock peak); see `results/pace-cpu-amd/` |
| GPU pipeline | PACE 4× RTX PRO 6000 Blackwell **Server** Edition, under Slurm | native FP64 ~6.1 TFLOPS (sweep); 69.3 TFLOPS final with Ozaki-II emulation, **not valid under Top500 rules**; Ozaki-I crashes on sm_120; see `results/pace-gpu-rtxpro/` |
| `multinode.yml` | PACE, 2 shared nodes over InfiniBand: 2 GPUs each, or 8 cores each | GPU 62.1 TFLOPS (4 GPUs, NCCL over IB), CPU 0.72 TFLOPS, both PASSED; not yet over Omni-Path. HOW-IT-WORKS section 10 |
| Ubuntu 26.04 host | Not tested | The images are Ubuntu 24.04 inside; the host only needs what is listed below |

## First day on the cluster

Before any long run, check everything that can be checked quickly:

```bash
salloc -N 3 --exclusive                      # + --gpus-per-node=4 if Slurm has GPU gres
ansible-playbook build.yml prep.yml bringup.yml
less results/bringup/report.txt
```

`bringup.yml` checks each node against its hardware profile (CPU, NUMA, DDR,
CXL, GPUs, the GPU power cap, images, NICs, the host libfabric), then MPI
between every pair of nodes and NIC inside the images (behind the CN5000
switch every NIC should reach every node), and a few-second HPL across the
nodes per mode. It runs nothing long and stops at nothing: the report lists
PASS/WARN/FAIL per check, FAILs first, and what to run next. Only if MPI fails
without pinning a NIC but works with one NIC per node pinned, it writes
`results/bringup/nic-map.yml` for
`ansible-playbook multinode.yml -e @results/bringup/nic-map.yml`.
Details: HOW-IT-WORKS section 5.

## What the node needs (not installed by these playbooks)

Your Slurm setup should put these on the HPL node(s):

- **Apptainer ≥ 1.2** (uses `--build-arg`). Test as the Ansible user with
  `apptainer exec docker://ubuntu:24.04 true`. Ubuntu 24.04+ restricts
  unprivileged user namespaces with AppArmor; the official Apptainer packages
  are meant to handle this, but check that command works before anything else.
- **`apptainer build --fakeroot`** working on whichever host builds the images,
  or set `apptainer_build_flags: ""` and build as root.
- **python3** on the node (the planner `tools/hplgen.py` is stdlib-only).
- **NVIDIA driver 610.57.04** (`gpu_driver_version`; `bringup.yml` checks it on
  every GPU node). No CUDA toolkit on the host; the image brings it.
- **Internet** on the build host (apt, GitHub, netlib, nvcr.io). The node itself
  doesn't need it if images are built elsewhere and copied (`hpl_copy_images`).
- **sudo** for the Ansible user only if you set `apply_system_tuning: true`.

## Hooking it into your playbooks

The plays target two inventory groups. Map them onto your existing groups:

```yaml
# in your inventory
all:
  children:
    build:              # any host with Apptainer + internet; can be the head node
      hosts:
        head01:
    hpl_nodes:          # the node(s) to benchmark
      children:
        slurm_compute:  # your existing group
```

Then, after your Slurm setup:

```yaml
# your site.yml
- import_playbook: slurm.yml
- import_playbook: hpl-ansible/site.yml   # build -> prep -> compile -> bench -> tune
```

or run the stages separately:

| Playbook | Runs on | Does |
|---|---|---|
| `build.yml` | `build` | Builds `hpl-cpu-*.sif`, pulls `hpc-benchmarks.sif` |
| `prep.yml` | `hpl_nodes` | Copies images, optional system tuning, checks hardware against the profile |
| `compile.yml` | `hpl_nodes` | Optional extra xhpl builds (`hpl_compile_variants`); no-op by default |
| `bench.yml` | `hpl_nodes` | DGEMM benchmark per layout/BLAS (~3 min) |
| `tune.yml` | `hpl_nodes` | HPL stages per node: cpu sweep → fine → final, gpu preflight → sweep → final |
| `multinode.yml` | `hpl_nodes` (runs on the launcher) | HPL across nodes via `srun`: grid sweep → final, per mode |
| `bringup.yml` | `hpl_nodes` | First-day checks on new nodes, with a report; not part of `site.yml` (see below) |

Variables you will most likely set (all in [group_vars/all.yml](group_vars/all.yml)):

| Variable | Default | Why change it |
|---|---|---|
| `hpl_workdir` | `~/hpl-work` | Put on fast local disk or scratch |
| `build_dir`, `hpl_copy_images` | repo `build/`, `true` | Set `false` and point `hpl_cpu_sif`/`hpl_gpu_sif` at shared storage if you have it |
| `apply_system_tuning` | `false` | `true` on a dedicated box: THP, NUMA balancing off, CXL demotion off, performance governor, GPU persistence mode (runtime only, until reboot) |
| `hpl_allow_fp64_emulation` | `false` | Allow NVIDIA's Ozaki FP64 emulation (`HPL_EMULATE_DOUBLE_PRECISION` 1/2). Not a valid run under the Top500 rules; `true` only for experiments (PACE GPU tests) |
| `gpu_driver_version` | `610.57.04` | NVIDIA driver `bringup.yml` expects on every GPU node (FAIL if one differs); `""` skips the check |
| `gpu_power_limit_w` | `450` | Per-GPU power cap (team's call, tested against the PDU and temps; on scc26 set by cluster_ansible's power.yml); applied even without `apply_system_tuning` (needs sudo). `max` or `""` (leave alone) |
| `gpu_clock_lock_mhz` | `""` | `"min,max"` MHz clock lock (`nvidia-smi -lgc`), often better GFLOPS/W than a power cap |
| `hpl_run_cpu`, `hpl_run_gpu`, `hpl_run_bench` | `true` | Skip parts |
| `hpl_tuning_overrides` | `{}` | Narrow the sweep, e.g. `{cpu: {layouts: [core, ccd]}}` |

BIOS settings are manual: NPS1 (DDR on NUMA 0-1, CXL on 2-3), SMT off, Determinism = Power, cTDP/PPT 360 W per socket (power budget),
DDR5-6400 at 1 DIMM per channel. `prep.yml` warns if NPS/SMT/memory/GPU count
don't match the profile.

## Running it with Slurm present

The playbooks launch HPL themselves (`mpirun` inside the container over SSH),
not through Slurm. Two ways to keep Slurm from scheduling onto the node meanwhile:

1. **Drain the node** (`scontrol update nodename=X state=drain reason=hpl`), run
   the playbooks normally, resume it afterwards.
2. **Run inside an exclusive job**, as the PACE tests do: an sbatch script runs
   the playbooks against `localhost`. For the SCC26 cxl cluster this is ready to
   go: `sbatch tests/cxl/cpu.sbatch` (from the `hpl-ansible` dir) builds the
   znver5 image and runs bench -> sweep -> fine -> final with the tuned
   `cxl-epyc9655` profile. For other sites, copy `tests/pace/cpu-amd.sbatch` and
   its vars file and change the `#SBATCH` lines (account, QoS, partition; `-C amd`
   is PACE-specific; GPU gres names come from your `gres.conf`). The vars set
   `hpl_required_env: [SLURM_JOB_ID, HPL_TEST_ROOT]`, so they refuse to run
   outside a job.
3. **Multi-node on the cxl nodes (cxl05+cxl07, 26.15 TFLOPS)** was measured with
   the permitted AMD Zen HPL binary under the host Open MPI over Omni-Path, outside
   this pipeline: `sbatch tests/cxl/amd-hpl-multinode.sbatch` (tuned max-N) and
   `amd-hpl-multinode-sweep.sbatch` (re-tune). Stage the vendor binary first and
   point `AMD_HPL_DIR` at it; see cluster_ansible's `docs/17-multinode-hpl.md`.
   This pipeline's own multi-node route is `multinode.yml` (below), not yet run
   on Omni-Path.

Images run with `apptainer exec --cleanenv`; the run scripts forward only the
variables HPL needs (thread counts, BLAS settings, `CUDA_VISIBLE_DEVICES`).
Without this, environment modules on the host leaked into the image and broke
the compiler.

## Multi-node runs

`multinode.yml` (last step of `site.yml`) runs one HPL job across nodes after
`tune.yml` has tuned each node alone. GPU runs use all 3 nodes (12 GPUs); CPU
runs use only the nodes with the launcher's profile (nodes 1-2), because node
3's slower EPYC 9355 would set the pace for everyone. With
`hpl_multi_cpu_hetero: true` CPU runs use all nodes instead, with ranks sized
per node so each is about equally fast (more ranks or fewer cores per rank where
cores are faster; for nodes 1-2 plus node 3, about 15% more than nodes 1-2 alone); run `tune.yml`'s CPU stages on every node first, since their
results set each node's speed. It keeps the
single-node winner's settings, sweeps the process grid at full scale, then
does a final run sized for all nodes' memory. Details and the reasoning are in
[HOW-IT-WORKS.md](HOW-IT-WORKS.md), section 6, "Multi-node runs".

Ranks are started by `srun --mpi=pmix`, one `rank.sh` per rank, each starting
its own container. You need:
- Slurm with PMIx (`srun --mpi=list` shows `pmix`), and the playbook run inside
  an allocation holding the nodes:
  ```bash
  salloc -N 3 --exclusive          # add --gres/--gpus as your Slurm needs
  ansible-playbook multinode.yml   # from a shell inside the allocation
  ```
  or set `hpl_srun_args: "--mpi=pmix --jobid=<id>"`.
- `slurm_node_name` in the inventory if Slurm's node names differ from the
  inventory names.
- Passwordless SSH between nodes (HPL.dat is copied to each), unless
  `hpl_multi_workdir` is on a shared filesystem.
- `hpl_workdir` at the same path on every node, on node-local disk.

| Variable | Default | Why change it |
|---|---|---|
| `hpl_multi_launcher` | first `hpl_nodes` host | Node that runs `srun` and holds the results |
| `hpl_multi_gpu_hosts`, `hpl_multi_cpu_hosts` | automatic | Pick nodes by hand |
| `hpl_multi_cpu_hetero` | `false` | CPU runs on nodes with different CPUs: all nodes, ranks sized per node |
| `hpl_srun_args` | `--mpi=pmix` | `--gpus-per-node=4`, `--jobid=`, `--reservation=` |
| `hpl_multi_net` | `opx` | Network between nodes: `opx` (Omni-Path, the cluster), `ucx` (InfiniBand, PACE), `tcp` (only on purpose) |
| `hpl_host_libfabric` | `cpu: /apps/libfabric-nocuda/lib/libfabric.so.1`, `gpu: /usr/lib/x86_64-linux-gnu/libfabric.so.1` | `opx` only: the host's libfabric with `opx`, per mode: a build without CUDA for CPU runs (the CUDA build aborts without a GPU), the vendor's CUDA build (2.x) for GPU runs |
| `hpl_run_env` | `{}` | Single variables on top of the network preset (`FI_*`, `NCCL_*`, `OMPI_MCA_*`, `UCX_*`); forwarded into the container |
| `hpl_run_multi` | `true` | `false` to skip |

**The network: no TCP unless you ask for it.** Each `hpl_multi_net` value names
the MPI transport (and NCCL's network for GPU runs) with TCP excluded, because
left alone the CPU image's Open MPI uses TCP on any fabric (Ubuntu's MCA config
turns UCX and libfabric off) and NCCL falls back to sockets. A named transport
that can't start stops the run with an error. `multinode.yml` also refuses
`hpl_run_env` settings that would select TCP, prints the network each stage
used, and stops if NCCL used sockets. Only `hpl_multi_net: tcp` runs over IP.
- `opx`: CPU through Open MPI `cm` + libfabric `opx`; GPU through NCCL's OFI
  plugin over `opx`, and HPC-X's MPI through UCX without TCP. Binds the host's
  libfabric (2.x) over the images' own, which have no `opx`; `multinode.yml`
  checks first that it loads inside each image. The CPU route is tested on PACE
  with InfiniBand `verbs` standing in for `opx`; the GPU route (NCCL's OFI
  plugin over RDMA) and the `opx` provider itself aren't tested yet.
- `ucx`: InfiniBand through UCX, tested on PACE.

Details: HOW-IT-WORKS section 6, "The network between nodes".

## Results and logs

- Per stage on the node: `$hpl_workdir/{cpu,gpu}/<stage>/case*/` holds
  `HPL.dat`, a standalone `run.sh`, `hpl.log`. Re-planning a stage moves the old
  directory to `<stage>.prev-<timestamp>`.
- Fetched to the controller: `results/<host>/<mode>/<stage>/{results.csv,best.json}`;
  multi-node runs: `results/multi/<mode>/<stage>/`, work dirs under `$hpl_multi_workdir`.
- `python3 tools/hplgen.py peak --hw hw.json` prints expected Rpeak and run times.

## Caveats

- Interrupting `ansible-playbook` does not stop a running stage on the node
  (it runs in the background for up to `hpl_stage_timeout`, 8 h). Kill it with
  `pkill -f run_all.sh` on the node.
- GPU FP64 on this card is ~2 TFLOPS native per GPU (≈7.9 total vs ≈16 for the
  CPUs). NVIDIA's FP64 emulation (Ozaki-I/II) is much faster but not a valid
  run under the Top500 rules SCC26 uses (integer-arithmetic emulation of FP64),
  so `hpl_allow_fp64_emulation: false` blocks it; only the PACE tests turn it on.
- Pinned inputs: Ubuntu base image digest, AOCL-BLIS commit, NVIDIA image digest,
  HPL tarball SHA-256. Updating any of them is a deliberate edit in
  `containers/hpl-cpu.def` or `group_vars/all.yml`.
