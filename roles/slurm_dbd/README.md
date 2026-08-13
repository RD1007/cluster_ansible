# slurm_dbd

MariaDB + `slurmdbd`, head node only. Reuses
`build-a-cluster/files/slurm/innodb.cnf` verbatim rather than reinventing
tuning values, and checks for `slurm_acct_db` before creating it so
re-runs don't fail on "database already exists." Installs the `slurm`,
`slurm-perlapi`, and `slurm-slurmdbd` RPMs from `slurm_build`'s shared
output (`disable_gpg_check: true` — these are locally-built, unsigned
packages, matching the old runbook's `--nogpgcheck`).

`slurm_db_password` (from `.env`) is used identically here and in
`slurm_controller`'s `AccountingStoragePass` — a mismatch between the two
is the accounting-equivalent of munge's UID mismatch, so both read the
same single source rather than each hardcoding their own copy.

## Usage

```bash
make slurm    # munge -> slurm_build -> slurm_dbd -> slurm_controller -> slurm_compute
```
