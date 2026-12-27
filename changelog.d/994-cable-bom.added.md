`planning.floor.cable_bom`: the cable bill of materials of a hall plan. `cable_bill` gives each routed
cable, with its drops and its slack, the shortest stock length that reaches, and adds the cables up by
fabric, assembly and length. A cable longer than every stock length is listed as not covered, with the
length it needs, and an assembly with no stock lengths is listed by its routed lengths. An assembly in a
hall's file has its stock lengths in `lengths_m`. `ictutils hall-plan` lists the cables to buy for the best
layout and writes them to `layout-1-bom.csv`, and the `hall_plan` tool gives the same bill. A how-to guide,
[Count the cables to buy for a hall](https://docs.ictdesign.dev/howto/cable-bom/), goes with it (#980,
#994).
