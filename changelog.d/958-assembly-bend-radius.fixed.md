Assembly drawings draw every bend at no less than the cable's least bend radius at rest, to
scale with the plugs: a long cable's slack coil is drawn in loops of that radius (no longer
tight loops that read as macrobends), a duplex cord's split and a breakout's legs bend at the
cords' radius, and a hybrid cable's jacket, unit legs and power conductors likewise. Each
drawing notes the radii at rest and while pulled and dimensions the least one on the coil.
New in `cabling.assemblies`: `assembly_bend` and `bend_rule_for` (the `cabling.bends` rule an
assembly follows, by cable type and fiber count) and `bend_problems` (every drawn bend tighter
than its cable allows); in `draw.route`: `s_bend`, `s_bend_run_mm` and `least_radius_mm`.
New bend radius rule `twinax-dac` for direct attach cables.
