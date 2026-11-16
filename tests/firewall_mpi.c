#include <mpi.h>
#include <stdio.h>
#include <unistd.h>
int main(int argc,char **argv){
 int rank,size,local,total;char host[256];
 MPI_Init(&argc,&argv);MPI_Comm_rank(MPI_COMM_WORLD,&rank);MPI_Comm_size(MPI_COMM_WORLD,&size);
 local=rank+1;MPI_Allreduce(&local,&total,1,MPI_INT,MPI_SUM,MPI_COMM_WORLD);
 if(total!=size*(size+1)/2){MPI_Abort(MPI_COMM_WORLD,1);return 1;}
 gethostname(host,sizeof(host));printf("FIREWALL_MPI_OK %s rank=%d size=%d\n",host,rank,size);fflush(stdout);
 MPI_Barrier(MPI_COMM_WORLD);MPI_Finalize();return 0;
}
