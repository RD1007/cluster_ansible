* HPL-MxP output saved to a file cert-{N}-hplmxp.rslts
* HPL-MxP input parameters saved to a file cert-{N}-hplmxp.input
* The script (or commands) used to run HPL-MxP saved to a file cert-{N}-hplmxp.run
* HPL-MxP run timestamps saved to a file cert-{N}-hplmxp.tstamps
example outputs:

cert-{N}-hplmxp.rslts
 ****** HPL MxP Result    ******

   EPS           . . . . . . . . . . . . . . . . .          =    2.000000E-16
   Threshold     . . . . . . . . . . . . . . . . .          =    1.600000E+01
 ||Ax-b||_oo     . . . . . . . . . . . . . . . . .          =    8.737455E-14
 ||A   ||_oo     . . . . . . . . . . . . . . . . .          =    2.594294E+05
 ||x   ||_oo     . . . . . . . . . . . . . . . . .          =    7.799867E-06
 ||b   ||_oo     . . . . . . . . . . . . . . . . .          =    9.999990E-01
 ||Ax-b||_oo / (EPS * (||A||_oo * ||x||_oo + ||b||_oo) * N) =    5.599413E-04 ...... PASSED

   N = 258048, NB = 1024, NPROW = 4, NPCOL = 2, SLOPPY-TYPE = 2
      GFLOPS = 4.3468e+05, per GPU =   54335.58 ------ The HPL-MxP performance to report
   LU GFLOPS = 2.4940e+06, per GPU =  311748.98 ------ The performance excluding the iterative solver part

 ****** HPL MxP Result    ******


cert-{N}-hplmxp.input
--n 258048 --nb 1024 --nprow 4 --npcol 2 --gpu-affinity 0:1:2:3


cert-{N}-hplmxp.run
#!/bin/bash
NUMBER=1
# HPL-MxP parameters. NPROW x NPCOL = 4 x 2 = 8 MPI ranks (one per GPU)
ARGS="--n 258048 --nb 1024 --nprow 4 --npcol 2  --gpu-affinity 0:1:2:3"

# Save input parameters
echo "${ARGS}" > cert-${NUMBER}-hplmxp.input

# Initial Timestamp
echo `TZ=America/Chicago date` > cert-${NUMBER}-hplmxp.tstamps

# Launch HPL-MxP with 8 MPI ranks (4 per node). Output Directed to results file
mpirun -np 8 --hostfile ./hostfile ./hpl-mxp.sh ${ARGS} &> cert-${NUMBER}-hplmxp.rslts

# Final Timestamp(note >> to append)
echo `TZ=America/Chicago date` >> cert-${NUMBER}-hplmxp.tstamps



cert-{N}-hplmxp.tstamps
Mon Nov 16 10:05:12 CST 2026
Mon Nov 16 10:06:03 CST 2026




Files to submit
* HPL output saved to a file cert-{N}-hpl.rslts
* HPL input file (HPL.dat) saved to a file cert-{N}-hpl.input
* The script (or commands) used to run HPL saved to a file cert-{N}-hpl.run
* HPL run timestamps saved to a file cert-{N}-hpl.tstamps
* Run configurations saved to a file cert-{N}-configuration.txt
Example submissions for each file are given below

HPL output
cert-{N}-hpl.rslts
================================================================================
HPLinpack 2.3  --  High-Performance Linpack benchmark  --   December 2, 2018
Written by A. Petitet and R. Clint Whaley,  Innovative Computing Laboratory, UTK
Modified by Piotr Luszczek, Innovative Computing Laboratory, UTK
Modified by Julien Langou, University of Colorado Denver
================================================================================

An explanation of the input/output parameters follows:
T/V    : Wall time / encoded variant.
N      : The order of the coefficient matrix A.
NB     : The partitioning blocking factor.
P      : The number of process rows.
Q      : The number of process columns.
Time   : Time in seconds to solve the linear system.
Gflops : Rate of execution for solving the linear system.

The following parameter values will be used:

N      :  102144
NB     :     192
PMAP   : Row-major process mapping
P      :       8
Q      :       8
PFACT  :    Left
NBMIN  :       8
NDIV   :       2
RFACT  :   Crout
BCAST  :  1ringM
DEPTH  :       0
SWAP   : Mix (threshold = 64)
L1     : transposed form
U      : transposed form
EQUIL  : yes
ALIGN  : 8 double precision words

