/*
 * CPU power burn: every OpenMP thread runs the AVX-512 FMA inner loop of a
 * register-blocked DGEMM (12 independent 8-wide accumulators, so both FMA
 * pipes stay full) for a fixed number of seconds, then prints the rate.
 *
 *   gcc -O3 -march=native -fopenmp cpu_burn.c -o cpu_burn
 *   OMP_PROC_BIND=spread OMP_PLACES=cores ./cpu_burn 300
 *
 * acc = acc * x + y with x = -0.999999999 oscillates and converges slowly:
 * the bits keep toggling (more power than a constant) and the values never
 * become denormal or infinite (which would change the speed).
 */
#include <immintrin.h>
#include <omp.h>
#include <stdio.h>
#include <stdlib.h>

#define ACC 12
#define INNER 1000000L

int main(int argc, char **argv)
{
    const double seconds = argc > 1 ? atof(argv[1]) : 300.0;
    const double t0 = omp_get_wtime();
    double flops = 0.0, sink = 0.0;
    int threads = 1;

#pragma omp parallel reduction(+ : flops, sink)
    {
#pragma omp single
        threads = omp_get_num_threads();
        __m512d acc[ACC];
        const __m512d x = _mm512_set1_pd(-0.999999999);
        const __m512d y = _mm512_set1_pd(1.0 + omp_get_thread_num() * 1e-6);
        for (int i = 0; i < ACC; i++)
            acc[i] = _mm512_set1_pd(0.5 + i * 0.01);
        long blocks = 0;
        while (omp_get_wtime() - t0 < seconds) {
            for (long k = 0; k < INNER; k++)
                for (int i = 0; i < ACC; i++)
                    acc[i] = _mm512_fmadd_pd(acc[i], x, y);
            blocks++;
        }
        flops += (double) blocks * INNER * ACC * 8 * 2;   /* 8 lanes, 2 flops per FMA */
        for (int i = 0; i < ACC; i++)
            sink += _mm512_reduce_add_pd(acc[i]);         /* keep the loop live */
    }

    const double elapsed = omp_get_wtime() - t0;
    printf("cpu_burn: %d threads, %.0f s, %.1f GFLOP/s (fp64 FMA), checksum %.3f\n",
           threads, elapsed, flops / elapsed / 1e9, sink);
    return 0;
}
