# hpl-ansible

Ansible playbooks that build HPL in Apptainer images, then tune and run it on a
node: CPU HPL (AOCL-BLIS / OpenBLAS) and GPU HPL (NVIDIA HPC-Benchmarks image).
All HPL parameters (N, NB, P×Q, rank/thread layout, BLAS settings) are planned
from a hardware profile and refined by a staged sweep on the real machine.

Target: 2× EPYC 9655, 4× RTX PRO 6000 Blackwell Server, 1.5 TB DDR5 + 1.5 TB CXL
([hardware/epyc9655-rtxpro6000.yml](hardware/epyc9655-rtxpro6000.yml)). Single node only.

## Status

| Part | Tested | Result |
|---|---|---|
| CPU pipeline, end to end | PACE EPYC 9534 (Zen 4, 128 cores), Apptainer 1.5.4, under Slurm | 4.44 TFLOPS final (88% of base-clock peak); see `results/pace-cpu-amd/` |
| GPU pipeline | **Not yet run** on any GPU | Unknown whether NVIDIA HPL supports sm_120 (RTX PRO); `gpu/preflight` answers that |
| Ubuntu 26.04 host | Not tested | The images are Ubuntu 24.04 inside; the host only needs what is listed below |

## What the node needs (not installed by these playbooks)

Your Slurm setup should put these on the HPL node(s):

- **Apptainer ≥ 1.2** (uses `--build-arg`). Test as the Ansible user with
  `apptainer exec docker://ubuntu:24.04 true`. Ubuntu 24.04+ restricts
  unprivileged user namespaces with AppArmor; the official Apptainer packages
  are meant to handle this, but check that command works before anything else.
- **`apptainer build --fakeroot`** working on whichever host builds the images,
  or set `apptainer_build_flags: ""` and build as root.
- **python3** on the node (the planner `tools/hplgen.py` is stdlib-only).
- **NVIDIA driver** new enough for RTX PRO 6000 Blackwell and for the CUDA in
  `hpc-benchmarks:26.02.01`. No CUDA toolkit on the host; the image brings it.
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
| `tune.yml` | `hpl_nodes` | HPL stages: cpu sweep → fine → final, gpu preflight → sweep → final |

Variables you will most likely set (all in [group_vars/all.yml](group_vars/all.yml)):

| Variable | Default | Why change it |
|---|---|---|
| `hpl_workdir` | `~/hpl-work` | Put on fast local disk or scratch |
| `build_dir`, `hpl_copy_images` | repo `build/`, `true` | Set `false` and point `hpl_cpu_sif`/`hpl_gpu_sif` at shared storage if you have it |
| `apply_system_tuning` | `false` | `true` on a dedicated box: THP, NUMA balancing off, CXL demotion off, performance governor, GPU max power (runtime only, until reboot) |
| `hpl_run_cpu`, `hpl_run_gpu`, `hpl_run_bench` | `true` | Skip parts |
| `hpl_tuning_overrides` | `{}` | Narrow the sweep, e.g. `{cpu: {layouts: [core, ccd]}}` |

BIOS settings are manual: NPS4, SMT off, Determinism = Power, max cTDP/PPT,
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
3. **Multi-node (cxl05+cxl07, 26.15 TFLOPS)** uses the permitted AMD Zen HPL
   binary over the Omni-Path fabric, not this container autotuner:
   `sbatch tests/cxl/amd-hpl-multinode.sbatch` (tuned max-N) and
   `amd-hpl-multinode-sweep.sbatch` (re-tune). Stage the vendor binary first and
   point `AMD_HPL_DIR` at it; see `docs/17-multinode-hpl.md`.

Images run with `apptainer exec --cleanenv`; the run scripts forward only the
variables HPL needs (thread counts, BLAS settings, `CUDA_VISIBLE_DEVICES`).
Without this, environment modules on the host leaked into the image and broke
the compiler.

## Results and logs

- Per stage on the node: `$hpl_workdir/{cpu,gpu}/<stage>/case*/` holds
  `HPL.dat`, a standalone `run.sh`, `hpl.log`. Re-planning a stage moves the old
  directory to `<stage>.prev-<timestamp>`.
- Fetched to the controller: `results/<host>/<mode>/<stage>/{results.csv,best.json}`.
- `python3 tools/hplgen.py peak --hw hw.json` prints expected Rpeak and run times.

## Caveats

- Interrupting `ansible-playbook` does not stop a running stage on the node
  (it runs in the background for up to `hpl_stage_timeout`, 8 h). Kill it with
  `pkill -f run_all.sh` on the node.
- GPU FP64 on this card is ~2 TFLOPS native per GPU (≈7.9 total vs ≈16 for the
  CPUs). The GPU sweep tries NVIDIA's FP64 emulation modes; results with
  emulation pass HPL's residual check but are not native FP64.
- Pinned inputs: Ubuntu base image digest, AOCL-BLIS commit, NVIDIA image digest,
  HPL tarball SHA-256. Updating any of them is a deliberate edit in
  `containers/hpl-cpu.def` or `group_vars/all.yml`.
