# Submission scripts (HPL, HPL-MxP)

Produces the files `instructions.md` asks for. Run on a cluster node (Slurm is not
usable yet: `mpirun` over ssh), **from a directory under `/projects`** so every node
sees the same path. `N` in the file names is the submission number (first argument).

| Script | Writes | Default config (validated) |
|---|---|---|
| `cert-hpl.run N` | `cert-N-hpl.{input,rslts,tstamps,run}` | AMD Zen HPL, cxl05+cxl07, N=400128 NB=384 2×2, BCAST=7 DEPTH=1 → 26.15 TF (docs/17), ~27 min |
| `collect-config.sh N` | `cert-N-configuration.txt` | facts read over ssh from `HOSTS` (default cxl05,cxl07) |
| `cert-hplmxp.run N` | `cert-N-hplmxp.{input,rslts,tstamps,run}` | cxl07 alone, N=284672 NB=2048 2×2 FP16 → 542 TF |

```bash
ssh gatech@10.0.0.1 ssh cxl05
REPO=/path/to/cluster_ansible            # checkout visible on the launch node
mkdir -p /projects/submissions/run-1 && cd /projects/submissions/run-1

bash $REPO/scripts/submissions/cert-hpl.run 1
CLUSTER_NAME="..." PEAK_WATTS=... bash $REPO/scripts/submissions/collect-config.sh 1

ssh cxl07; cd /projects/submissions/run-1
bash $REPO/scripts/submissions/cert-hplmxp.run 1
```

Each `.run` file is a copy of the script that ran, with the resolved values appended
as comments. The scripts refuse to overwrite an existing `cert-N-*.rslts`.

## Before a run

- Nodes idle (`uptime`, `nvidia-smi --query-compute-apps=...`); `cert-hplmxp.run`
  refuses busy GPUs itself. GPU cap 450 W.
- `/projects/apps/amd-hpl/xhpl` staged (vendor EULA, not in git; docs/17), or set
  `AMD_HPL_DIR`. `/apps/nvidia-hpc-benchmarks/26.02.04` installed
  (`scripts/hpl-mxp/install.sh`).
- `cert-hplmxp.run` needs `hpl-ansible/tools/hplgen.py` from this repo on the launch
  node (it computes each node's GPU/CPU/NUMA affinity); set `HPLGEN` if it's elsewhere.
- Watch the PDU during HPL: `PEAK_WATTS` for the configuration file is the peak wall
  power, nodes **and** switch, and nothing on the nodes can measure it.

## After a run: check validity before submitting

- HPL: `PASSED` in `.rslts`, and the start/end in `.tstamps` bracket
  `HPL_pdgesv() start/end time`.
- HPL-MxP: `PASSED` (backward error ≤ 16) **and** iterative refinement ≤ 50
  iterations. A run that "completes" can still be invalid (CLAUDE.md, NCCL notes).
- `cert-N-configuration.txt`: read every line; nodes that differ (cxl05 has 755 GiB
  DDR, cxl07 1.48 TiB) are listed per node. Fill the vendor/model with
  `SYSTEM_MODEL`/`VENDOR` if `dmidecode` didn't give useful names.

## Options

- HPL: `HOSTS`, `N`, `NB`, `AMD_HPL_DIR`. cxl09 (64 cores) is deliberately not in the
  default: the AMD binary wants identical nodes; `scripts/hpl-hetero/` is the
  3-node route (untested on these nodes).
- HPL-MxP: `HOSTS`, `GPN`, `N`, `NB`, `NPROW`/`NPCOL`, `MXP_EXTRA`, `MXP_DMABUF`.
  **Multi-node is not validated**: cross-node GPU MPI with ≥2 ranks per node hangs
  with `FI_HMEM_CUDA_USE_DMABUF=1` (set by `nccl-opx`); try `MXP_DMABUF=0`. Size `N`
  from the smallest node: each rank's FP64 share must fit its DDR NUMA node
  (94 GiB cxl05, 189 GiB cxl07/09) at ~80%.
