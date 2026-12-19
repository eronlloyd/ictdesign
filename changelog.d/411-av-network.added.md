`av.network` puts an A/V system on the network: `poe_ports` and `poe_budget` check the PoE an
`av.signal` graph's devices draw from a network switch with `power.poe.budget`, each device at
the class its kind typically asks for (`data/av_equipment.toml`); `ip_needs` counts its hosts
for `network.ipam.allocate`, one subnet or one per room; and `to_netbox` writes the devices,
their ports as interfaces and the links as planned cables for a NetBox bulk import (#411,
step 13). All values are pending validation.
