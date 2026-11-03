# 11 — CORE Readiness

Source: the October 7, 2026 SC26 CORE webinar slides in
[SCC26 Core.pptx - SCC26_core.pptx.pdf](../SCC26%20Core.pptx%20-%20SCC26_core.pptx.pdf).
This replaces the earlier provisional mapping. The slides give the
evaluation format and category scores, although not every scoring detail.

## Format and scoring

Slides 4–6 and 11 describe a Day 2 interview at the team's table, before
certification/verification. It includes a hands-on section and Q&A.
Judges want to understand what the team did, why, and how it is actually
used. A fully mature production platform is not required.

| Category | Points | Share |
|---|---:|---:|
| HPC Account and Job Management | 20 | 40% |
| Monitoring | 8 | 16% |
| Network Security | 8 | 16% |
| Software Management | 8 | 16% |
| Overall Learnings | 6 | 12% |
| **Total** | **50** | **100%** |

The hands-on section is expected to take 10–15 minutes. Q&A answers
should take about two minutes each. Online syntax searches are permitted
within the committee's stated limits. Slide 6 mentions bonus opportunities
for the three category questions without specifying exact bonus values.

## Highest priority: project onboarding and offboarding

Slide 5 explicitly asks teams to create a project Linux group and a
non-home project directory with group permissions, then onboard users.
Judges want to see user/team separation and inspect job execution.
They may later try SSH to verify that temporary accounts were deleted.

Rehearse this sequence on the lab:

1. Create a project group and a dedicated shared project directory.
2. Add at least two ordinary users, SSH keys and project membership.
3. Show member collaboration, permission inheritance for new files, and
   denied access for an unrelated user.
4. Create project-appropriate Slurm accounts/associations and submit a
   small job as an ordinary user from the project directory.
5. Inspect and cancel a job; explain its resource requests.
6. Remove temporary users' scheduler and Linux login access, then verify
   fresh SSH attempts fail. Handle retained project data deliberately.

Current implementation: `playbooks/adduser.yml` and `roles/users_ssh`
provide user/key provisioning and an association to the existing cluster
Slurm account. They do **not** implement project-group provisioning,
project directories/permission inheritance, project-specific Slurm account
creation, or offboarding. These remain implementation and rehearsal gaps.
On non-LDAP clusters, `make adduser` also requires a public key; it is
not a complete project onboarding command.

## Current coverage and remaining evidence

| Area | Existing implementation/evidence | Remaining work |
|---|---|---|
| Accounts/projects | `users_ssh`, `adduser.yml`, sudo-group policy | Complete and rehearse the project lifecycle above |
| Job management | Slurm/Munge/accounting; successful lab jobs | Ordinary-user submission, inspection, cancellation and project separation |
| Networking/security | Fabric role, firewalld, AppArmor, SSH hardening, auditd; lab security checks passed | Verify intended exposure and connectivity on the competition network |
| Monitoring | Datadog/PDU/GPU roles exist; lab monitoring is disabled | Establish and actually use a slowdown-investigation workflow |
| Software | GCC 13.4/OpenMPI 5.0.8 built and tested; Lmod/Apptainer/Spack roles exist | Verify remaining tools and demonstrate differing project dependencies |
| Learnings | GCC/glibc patch, PMIx discovery fix, Ubuntu sudo compatibility experience | Students explain symptoms, investigation, solution and tradeoffs |

Lab results establish single-node behavior, not multi-node fabric,
competition-hardware or monitoring readiness. See the
[Ubuntu walkthrough](12-ubuntu-single-node.md) for the tested scope.

## Network security: review actual exposure

Slide 8 says the committee will check open ports or vulnerabilities on
Day 2 and deduct points for findings. It specifically calls out closed
ports and databases without default passwords. An active firewall alone
does not establish that only intended clients can connect.

Before competition deployment:

- Review the public-zone SSH/NFS rules and Slurm ports 6817–6819. Restrict
  sources and only open services on hosts that need them.
- Replace the general NFS client default `*` with explicit competition
  clients. The lab already overrides this to localhost.
- Verify database listener addresses and credentials, rather than relying
  solely on distribution defaults or firewall rules.
- Verify effective SSH settings, root-login restrictions, temporary-account
  removal and intended administrator privileges.
- Explain management, compute-fabric and storage traffic separation and
  how node names resolve without hard-coded addresses in job scripts.

These are review items, not changes deployed by this document.

## Prepare short answers grounded in actual use

For monitoring (slide 7), rehearse a sluggish-job investigation: inspect
queue/node state, CPU/memory pressure, storage/I/O, logs and GPU/power
metrics where applicable. Explain which observations distinguish causes
and what action follows. Standard Linux tools support a good answer;
established processes and HPC-specific considerations support a stronger one.

For software (slide 9), demonstrate compiler/MPI selection and an application
environment. Explain modules, containers and package management with
examples the team has actually used. Provenance (`versions.yml`, recorded
patches and `make manifest`) supports this explanation; the slides do not
assign it a separate scoring category.

For overall learnings (slide 10), prepare specific stories. The Ubuntu
sudo-rs/Ansible issue, GCC/glibc compatibility patch and PMIx include-path
fix are available examples. Students should understand why the remedies
worked rather than memorize commands.
