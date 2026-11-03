/* DGEMM throughput with every rank busy at once, the way HPL loads the machine.
 *
 * Each MPI rank multiplies its own n x n matrices with the threaded BLAS it is
 * linked against (threads from OMP_NUM_THREADS / BLIS_NUM_THREADS / ...). Ranks
 * synchronise before every rep and the slowest rank sets the time, so a CCD
 * cannot boost higher than it would under a full HPL run.
 *
 *   mpicc -O2 dgemm_bench.c -o dgemm-blis -lblis-mt
 *   mpirun -np 24 --map-by ppr:12:socket:PE=8 ./dgemm-blis N [REPS]
 *
 * Rank 0 prints one line per rep (after one warm-up), parsed by hplgen.py.
 */
#include <mpi.h>
#include <stdio.h>
#include <stdlib.h>

/* Fortran BLAS interface: present in BLIS, OpenBLAS and MKL, no header needed */
void dgemm_(const char *transa, const char *transb, const int *m, const int *n,
            const int *k, const double *alpha, const double *a, const int *lda,
            const double *b, const int *ldb, const double *beta, double *c,
            const int *ldc);

int main(int argc, char **argv)
{
    int rank, size;
    MPI_Init(&argc, &argv);
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &size);
    if (argc < 2) {
        if (rank == 0)
            fprintf(stderr, "usage: %s N [REPS]\n", argv[0]);
        MPI_Abort(MPI_COMM_WORLD, 2);
    }
    int n = atoi(argv[1]);
    int reps = argc > 2 ? atoi(argv[2]) : 5;
    /* keeps 3 * n^2 * 8 bytes well inside size_t */
    if (n < 1 || n > 1000000 || reps < 1 || reps > 1000) {
        if (rank == 0)
            fprintf(stderr, "need 1 <= N <= 1000000 and 1 <= REPS <= 1000\n");
        MPI_Abort(MPI_COMM_WORLD, 2);
    }
    size_t nn = (size_t)n * n;
    double *a = malloc(nn * sizeof *a);
    double *b = malloc(nn * sizeof *b);
    double *c = malloc(nn * sizeof *c);
    if (!a || !b || !c) {
        fprintf(stderr, "rank %d: cannot allocate 3 x %d^2 doubles\n", rank, n);
        MPI_Abort(MPI_COMM_WORLD, 1);
    }
    srand48(rank + 1);
    for (size_t i = 0; i < nn; i++) {
        a[i] = drand48() - 0.5;
        b[i] = drand48() - 0.5;
        c[i] = 0.0;
    }

    const char notrans = 'N';
    const double one = 1.0, zero = 0.0;
    const double flops = 2.0 * n * (double)n * n;
    for (int r = -1; r < reps; r++) {   /* r == -1 is the warm-up */
        double t0, dt, tmax;
        MPI_Barrier(MPI_COMM_WORLD);
        t0 = MPI_Wtime();
        dgemm_(&notrans, &notrans, &n, &n, &n, &one, a, &n, b, &n, &zero, c, &n);
        dt = MPI_Wtime() - t0;
        MPI_Reduce(&dt, &tmax, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
        if (rank == 0 && r >= 0)
            printf("dgemm rep=%d n=%d ranks=%d seconds=%.4f gflops=%.1f\n",
                   r, n, size, tmax, size * flops / tmax / 1e9);
    }
    fflush(stdout);
    free(a);
    free(b);
    free(c);
    MPI_Finalize();
    return 0;
}
