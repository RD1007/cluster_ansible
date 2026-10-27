# slurm_compute

Installs Ubuntu's slurmd package without auto-starting an unconfigured
daemon, creates spool/log directories and installs a configless systemd
override pointing to the head. Clears ConditionPathExists so compute
nodes do not need a local slurm.conf. Uses --systemd for native units.
