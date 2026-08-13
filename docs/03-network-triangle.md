# 03 — Network Triangle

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
