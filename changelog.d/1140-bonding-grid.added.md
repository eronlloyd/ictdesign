`spaces.raised_floor_bonding` lays a bonding grid under a raised floor: conductors along its pedestals
  with a clamp where they cross, ties to the room's busbar, and a bond for each rack and metal tray.
  `check_grid` checks its spacing, sizes and ties, `bonding_plan` draws it, and `parts` lists it.
  `spaces.bonding.plan_check` and `schedule` now read racks and trays bonded to such a grid, with a
  how-to guide (#1140).