--------------------------------------------------------------------------------

- The matrix A is randomly generated for each test.
- The following scaled residual check will be computed:
      ||Ax-b||_oo / ( eps * ( || x ||_oo * || A ||_oo + || b ||_oo ) * N )
- The relative machine precision (eps) is taken to be               1.110223e-16
- Computational tests pass if scaled residuals are less than                16.0

================================================================================
T/V                N    NB     P     Q               Time                 Gflops
--------------------------------------------------------------------------------
WR01C2L8      102144   192     8     8             514.92             1.3798e+03
HPL_pdgesv() start time Mon Nov 16 09:12:04 2026

HPL_pdgesv() end time   Mon Nov 16 09:20:39 2026

--------------------------------------------------------------------------------
||Ax-b||_oo/(eps*(||A||_oo*||x||_oo+||b||_oo)*N)=   2.01520000e-03 ...... PASSED
================================================================================

Finished      1 tests with the following results:
              1 tests completed and passed residual checks,
              0 tests completed and failed residual checks,
              0 tests skipped because of illegal input values.
--------------------------------------------------------------------------------

End of Tests.
================================================================================


cert-{N}-hpl.input
HPLinpack benchmark input file
Innovative Computing Laboratory, University of Tennessee
HPL.out      output file name (if any)
6            device out (6=stdout,7=stderr,file)
1            # of problems sizes (N)
102144       Ns
1            # of NBs
192          NBs
0            PMAP process mapping (0=Row-,1=Column-major)
1            # of process grids (P x Q)
8            Ps
8            Qs
16.0         threshold
1            # of panel fact
0            PFACTs (0=left, 1=Crout, 2=Right)
1            # of recursive stopping criterium
8            NBMINs (>= 1)
1            # of panels in recursion
2            NDIVs
1            # of recursive panel fact.
1            RFACTs (0=left, 1=Crout, 2=Right)
1            # of broadcast
1            BCASTs (0=1rg,1=1rM,2=2rg,3=2rM,4=Lng,5=LnM)
1            # of lookahead depth
0            DEPTHs (>=0)
2            SWAP (0=bin-exch,1=long,2=mix)
64           swapping threshold
0            L1 in (0=transposed,1=no-transposed) form
0            U  in (0=transposed,1=no-transposed) form
1            Equilibration (0=no,1=yes)
8            memory alignment in double (> 0)



cert-{N}-hpl.run
#!/bin/bash
NUMBER=1
# Save input file
cp HPL.dat cert-${NUMBER}-hpl.input

# Initial Timestamp
echo `TZ=America/Chicago date` > cert-${NUMBER}-hpl.tstamps

# Launch HPL P=8 x Q=8 = 64 MPI ranks. Output Directed to results file
mpirun -np 64 --hostfile ./hostfile ./xhpl &> cert-${NUMBER}-hpl.rslts

# Final Timestamp(note >> to append)
echo `TZ=America/Chicago date` >> cert-${NUMBER}-hpl.tstamps


cert-{N}-hpl.tstamps
Mon Nov 16 09:12:01 CST 2026
Mon Nov 16 09:20:44 CST 2026


cert-{N}-configuration.txt
1) Cluster Name: Example-Cluster
2) Model Name of the System: Custom-built 2U rack servers
3) Vendor: Supermicro
4) Number of compute nodes in the cluster: 2 nodes
5) Compute node processor name and model: AMD EPYC 9124 16-Core Processor
6) Sockets per compute node: 2
7) Cores per socket: 16
8) Processor speed: 3000 MHz
9) Accelerator/Co-Processor: None (CPU-only HPL run)
10) Number and type of accelerator(s)/co-processor(s) per node HPL was executed on: 0
11) FP64 Cores Per Accelerator/Co-Processor that HPL was executed on: N/A
12) System peak power used in watts, including networking equipment: 1450W
13) Number of compute node cores that HPL was executed on: 32 cores per node (64 total)
14) Primary Operating System and version: Rocky Linux 9.4
15) Primary high speed network interconnect: NVIDIA InfiniBand NDR200
16) Memory per Compute node: 256 GB
17) Origin of HPL binary: Netlib HPL 2.3 source built by the team with Open MPI 5.0.3 and AMD AOCL-BLIS 4.2

