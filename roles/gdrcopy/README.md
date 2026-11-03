# GDRCopy userspace dependency

Builds NVIDIA GDRCopy 2.6 at commit
`93c606bbcaa10457cbbab93163aa446d902b983d` using `make lib_install`.
The versioned `/opt/gdrcopy/2.6/lib` directory is registered with the dynamic
loader. This resolves the installed Cornelis CUDA libfabric dependency on
`libgdrapi.so.2` without replacing vendor packages or building/loading
`gdrdrv` kernel modules.

The role checks that `fi_info -l` loads and lists OPX. This is an installation
check, not a GPU transfer or application performance test. GDRCopy 2.6 also
offers a driver-dependent DMA-BUF backend; its runtime behavior on these
machines remains part of the deferred application/communication validation.

Sources: [NVIDIA release](https://github.com/NVIDIA/gdrcopy/releases/tag/v2.6),
[upstream build targets](https://github.com/NVIDIA/gdrcopy/blob/v2.6/Makefile).
