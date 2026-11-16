#include <cuda_runtime.h>
#include <mpi.h>
#include <cstdio>
#include <cstdlib>
#include <unistd.h>

#define CUDA_OK(call) do { cudaError_t e=(call); if(e!=cudaSuccess) { \
  fprintf(stderr,"CUDA failure: %s\n",cudaGetErrorString(e)); MPI_Abort(MPI_COMM_WORLD,2); } } while(0)
__global__ void fill_value(int *p,int value) { *p=value; }
int main(int argc,char **argv) {
  MPI_Init(&argc,&argv);
  int rank=0,size=0,count=0,answer=0;char host[256];
  MPI_Comm_rank(MPI_COMM_WORLD,&rank);MPI_Comm_size(MPI_COMM_WORLD,&size);
  CUDA_OK(cudaGetDeviceCount(&count));
  if(count!=1) { fprintf(stderr,"Expected one visible GPU, got %d\n",count); MPI_Abort(MPI_COMM_WORLD,3); }
  CUDA_OK(cudaSetDevice(0));
  int *send=nullptr,*receive=nullptr;
  CUDA_OK(cudaMalloc(&send,sizeof(int)));CUDA_OK(cudaMalloc(&receive,sizeof(int)));
  fill_value<<<1,1>>>(send,rank+1);CUDA_OK(cudaGetLastError());CUDA_OK(cudaDeviceSynchronize());
  int rc=MPI_Allreduce(send,receive,1,MPI_INT,MPI_SUM,MPI_COMM_WORLD);
  if(rc!=MPI_SUCCESS) MPI_Abort(MPI_COMM_WORLD,4);
  CUDA_OK(cudaMemcpy(&answer,receive,sizeof(int),cudaMemcpyDeviceToHost));
  gethostname(host,sizeof(host));
  printf("GPU_MPI rank=%d size=%d result=%d expected=%d host=%s\n",rank,size,answer,size*(size+1)/2,host);
  CUDA_OK(cudaFree(send));CUDA_OK(cudaFree(receive));MPI_Finalize();
  return size==2 && answer==size*(size+1)/2 ? 0:1;
}
