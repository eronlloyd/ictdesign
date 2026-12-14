Single-pair power, OCP 48 V racks and 380 V DC (#324, step 7). `power.podl` and
`data/podl.toml`: the PoDL classes of IEEE 802.3bu (0 to 9) and 802.3cg (10 to 15, SPoE),
each class's loop resistance limit, `port` to check a PD over a run of one pair, and
`smallest_class` to pick one. `power.ocp` and `data/ocp.toml`: Open Rack V3 busbar voltage
options (51 V and 54 V), the 15 kW N+1 power shelf, and `check` for a rack's IT gear
against its shelves, each node's 100 A input connector and the busbar's rating.
`power.dc` takes 380 V plants (ETSI EN 300 132-3, 260 to 400 V) with 168-cell strings, and
`schematic.models.from_dc_plant` labels the bus with the plant's voltage.
