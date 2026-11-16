# Additional-user registry

`scripts/enroll-user.py` writes one YAML file per user here after showing the
proposed identity and resource limits. Each file has one unique `enrolled_NAME`
key. Public keys and settings may be committed; never store private keys or
passwords. Directory defaults contain no unrestricted Slurm limits.

Run `make enroll-user` for interactive account/limit onboarding. The preview is
followed by a choice to save only, preflight, create the OS account only, or create
it with Slurm access. The current transport goes through the NUC; neither saving
a record nor choosing preflight creates a live account. See
[the onboarding guide](../../docs/23-competition-access-policy.md#preparing-a-new-user).
