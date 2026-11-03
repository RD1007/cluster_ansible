# cxl_vendor

Reproduces the successful NVIDIA 610 / CUDA 13.3 / Cornelis CN5000 CUDA
12.4.0.0.16 package sequence recovered from the three CXL nodes. The role
is invoked explicitly through `make vendor-stack INV=cxl ENV_FILE=.env.cxl`;
it is not enabled by the ordinary CXL site deployment.

See [the evidence and deployment notes](../../docs/15-cxl-vendor-install.md)
for captured artifacts, signature verification, package versions and the
limits of the reconstruction. Histories, archives, credentials and vendor
DEBs are excluded from version control. The included GPG key is public.
