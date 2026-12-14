A hybrid cable is an `Assembly` with `power` now, not a type of its own (#356):
`Conductors` moved to `cabling.assemblies`, and `cabling.build.parse`, `describe` and
`diagnose`, `build.resolve` and `catalog.from_part_number` read and write the fiber with its
power pairs (`OS2 + 2 × 12 AWG Cu stranded`, `…-OS2+2X12AWGCUSTR-…`). `Assembly.fiber` is the
assembly without them, `Assembly.voltage_drop_v` what they drop, `Assembly.to_netbox` a fiber
cable and a power cable, `assembly_drawing` the one jacket breaking out into the fiber and the
power legs, and `spec` lists the conductors' resistance. A catalog puts hybrid cables in
`assemblies` with the rest (its sheets follow the rows' order), a channel, kit or cross-connect
takes the hybrid cable itself by its line or part number, and the `catalog` command's JSON gives
each assembly's `power` in place of a `hybrids` list. The assembly schema gains an optional
`power` field; records without it read as before.
