`network.subnet.special_ranges(6)` gives the IPv6 special-purpose blocks, and `special_range` finds
the block of an IPv6 address too, where it used to raise `SubnetError` (#424).
