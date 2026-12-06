# Team Phoenix at SC26

We were one of ten teams selected for the 2026 Student Cluster Competition. At Georgia Tech, we used Ansible to set up three GPU servers and a small Intel NUC that served as our login node. In Chicago, the six of us used that cluster to run jobs under a 10 kW rack power limit. This repo has our playbooks, the Grafana dashboard we kept on the booth screen, and the notes we used to get the cluster running again when one of the servers failed.

## What happened to cxl09?

On November 16, a network card failed on `cxl09` and we lost access to the machine. Losing four GPUs was only part of the problem. We’d also been using that node as our NFS server. Our other two nodes were healthy, but everyone’s home directory, our shared project files, and even the Slurm binaries they needed to run jobs were on `cxl09`.

We moved the NFS exports to the NUC. We had a verified copy of our source-built Slurm 26.05.6 installation there, so we could put it back at `/utilities/slurm/26.05.6`. For homes and projects, we kept the familiar paths and started with empty directories. The old personal files, project data, and application tree remained on the failed server. [Home migration](docs/29-nuc-shared-homes.md) · [Storage recovery notes](docs/30-nuc-shared-storage.md)

Our first test job stalled on the old NFS mounts. Job 196 was the one that told us the fix worked. It got a GPU on each surviving node, wrote and read files in both a private home and the shared project directory, and finished with exit code `0:0`. We also restored the GCC 13.4.0 module aliases and rebuilt Open MPI 5.0.8 and CPU-only libfabric. A three-rank CPU test and a two-rank CUDA device-buffer test both passed across the two nodes. We retired `cxl09` on November 17. [MPI test results](docs/31-shared-toolchains-and-ssh.md) · [Retirement record](docs/33-cxl09-retirement.md)

## The cluster we finished with

| Host | Team network address | What ran there |
| --- | --- | --- |
| `brainard-6` | `10.0.0.1` | Login, gateway, NFS, Slurm controller and accounting, MariaDB, and monitoring |
| `cxl05` | `10.0.0.5` | Compute jobs and the Cornelis Fabric Manager |
| `cxl07` | `10.0.0.7` | Compute jobs |

Each compute node ran Ubuntu 26.04 LTS with two 96-core AMD EPYC 9655 CPUs and four NVIDIA RTX PRO 6000 Blackwell Server Edition GPUs. That left us with **384 CPU cores and 8 GPUs**. We used Ethernet to log in and manage the machines. MPI jobs communicated over a Cornelis CN5000 Omni-Path switch using libfabric’s OPX provider. [Final inventory](vars/competition-cluster.json)

### Running jobs

We logged in to the NUC with our own SSH accounts and submitted jobs through Slurm. Each of us had a private home under `/shared/home`. Files we wanted teammates to work on went in `/projects/phoenix`. All nodes saw the same software under `/apps` (a link to `/projects/apps`), and the compute nodes mounted `/utilities` read-only.

These were our first checks from the NUC when a job wasn’t starting:

```bash
squeue                 # Is the job waiting or running?
sinfo -Nel             # Which nodes are available?
scontrol ping          # Is the controller responding?
findmnt -T /utilities  # Which mount is providing the Slurm binaries here?
```

The runbooks cover scheduler backups, which modules to load for CPU or CUDA jobs, and how we collected HPL and HPL-MxP inputs, output, and timestamps. [Slurm](docs/27-slurm-source-migration.md) · [MPI modules](docs/31-shared-toolchains-and-ssh.md) · [Benchmark submissions](docs/30-benchmark-submissions.md)

### Watching power at the booth

The competition measured power at the rack’s power distribution unit (PDU), so that’s where we took our readings. Prometheus polled it once a second over SNMP. Our Grafana screen showed rack power alongside GPU utilization and CPU and GPU temperatures. We could watch the load change as a job started, and Alertmanager sent a Discord warning at **9,000 W** and a severe alert at **9,500 W**. That gave us a heads-up before the 10 kW limit even when nobody was looking at the screen. [Booth dashboard and alerts](docs/22-nuc-monitoring.md#live-booth-display-and-pdu-alerts) · [Power thresholds](vars/monitoring-policy.json)

## Finding your way around the repo

- **Cluster setup.** The compute inventory connects through the NUC. The NUC has its own inventory for gateway and monitoring work. [Compute inventory](inventories/cn5000) · [NUC inventory](inventories/nuc) · [DNS and gateway](docs/24-nuc-gateway.md)
- **Accounts and storage.** These are the pieces we used for personal accounts, SSH access on compute nodes, and the replacement NFS shares. [Team identities](vars/team-identities.json) · [Account role](roles/account_identity) · [Slurm PAM role](roles/compute_pam) · [NUC storage playbook](playbooks/nuc_shared_storage.yml)
- **Scheduler and monitoring.** Start here to find the shared Slurm configuration, the Prometheus setup, or the collector behind the rack power graph. [Slurm settings](vars/slurm-source.yml) · [Slurm configuration role](roles/slurm_public_config) · [NUC monitoring](roles/nuc_monitoring) · [Node Exporter](roles/nuc_node_exporter) · [PDU collector](roles/pdu_monitoring)
- **Software and benchmarks.** The version files record what we built against. The HPL directory contains the standalone benchmark playbooks, and the native build scripts live under `scripts/`. [Software versions](vars/software-common.yml) · [Cluster overrides](vars/software-cxl.yml) · [OPX settings](vars/opa-runtime.json) · [HPL playbooks](hpl-ansible) · [Native HPL](scripts/hpl-hetero) · [Native HPL-MxP](scripts/hpl-mxp)

To check a local checkout, install Ansible and ansible-lint, then run `make deps` and `make check`. Use `make help` to see the available targets. The Makefile defaults to the `scc26` hardware and application profile. For operations on the final cluster, use the inventory named in the relevant runbook. [Makefile](Makefile)

We kept the original plan, three-node diagrams, and training inventories because they explain how we got here. If an older guide names `cxl09` as the storage server, it describes the setup before November 16. The packaged Slurm 25.11 and Datadog playbooks, along with the broad `make site` and `make slurm` targets, also belong to earlier deployments. [Original plan](PLAN.md) · [Early architecture](docs/00-architecture.md) · [Final topology](vars/competition-cluster.json)
