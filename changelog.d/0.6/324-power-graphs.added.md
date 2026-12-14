Power graphs and a voltage drop schedule (#324, step 5). `planning.graphs.ups_graph` gives
one UPS's paths (each module's rectifier and inverter, the battery, the static and
maintenance bypasses, or the line path of a standby or line-interactive UPS), and
`dc_graph` a −48 V plant's (rectifiers, battery, bus, BDFB, fused feeds and loads), for
`single_points_of_failure`. `ups_failure` and `dc_failure` check what a set of failed
nodes leaves, and `ups_n_minus_1` and `dc_n_minus_1` fail each node in turn. A load still
carried on a bypass or on the battery alone is carried, with a warning that says so.
`schematic.models.from_circuits` draws a voltage drop schedule from circuit checks, with
each circuit's ampacity and its problems. The planning and schematics how-to guides show
both.
