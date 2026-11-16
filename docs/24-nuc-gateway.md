# NUC DNS and outbound gateway

The competition NUC is `gatech@10.0.0.1` (`brainard-6`). This deployment
does not contact bigbang, change Slurm, enable UFW, or restart DHCP/networking.

The reviewed network is:

| Purpose | Configuration |
| --- | --- |
| Cluster Ethernet | `enp86s0`, `10.0.0.1/16` |
| External Ethernet | `enx6c6e072e714e`, `140.221.169.190/26` |
| External gateway | `140.221.169.129` |
| Upstream DNS | `140.221.249.250`, `140.221.249.254` |
| Compute nodes | `cxl05` `.5`, `cxl07` `.7`, `cxl09` `.9` on `10.0.0.0/16` |

ISC DHCP already advertises `10.0.0.1` as router and DNS server. It remains
the DHCP server. dnsmasq provides DNS only, using `/etc/hosts` for local names
and explicit upstream resolvers for external names. The managed configuration
adds qualified names under `scc.gatech.edu` and listens on loopback and
`10.0.0.1`, excluding the external interface. Existing libvirt configuration
supplies `bind-interfaces` and excludes its bridge.

Run from the repository on the laptop, entering the **NUC** sudo password:

```bash
ansible-playbook -i inventories/nuc playbooks/nuc_gateway.yml --ask-become-pass
```

The playbook requires the existing live masquerade rule and forwarding to
be present. It preserves the existing NAT/filter tables and installs the
`phoenix-cluster-masquerade.service` boot service. Its helper adds only the
exact cluster masquerade rule if missing. It does not flush or restore the
libvirt or UFW tables. UFW must remain inactive during this deployment;
its later policy must allow DNS and routed cluster traffic. The unfinished
`/etc/nftables.conf` template is not loaded or enabled by this deployment.

After UDP/TCP DNS checks pass on the NUC, it uses the NUC's existing `gatech`
SSH key to reach each compute node. Their passwordless sudo must work.
There is no private-key copying or agent forwarding.

The compute helper requires a current DHCP lease advertising DNS/router
`10.0.0.1`. It removes only the reviewed static DNS overrides from
`00-installer-config.yaml` and `90-ip-forwarding.yaml`. Other network fields,
including cxl09's existing routes and addresses, remain semantically unchanged.
Changed YAML files are reformatted and backed up privately before editing.
A staged `netplan generate` validates candidates first. The live generated
configuration is refreshed with `netplan generate` and `networkctl reload`;
`resolvectl` updates only DNS on the existing interface. No interface restart
or DHCP address renewal is requested.

Validation checks local/internet resolution, existing home/project mounts,
and `apt-get update` on each compute node. This refreshes package indexes;
it does not install or upgrade packages. Vendor repository failures are
reported and must be reviewed separately if encountered.

NUC recovery information is in `/var/backups/phoenix-gateway-*`; compute
Netplan originals are in `/var/backups/phoenix-dns-*`. A failed NUC DNS
validation restores the previous managed dnsmasq drop-in before client
changes. Reboot recovery must be tested separately at an agreed time.
