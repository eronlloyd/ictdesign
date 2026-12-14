`spaces.bonding` puts telecommunications bonding on the floor plan: a `Busbar` (PBB or SBB) in
each room and the `Bond` conductors from it (TBB, TBC, BBC, rack bonding conductors, pathway,
panelboard, steel, grid and equipment bonds), kept in the new `Layout.bonding`. `plan_check`
flags a rack with no RBC, a tray or metallic conduit in a bonded room with no bond (J-hooks and
PVC conduit need none), an unbonded panelboard or steel, a busbar in no telecommunications space,
a room with racks and no busbar, and a bond to a rack or pathway the plan doesn't have. `rooms`
turns the plan into the `BondedRoom` rows `check` sizes, `bond_path` and `bond_length_m` give
each bond's route and length, the bonding schedule comes as a table and CSV, and `floor_plan`
draws busbars and bonds with their sizes (`bonding=True`) (#571, step 8).
