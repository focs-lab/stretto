/* Does MPI_Dist_graph_create_adjacent synchronise its members in this MPI? Rank 0 enters it
   DELAY seconds late with an empty graph (no edges anywhere, so no data dependence); every other
   rank prints how long its own call took. A call that returns at once on ranks 1.. does not
   synchronise; one that takes about DELAY seconds waits for rank 0. MPI_Comm_free likewise.
   Build: mpicc -O2 -o ctor_sync ctor_sync.c; run: mpirun -n 3 ./ctor_sync [DELAY] */
#include <mpi.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

int main(int argc, char **argv) {
    MPI_Init(&argc, &argv);
    int rank, delay = argc > 1 ? atoi(argv[1]) : 2;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Barrier(MPI_COMM_WORLD);
    if (rank == 0) sleep(delay);
    MPI_Comm g;
    int none[1] = {0};
    double t0 = MPI_Wtime();
    MPI_Dist_graph_create_adjacent(MPI_COMM_WORLD, 0, none, MPI_UNWEIGHTED, 0, none, MPI_UNWEIGHTED,
                                   MPI_INFO_NULL, 0, &g);
    double t1 = MPI_Wtime();
    if (rank == 0) sleep(delay);
    MPI_Comm_free(&g);
    double t2 = MPI_Wtime();
    printf("rank %d create %.3f s free %.3f s\n", rank, t1 - t0, t2 - t1);
    MPI_Finalize();
    return 0;
}
