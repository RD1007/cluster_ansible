/* MPI ping-pong for bringup.yml: rank 0 exchanges messages with every other rank
 * in turn and prints one line per peer, then "ping done". Shows whether MPI starts
 * across nodes with the chosen network settings, and roughly how fast each link is.
 * Build inside the CPU image: mpicc -O2 mpi_ping.c -o mpi_ping */
#include <mpi.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define BIG (4 << 20) /* bytes, for bandwidth */
#define ITERS 20

static double pingpong(int me, int other, char *buf, int bytes)
{
    double t0 = MPI_Wtime();
    for (int i = 0; i < ITERS; i++) {
        if (me < other) {
            MPI_Send(buf, bytes, MPI_CHAR, other, 0, MPI_COMM_WORLD);
            MPI_Recv(buf, bytes, MPI_CHAR, other, 0, MPI_COMM_WORLD, MPI_STATUS_IGNORE);
        } else {
            MPI_Recv(buf, bytes, MPI_CHAR, other, 0, MPI_COMM_WORLD, MPI_STATUS_IGNORE);
            MPI_Send(buf, bytes, MPI_CHAR, other, 0, MPI_COMM_WORLD);
        }
    }
    return (MPI_Wtime() - t0) / (2.0 * ITERS); /* one-way seconds */
}

int main(int argc, char **argv)
{
    int rank, size, len;
    char name[MPI_MAX_PROCESSOR_NAME] = {0};
    MPI_Init(&argc, &argv);
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &size);
    MPI_Get_processor_name(name, &len);
    char *names = malloc((size_t)size * MPI_MAX_PROCESSOR_NAME);
    MPI_Gather(name, MPI_MAX_PROCESSOR_NAME, MPI_CHAR, names, MPI_MAX_PROCESSOR_NAME,
               MPI_CHAR, 0, MPI_COMM_WORLD);
    char *buf = malloc(BIG);
    memset(buf, rank, BIG);
    for (int peer = 1; peer < size; peer++) {
        if (rank == 0 || rank == peer) {
            int other = rank == 0 ? peer : 0;
            double lat = pingpong(rank, other, buf, 8);
            double t = pingpong(rank, other, buf, BIG);
            if (rank == 0)
                printf("ping %s <-> %s: %.2f us, %.2f GB/s\n", names,
                       names + (size_t)peer * MPI_MAX_PROCESSOR_NAME, lat * 1e6, BIG / t / 1e9);
            fflush(stdout);
        }
        MPI_Barrier(MPI_COMM_WORLD);
    }
    if (rank == 0)
        printf("ping done (%d ranks)\n", size);
    free(buf);
    free(names);
    MPI_Finalize();
    return 0;
}
