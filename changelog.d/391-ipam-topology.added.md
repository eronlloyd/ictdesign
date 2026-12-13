IP address planner, phase 2 (#391): `network.ipam.sites.allocate_sites()` plans sites as nested
blocks, a block per site (sized to its subnets by `site_size()`, or all one `site_prefixlen`)
and each site's subnets carved from it, so a site's routes summarize to one prefix.
`network.ipam.topology` reads a `network.topology.Topology`: `needs()` and `site_needs()` count
the access ports of the switches that carry each VLAN as its hosts (overridable per VLAN),
`assign()` writes a plan onto the topology's `Vlan.subnet`s, and `check_topology()` checks those
subnets against the ports they serve, reporting a VLAN that serves ports but has no subnet.
`check()` now tells apart subnets of one name at different sites.
