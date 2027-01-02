`cabling.patching` finds the cables for two ports: `cords_between` lists those that fit both, `ports_for` the
free ports one could go to, `cords_after` more like it on the next ports, and `cords_from` those that join two
devices port by port. `cabling.crossconnect.drawn_length_m` measures a cable along the way it is drawn,
`cord_length_m` gives the length to order, and `spaces.racks.nearest_free` the nearest free units above or
below a device (#1283).
