# Additional-user registry

`scripts/enroll-user.py` writes one YAML file per user here after showing the
proposed identity and resource limits. Each file has one unique `enrolled_NAME`
key. Public keys and settings may be committed; never store private keys or
passwords. Directory defaults contain no unrestricted Slurm limits.
