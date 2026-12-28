**Planning:** a hall's cables can run under its raised floor. `[underfloor]` in the hall's file says which
ones, all or some with the rest overhead, and `ictutils hall-plan` lays their trays between the pedestals,
an opening at each cabinet, airflow panels for the cabinets' heat and the bonding grid, checks them
together, and puts them on the plan, in the building model and in the bill of materials
(`planning.floor.underfloor`). The guide
[Plan what runs under a hall's raised floor](https://docs.ictdesign.dev/howto/plan-underfloor/) shows it.
`pathways.underfloor.check_fittings` finds bends and tees that reach a pedestal, and airflow panels can be
laid in front of a row that faces no other (`front_mm`) (#1140).
