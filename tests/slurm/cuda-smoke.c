#include <cuda_runtime_api.h>
#include <stdio.h>
#include <stdlib.h>

int main(void) {
    int n = 0;
    cudaError_t e = cudaGetDeviceCount(&n);
    if (e != cudaSuccess || n != 1) {
        fprintf(stderr, "CUDA count=%d status=%s\n", n, cudaGetErrorString(e));
        return 1;
    }
    void *p = NULL;
    e = cudaMalloc(&p, 1024);
    if (e == cudaSuccess) e = cudaMemset(p, 7, 1024);
    if (e == cudaSuccess) e = cudaDeviceSynchronize();
    if (p) cudaFree(p);
    printf("CUDA visible=%d mask=%s status=%s\n", n,
           getenv("CUDA_VISIBLE_DEVICES") ? getenv("CUDA_VISIBLE_DEVICES") : "unset",
           cudaGetErrorString(e));
    return e == cudaSuccess ? 0 : 1;
}
