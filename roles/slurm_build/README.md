# slurm_build

Historical role name retained by make slurm. Installs Ubuntu 26.04's
slurm-client, slurm-wlm-basic-plugins and libpmix-dev on every node, plus
slurm-wlm-nvml-plugin on GPU nodes. No source builds or RPM distribution.
PMIx uses /usr/lib/x86_64-linux-gnu/pmix2 for the OpenMPI build. Actual
archive package versions are captured by make manifest.
