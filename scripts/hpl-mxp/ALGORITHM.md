# HPL-MxP submission: algorithm description

Team Phoenix, SCC26. Fill in the bracketed fields from the submitted run's log.

## Implementation

We ran NVIDIA's HPL-MxP implementation (HPL-MxP-NVIDIA), from NVIDIA
HPC-Benchmarks 26.02.04, the bare-metal Open MPI build for CUDA 13
(`nvidia_hpc_benchmarks_openmpi-linux-x86_64-26.02.04`, `cuda13/xhpl_mxp`),
unmodified. It was launched with Slurm (`srun --mpi=pmix`) and linked against
the cluster's Open MPI 5.0.8 and the CUDA 13 cuBLAS and cuSOLVER libraries.
One MPI rank drives one GPU.

| | |
|---|---|
| System | [N] node(s), each 4× NVIDIA RTX PRO 6000 Blackwell Server Edition, 2× AMD EPYC [9655 / 9355] |
| GPUs used | [4 / 12], power limit [450] W each |
| N, NB | [N], [NB] |
| Process grid | [P] × [Q], row-major |
| Low precision (`--sloppy-type`) | 2: IEEE FP16 |
| Other options | `--preset-gemm-kernel 0 --u-panel-chunk-nbs 16 --use-mpi-panel-broadcast 50 --call-dgemv-with-multiple-threads 0 --Anq-device 0 --mpi-use-mpi 1 --prioritize-trsm 0 --prioritize-factorization 1` |

## Algorithm

The benchmark solves Ax = b, with A a dense, non-symmetric N × N matrix, to
64-bit accuracy in two phases: an LU factorization of A in reduced precision,
then iterative refinement in 64-bit precision with those LU factors as the
preconditioner.

**1. Matrix generation.** A and b are generated in parallel on the GPUs with a
pseudo-random generator (cuRAND), following the HPL-MxP reference: a random
non-symmetric matrix whose diagonal is scaled so that it factors stably without
pivoting. A is kept in two copies: in 64-bit precision in host memory (used by
the refinement and the residual check), and converted to FP16 in GPU memory
(used by the factorization).

**2. Low-precision LU factorization (no pivoting), right-looking and blocked by
NB, distributed block-cyclically over the P × Q process grid.** At each step k:
- *Diagonal block:* the NB × NB block A₁₁ is factored in FP32 (cuSOLVER
  `getrf`, without pivoting).
- *Panels:* the column panel A₂₁ and row panel A₁₂ are solved against the
  triangular factors of A₁₁ (L₂₁ = A₂₁U₁₁⁻¹, U₁₂ = L₁₁⁻¹A₁₂). This is done
  by forming the inverses of the triangular factors in FP32 (`trsm`) and
  multiplying in FP32 storage on tensor cores (TF32 inputs, FP32
  accumulation). The panels are then rounded to FP16 and broadcast along
  process rows and columns (MPI broadcast for the first 50% of the steps, NCCL
  after that, per `--use-mpi-panel-broadcast 50`).
- *Trailing update (Schur complement):* A₂₂ ← A₂₂ − L₂₁U₁₂, a matrix multiply
  with FP16 inputs and FP32 accumulation on the GPU tensor cores (cuBLASLt).
  This is where almost all of the 2/3·N³ floating-point operations are.

No precision below 16 bits is used anywhere: the multiply inputs are FP16, and
the panel factorization and triangular solves run in FP32 storage on TF32
tensor cores. The factorization conforms numerically to an LU factorization,
and its operation count is 2/3·N³ + O(N²). No fast matrix-multiply (e.g.
Strassen) is used.

**3. Iterative refinement in 64-bit precision.** Starting from the solution of
the low-precision triangular solves, the implementation runs FGMRES (flexible
GMRES, Intel oneMKL's RCI FGMRES) in FP64, preconditioned with the
low-precision LU factors: each preconditioner application is a forward and a
back substitution with L and U. Residuals r = b − Ax are computed in FP64
against the 64-bit copy of A. Iteration stops when the solution reaches
64-bit accuracy; a run that needs more than 50 iterations is invalid.

**4. Verification.** The HPL harness computes the backward error
‖Ax − b‖∞ / ((‖A‖∞‖x‖∞ + ‖b‖∞) · N · ε), with ε = 2⁻⁵³ (64-bit machine
precision). The run is valid only if it is at most 16.

**5. Performance.** The rate is (2/3·N³ + 3/2·N²) divided by the total time to
solution: the factorization and the iterative refinement. (The log prints this rate and, separately, the
factorization-only rate "LU GFLOPS"; the submitted figure is the former.)

## Result

| | |
|---|---|
| Time to solution | [s] |
| Rate | [GFLOPS] ([per GPU] per GPU) |
| Factorization only (LU GFLOPS) | [ ] |
| Refinement iterations | [ ] (≤ 50) |
| Backward error | [ ] (≤ 16) |
| Log | `results/hpl-mxp-[job]/[case].log` |
