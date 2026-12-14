IP address planner, phase 3 (#391): `network.ipam.drawing` draws a plan. `block_bar()` is the
parent block to scale, a box per subnet shaded as far as its hosts and routers fill it, the
free blocks blank and, for a `SitePlan`, each site's block bracketed in its hue;
`address_table()` is the plan as a `draw.sheets.Table` (subnet, VLAN, site, network, gateway,
hosts, capacity, share used); `address_plan()` puts both on one drawing with a key in the open
corner. Every subnet box has its network and fill as hover text in SVG and PDF.
