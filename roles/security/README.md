# security

Ubuntu 26.04 uses firewalld, AppArmor, OpenSSH and auditd. Verify key-only
SSH access before disabling password and keyboard-interactive login.
The 00-scc26-hardening.conf snippet precedes Ubuntu/cloud-init defaults;
OpenSSH uses the first value for most directives. The service is ssh.

The sudo group receives passwordless sudo. Firewalld allows SSH, NFS and
the configured Slurm ports and trusts dedicated fabric interfaces.
The lab NFS export accepts localhost only. AppArmor is enabled with the
distribution's profiles; workloads may need additional profile adjustments.
make security-report requires enforcing profiles, an active firewall and
auditd, and a valid sshd configuration.
