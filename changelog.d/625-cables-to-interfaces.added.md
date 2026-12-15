Cables can end on a device's network interfaces, as NetBox lets them: `Termination` takes the
side `interface` (NetBox `dcim.interface`), `Plant` checks the plug against the interface's
`InterfaceTemplate.plug` (a new `connector`, `8p8c` by default for twisted-pair types) and
`positions` (2 for a duplex optic) and traces to it, and the cross-connect text form reads
`PP-1 1 to SW-1 1` as a panel to a switch port. The generic switches, servers and UPS gain
NetBox interface templates (and the switches and 2U server power ports), and rack elevations
draw fixed RJ45 interfaces with a new equipment jack footprint (`8p8c-jack`), so a switch shows
its ports and cross-connect drawings route patch cords to them (#625, D1 and D2).
