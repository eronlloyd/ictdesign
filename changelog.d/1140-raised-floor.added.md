`spaces.raised_floor` frames a raised floor from its tile grid: pedestals, stringers and panels cut
  at the walls and around columns, with a parts list and a framing plan. `check_loads` adds up the
  feet of the cabinets on each panel and pedestal, `check_move` compares the heaviest wheel of what
  is rolled in with the panels' rolling load, and `panels_for` lists the panels that take a load.
  The makers' ratings are in `data/raised_floors.toml`, still to be checked, and there is a how-to
  guide (#1140).
