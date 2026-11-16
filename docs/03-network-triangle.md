# 03 — Network Triangle

## Superseded (2026-11-15): Cornelis CN5000 through a switch

The competition fabric is **Cornelis CN5000 Omni-Path 400G, two NICs per
node, all on one CN5000 switch**. The provider offered ConnectX-7 400G IB,
CN5000 or mixed ConnectX-5/-6 for the NICs (the team chose CN5000), and the
CN5000 either through a switch or as direct links (the team chose the
switch). `inventories/scc26/group_vars/all/fabric.yml` is now
`fabric_mode: none`, like the `cxl` inventory: Omni-Path is set up by
`roles/opa`, and MPI/NCCL reach it through libfabric's `opx` provider, not
IP. The rest of this document describes the old ConnectX-7 RoCE triangle and
is kept for reference only.

### Why not CN5000 direct links (a switchless triangle)

With direct links each NIC reaches only the node it's cabled to: three
separate 2-node fabrics. A 3-node job then needs every rank to send to one
neighbour through NIC A and to the other through NIC B. Nothing in the
software stack does that:

| Layer | What it does with two NICs | Source |
|---|---|---|
| Open MPI `pml cm` + `mtl ofi` (CPU HPL) | one libfabric endpoint, one NIC per rank | hpl-ansible docs, not checked in Open MPI's source |
| libfabric `opx` dual-plane (on by default for CN5000) | opens the second NIC **send-only**; per peer, sends from the NIC whose subnet matches the peer's *primary* NIC; receives only on its primary NIC, so each rank can still hear from only one neighbour. Built for two fabrics that each reach every node; warns at more than two subnets | read in libfabric `main` source (`prov/opx/src/fi_opx_ep.c`, `fi_opx_av.c`), not a release, not tested |
| libfabric `mrail` | fixed rail for small messages, stripes large ones over all rails; no reachability check | `fi_mrail(7)` |
| libfabric `lnx` | combines NICs and picks one per peer, but a NIC counts as reaching a peer whenever both use the same provider, so 3 of the 4 choices per peer are dead links; OPX may not run under it (`FI_PEER`) | read in `prov/lnx/src` |
| NCCL (GPU HPL), OFI plugin | one NIC per GPU (the nearest), assumes it reaches every peer | NCCL behaviour, not checked in source |
| UCX (`pml ucx`, `btl/uct`) | picks devices per peer by reachability, but has no OPX/PSM transport: needs a verbs device on the CN5000 (unconfirmed) and a different subnet prefix per link; doesn't help NCCL | UCX docs; the installed UCX 1.22 has only `ib`, `ib_mlx5`, `rdmacm`, `cma`, `xpmem` |

Pinning each rank to one NIC and laying out the HPL process grid so no rank
needs both neighbours doesn't work either: every HPL rank talks to its whole
process row and column, and a brute-force check of every placement of 12
ranks (4 per node) on every grid from 1×12 to 12×1 found none where each
rank's peers sit on one other node. No MPI library or NCCL relays through a
third node, and relaying over IP would put HPL on TCP.

So without a switch, multi-node HPL would be limited to 2-node runs (GPU: 8
of 12 GPUs, about a third less), unless Cornelis supports receiving on the
second NIC in OPX's dual-plane mode with three subnets, or `lnx` were patched
to pick NICs by cabling. With the switch every NIC reaches every node and the
stack runs as designed.

### Still open with the switch

- ~~The switch's wall power~~: measured 256 W at the PDU (2026-11-15, nothing
  else running), now `power_switch_watts` in `group_vars/all/power.yml`
  (docs/05). That rules out 450 W per GPU (the budget had only ~94 W left);
  the GPU ceiling without the safety margin is now ~437 W.
- Where the fabric manager runs (on the switch or on a node), and enabling
  `roles/opa` for scc26.
- Whether every NIC reaches every node: hpl-ansible's `bringup.yml` tests
  every NIC combination and warns on any that fails.
- Using both NICs for one rank (OPX `FI_OPX_MULTI_HFI_STRIPING`, NCCL over two
  NICs) is untested; each rank uses its nearest NIC.

## The old design: ConnectX-7 RoCE triangle

The switchless ConnectX-7 triangle is declared once, in
`group_vars/all/fabric.yml`; `roles/network_fabric` derives everything
else from it. Full mechanism (per-node loopback, edge routing, PFC,
NCCL/UCX environment) is in that role's `README.md` — this doc covers the
*why* behind the addressing scheme and the RoCE-vs-InfiniBand choice.

## Addressing

Each node gets a stable **/32 loopback** (`fabric_nodes.<host>.loopback`)
that identifies it for MPI/NCCL regardless of which physical edge actually
carries the traffic. Each **edge** is its own `/31` point-to-point subnet
between exactly two nodes' real interfaces. A static `/32` host route to
each peer's loopback, via that peer's direct edge, is enough to reach every
other node — because a 3-node triangle is a *complete graph*: every pair
of nodes already shares a direct edge, so nothing ever needs to transit
through a third node.

```yaml
fabric_nodes:
  scc26-n1: {loopback: 10.42.0.1}
  scc26-n2: {loopback: 10.42.0.2}
  scc26-n3: {loopback: 10.42.0.3}
fabric_edges:
  - {a: scc26-n1, a_if: ens1f0, a_ip: 10.42.12.0, b: scc26-n2, b_if: ens1f0, b_ip: 10.42.12.1, prefix: 31}
  # ...
```

## RoCEv2 (default) vs. InfiniBand

**`ethernet_roce` is the default** because a switchless IB triangle puts
every link in its own IB subnet and needs a *separate* `opensm` running
per link — three subnet managers to keep alive for three links, versus
RoCEv2 letting ordinary IP routing (the `/32` scheme above) do the work
with the tooling already in this repo. `infiniband` is supported as a
flip (`fabric_mode: infiniband`) with the consequence documented here
instead of discovered at 2am the night before benchmarking: **switching to
IB means standing up per-link subnet managers yourself** —
`roles/network_fabric` does not do this.

MTU 9000 (jumbo frames), PFC enabled on priority 3, trust mode `pcp` — see
`roles/network_fabric/tasks/roce.yml`.

## Known limits (see `roles/network_fabric/README.md` for the full list)

- **ECN/DCQCN is not implemented.** No switch exists on this topology to
  mark congested packets — it has to happen adapter-side via `mlxconfig`
  firmware parameters, which needs the physical ConnectX-7s to get right.
- **`NCCL_IB_GID_INDEX=3`** is the commonly-cited RoCEv2 default, not a
  measured one — confirm against `show_gids` on real hardware.
- **CX-7 PCI/port maps in `host_vars/` are all `TBD`** — no hardware
  exists yet to run `lspci -d 15b3:` against.

## Verifying it

```bash
make network      # apply
make net-check      # ping every peer loopback at full MTU 9000, read-only
```
