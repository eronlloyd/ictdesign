An *IPv6 addressing* reference sheet: a worked address split into its routing prefix, subnet
ID and interface ID, short forms (RFC 5952), how many /64 LANs each common prefix holds, and
the blocks and scopes a building or campus network meets. The blocks come from a new
`data/ipv6_special.toml`, read by `network.subnet.ipv6_ranges()`; `network.subnet.special_range`
now looks up IPv6 addresses too, where it used to raise `SubnetError`.
