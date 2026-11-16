# Ubuntu 26.04: first-node walkthrough

This document preserves a historical deployment workflow. For the running
competition cluster, use [the source Slurm runbook](27-slurm-source-migration.md)
and [NUC monitoring](22-nuc-monitoring.md). Do not apply the package-based
installation or `make site` instructions below to the active cluster.

All managed nodes now target Ubuntu 26.04 LTS. No reinstallation is needed
on pho-storage1. This walkthrough targets only 192.0.2.10, using the
ubuntu-lab inventory, with ryan as the existing administrator. It does not
use LDAP, configure the triangle network, install GPU software, or enable
Datadog/PDU monitoring. It never mounts, formats, or repartitions the old
md0 array or any data disk. The test export is /srv/ubuntu-lab on the OS disk.

## 1. Prepare this workstation

Run these commands on the workstation, in this repository:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install ansible ansible-lint
make deps
make check
```

If venv is unavailable, install python3-venv with your workstation's package
manager. Ansible runs here; the server only needs Python 3 and SSH, which
your Ubuntu installation already has.

## 2. Set up key login

Use an existing SSH key, or create one if you have none:

```bash
# Only if this key does not already exist:
ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519

ssh-copy-id -i ~/.ssh/id_ed25519.pub ryan@192.0.2.10
ssh -o BatchMode=yes -i ~/.ssh/id_ed25519 ryan@192.0.2.10 true
```

If the key has a passphrase, load it with ssh-add first. Keep the IMC
console and an existing SSH session open during the first security run.
The security role checks key-only login before changing the firewall or
disabling SSH password and keyboard-interactive authentication. It grants
the Ubuntu sudo group passwordless sudo, matching the cluster admin policy.

## 3. Create the lab environment file

```bash
cp .env.ubuntu-lab.example .env.ubuntu-lab
chmod 600 .env.ubuntu-lab
```

The address 192.0.2.10 in this walkthrough is an example. Substitute your
actual node IP or DNS name in the SSH commands and set LAB_NODE_ADDRESS in
.env.ubuntu-lab. The real address belongs only in that ignored file.

Edit .env.ubuntu-lab: verify SSH_KEY and replace SLURM_DB_PASSWORD with a
random password (a hexadecimal password avoids shell quoting problems).
Do not paste passwords into chat. No Datadog keys or PDU address are needed.

Select the lab for every subsequent make command in this shell:

```bash
export INV=ubuntu-lab
export ENV_FILE=.env.ubuntu-lab
make ping
make bootstrap ANSIBLE_ARGS='--ask-become-pass'
```

The become password is ryan's sudo password. Ansible uses the installed
/usr/bin/sudo.ws executable. Ubuntu 26.04's
default sudo-rs can time out with Ansible's password-prompt protocol;
the inventory setting changes only Ansible's executable, leaving the
system sudo alternative alone. Bootstrap installs Ubuntu
development tools and chrony and applies sysctl settings. It does not
perform a full OS upgrade or reboot the node. Rerun bootstrap to check
convergence before proceeding.

## 4. Security and test storage

```bash
make security ANSIBLE_ARGS='--ask-become-pass'
make security-report
```

This enables firewalld, AppArmor, auditd and SSH hardening. It creates an
NFS export under /srv/ubuntu-lab and /apps as a symlink into that directory.
Only localhost is permitted as an NFS client in this lab inventory.
The existing /home/ryan account is left in place. No disk/RAID management
is performed. Inspect any existing /apps path before this step; the role
will refuse to replace a real directory with the symlink.

## 5. Power hooks and Slurm

```bash
make gpu
make slurm
```

Despite its historical name, make gpu also installs CPU governor settings
and Slurm prolog/epilog scripts. With this inventory's has_gpu: false it
does not install NVIDIA packages. make network is a no-op with fabric_mode:
none. CXL is not needed for this test; Slurm handles an absent detection
marker. Slurm uses Ubuntu's matching client/daemon/plugin packages and
PMIx libraries instead of building RPMs. CPU topology is pinned to the
observed 64 threads / 2 sockets / 16 cores per socket / SMT2, with 180000 MiB
reserved for jobs, leaving room for the OS.

On the node:

```bash
sinfo
sudo sacctmgr -i add user ryan account=pho cluster=ubuntu-lab
srun --account=pho --partition=cpu --nodes=1 --ntasks=1 hostname
srun --account=pho --partition=cpu --nodes=1 --ntasks=4 /bin/hostname
```

The existing ryan account needs this scheduler association because it was
not created by make adduser. Run the sacctmgr add command once; check
`sudo sacctmgr show assoc` on later attempts.

Back on the workstation:

```bash
make validate
```

Validation checks both the Ubuntu /var/run/reboot-required marker and the
repository's reboot marker. If either exists, inspect it and schedule the
reboot before continuing; these playbooks never reboot automatically.

## 6. Add the software environment later

```bash
make software
make manifest
```

GCC and OpenMPI compile into /apps and can take hours and substantial disk
space. Check `df -h / /apps` first: Ubuntu currently has a 100 GiB root LV,
even though its OS virtual disk is much larger. Growing that LV or using
data storage is a separate explicit step. Apptainer uses the upstream
Debian package. AMD toolchains remain opt-in through their source URLs;
NVIDIA HPC SDK only runs on GPU hosts. Monitoring is disabled in this lab.

## Scope of verification

Live test completed on pho-storage1 (Ubuntu 26.04.1): bootstrap,
security/storage, CPU governor and power hooks, Munge, MariaDB accounting,
slurmctld and slurmd passed. Single-task and four-task hostname jobs both
completed with exit code 0, and make validate passed with no pending reboot.
The slurmd command uses --systemd without -D; those options are mutually
exclusive. Patched GCC 13.4.0 subsequently built and installed; C, C++,
Fortran, Go and sanitizer smoke tests passed. OpenMPI 5.0.8 subsequently
built and installed; four-rank C, C++ and Fortran MPI_Allreduce tests passed
under mpirun and Slurm PMIx. Remaining software and multiple-node
GPU/RDMA/CXL/monitoring paths still need verification.

make check validates lint, playbook syntax, power calculations and inventory
graphs locally. It does not prove that packages install, services start,
AppArmor profiles fit the workloads, or GPU/RDMA hardware works on Ubuntu.
The staged runs above are the first live integration test. Do not start
with make site; inspect each stage's result before continuing.

Ubuntu Slurm/PMIx package versions are captured by make manifest. Before
competition freeze, record/pin the actual archive revisions and retain
the corresponding packages or an archive snapshot for reproducibility.

References: [Ubuntu OpenSSH](https://ubuntu.com/server/docs/openssh-server/),
[Ubuntu Slurm NVML plugin](https://packages.ubuntu.com/resolute/slurm-wlm-nvml-plugin),
[PMIx layout](https://packages.ubuntu.com/resolute/amd64/libpmix-dev/filelist),
[NVIDIA driver installation](https://docs.nvidia.com/datacenter/tesla/driver-installation-guide/ubuntu.html),
[NVIDIA HPC SDK](https://developer.nvidia.com/hpc-sdk/downloads), and
[Apptainer installation](https://apptainer.org/docs/admin/1.5/installation.html).
