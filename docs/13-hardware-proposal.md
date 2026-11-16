# 13 — Updated hardware proposal and reconciliation

Source: Team Phoenix Hardware Architecture Proposal supplied by the team
on October 30, 2026. These are proposed configurations and power estimates,
not measurements or confirmation of delivered hardware.

This is the October 30 proposal and its original reconciliation context.
The earlier EPYC 9335 / 210 W assumptions have since been superseded; current
node topology is in `vars/competition-cluster.json` and current power policy
is described in [05](05-gpu-and-power.md). Preserve the estimates below as
proposal history, not as configuration for delivered hardware.

## Proposed node configuration

| Item | Nodes 1 and 2, each | Node 3 |
|---|---|---|
| CPUs | 2 × EPYC 9655, 96 physical cores/socket | 2 × EPYC 9355, 32 physical cores/socket |
| Proposed CPU cap | 360 W/socket, 720 W/node | 240 W/socket, 480 W/node |
| GPUs | 4 × RTX PRO 6000 Blackwell Server Edition | Same |
| Proposed GPU cap | 450 W/GPU, 1,800 W/node | Same |
| Fabric | 2 × ConnectX-7 adapters, one direct connection to each peer | Same |
| DDR | 24 × 32 GB or 24 × 64 GB; choice unresolved | 24 × 64 GB |
| CXL memory | Approximately 1.5 TB | Approximately 1.5 TB |
| Local storage | 2 × 512 GB NVMe | 2 × 2 TB NVMe |
| Chassis | 4U, included air cooling | Same |

The GPU population is uniform; CPU resources are not. Slurm and workload
placement need node-specific CPU topology and memory facts. Keep the
smaller CPU node's resource declaration distinct from nodes 1 and 2.

The proposal describes two CPU-attached DDR NUMA domains and two additional
CXL domains per node. Discover the actual topology and CPU/memory mappings
after BIOS configuration; do not assume fixed NUMA IDs. The partner HPL
profile expects NPS4, which must be reconciled with the proposal's two
CPU-attached domains. DDR capacity on nodes 1 and 2 remains unresolved.

## Power arithmetic from the proposal

The estimated non-CPU/GPU DC load is 664 W/node:

```
70 NICs + 120 CXL + 144 DDR + 30 NVMe + 300 platform/fans = 664 W
```

Using the proposed CPU/GPU caps and the assumed 94% PSU efficiency:

| Quantity | Estimated watts |
|---|---:|
| Four 9655 sockets at 360 W + two 9355 sockets at 240 W | 1,920 DC |
| Other components across three nodes | 1,992 DC |
| Twelve GPUs at 450 W | 5,400 DC |
| Total | 9,312 DC |
| Wall estimate: 9,312 / 0.94 | **9,906.4 AC** |
| Headroom below 10,000 W | **93.6 AC**, approximately **0.94%** |

This is a modeled estimate, not a demonstrated worst-case bound. The
component figures are approximate; validate efficiency, cooling load and
combined workload behavior using PDU measurements.

Two consequences for the current automation:

- Its old approximately 483 W/GPU cap would yield about **10,327.7 W AC**
  using these new CPU/platform inputs.
- Even 450 W/GPU gives about **10,161.7 W AC** if CPUs operate at the
  proposal's nominal 400 W/280 W TDPs instead of the proposed lower caps.

The playbooks set a CPU frequency governor and GPU power limits. They do
not currently configure per-socket 360 W/240 W CPU caps or chassis fast
power brake. Those require a validated firmware/BMC procedure and evidence
that the settings are active. A governor is not a CPU wattage cap.

For comparison only, under this same static model and CPU caps:

```
GPU cap = (wall_budget * (1 - margin) * efficiency - CPU_DC - other_DC) / 12
5% wall-budget margin:  approximately 418.2 W/GPU
10% wall-budget margin: 379.0 W/GPU
```

These illustrate the tradeoff; they are not newly selected or applied
settings. Select the operating margin and validate caps with measurements
before updating the competition inventory and power-math regression cases.

## Software and fabric decisions to reconcile

- **OS:** the proposal says Debian Stable, but the team's later explicit
  decision and current implementation target Ubuntu 26.04 only. Retain
  Ubuntu unless the team explicitly changes that decision.
- **Provisioning:** Warewulf is mentioned in the proposal but is not
  implemented by this repository. Current bootstrap assumes an installed,
  SSH-accessible OS. Warewulf would be a separate provisioning decision.
- **Fabric units:** the intended link rate is 400 **Gb/s**, not 400 GB/s.
  Confirm adapter SKU, cable compatibility and operating mode. ConnectX-7
  supports InfiniBand and Ethernet variants/configurations; NDR refers to
  InfiniBand, while this inventory currently defaults to Ethernet/RoCE.
  InfiniBand subnet-manager setup is not supplied by the current fabric role.
- **GPU monitoring:** the component name is NVIDIA **DCGM**.
- **Head/storage role:** the inventory currently puts head/NFS duties on
  node 1. Node 3 has larger local storage in the new proposal; decide its
  role explicitly rather than silently moving the head node.
- **HPL:** the partner's workload remains unintegrated. Its 9655 profile
  is closer to nodes 1 and 2, but must not be reused as the CPU profile for
  node 3 or the Xeon lab node. Its optional max-GPU-power tuning conflicts
  with the proposed competition caps.

Reference checks:
[AMD EPYC 9005 specifications](https://www.amd.com/content/dam/amd/en/documents/epyc-business-docs/datasheets/amd-epyc-9005-series-processor-datasheet.pdf),
[NVIDIA ConnectX-7 configurations](https://networking-docs.nvidia.com/connectx7hw/introduction).
