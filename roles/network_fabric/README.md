# network_fabric

Everything derives from `group_vars/all/fabric.yml` — change the wiring
there, not here. No-ops on `fabric_mode: none` (Pho has no switchless
triangle) the same way `cxl_memory` no-ops without CXL hardware.

1. **Per-node loopback** — a `fabric0` dummy interface carrying this node's
   `fabric_nodes[<host>].loopback` /32. MPI/NCCL bind to this identity
   regardless of which physical edge ends up carrying traffic.
2. **Edge interfaces** — one NetworkManager connection per edge touching
   this node (a 3-node triangle means exactly 2), each with the static
   route to that edge's specific peer's loopback baked in. Since the
   triangle is a complete graph on 3 nodes, every peer is reachable via a
   direct edge — no transit routing needed.
3. **`/etc/hosts`** — every node's hostname gets a `<host>-fabric` alias
   pointing at its loopback, so an MPI hostfile or `NCCL_SOCKET_IFNAME`
   lookup can opt into the fabric identity without touching how the plain
   hostname already resolves.
4. **RoCE tuning** (`fabric_mode: ethernet_roce` only) — PFC enabled on
   priority 3 via `mlnx_qos --trust pcp --pfc <bitmap>`.
5. **MPI/NCCL environment** — written to `/etc/profile.d/scc26-fabric.sh`
   until `roles/lmod` (Phase 8) supersedes it with a proper modulefile.

## Known limits

- **ECN/DCQCN is not implemented.** On a switchless link there's no switch
  to mark congested packets — it has to happen adapter-side via `mlxconfig`
  firmware parameters (`CNP_802P_PRIO`, `ROCE_CC_PRIO_MASK`), which needs
  the physical ConnectX-7s to get right. See `docs/03-network-triangle.md`.
- **`infiniband` mode gets the IP-level pieces (loopback, edges, routes,
  `/etc/hosts`) but not a subnet manager.** A switchless IB triangle needs
  a separate `opensm` per link (every link is its own subnet) — not built
  here. `ethernet_roce` is the default specifically to avoid this.
- **Install NVIDIA/Mellanox vendor tools providing `mlnx_qos` before RoCE setup.**
  Ubuntu's archive does not carry `mlnx-tools`; the role checks the command
  before making fabric changes. Vendor tool installation and adapter firmware
  remain hardware-specific. NetworkManager is restricted to dedicated fabric
  ports so Ubuntu's existing management renderer retains its interfaces.
- **`NCCL_IB_GID_INDEX=3`** is the commonly-cited RoCEv2 default, not a
  measured one — confirm against `show_gids` on real hardware.

## Usage

```bash
make network      # apply
make net-check     # ping every peer loopback at full MTU 9000, no changes
```
