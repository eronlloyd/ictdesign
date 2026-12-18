`planning.trays.switch_racks()` counts the racks a fabric's leaf and spine switches take by
their rack units, and the share of the fabric one spine rack takes with it. `tray_capacity()`
trunks the MDA route per pair of network rack and spine rack, with each link's lit fibers,
takes a trunk assembly of `data/fabric_cords.toml`, and notes a trunk's added patch-field
loss, its bend radius and an outdoor listing (#705).
