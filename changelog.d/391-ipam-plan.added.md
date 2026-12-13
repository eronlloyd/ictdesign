IP address planner, phase 1 (#391): a new `network.ipam` package. `allocate()` carves a parent
block into subnets from `Need`s (the hosts each serves, its VLAN and site, the addresses its
routers take, growth headroom, or a subnet kept as it is), largest first on aligned
boundaries, and gives a `Plan` in address order with each gateway and the blocks left free;
IPv4 and IPv6 (a /64 per LAN, /31 and /127 links). `check()` reports host bits set, subnets
outside their block or overlapping, gateways outside their subnet or on its network or
broadcast address, subnets too small or nearly full, a VLAN with two subnets of one family at
a site, and IPv6 host subnets that are not /64, as `Problem`s in the #128 shape.
`network.subnet` is unchanged.
