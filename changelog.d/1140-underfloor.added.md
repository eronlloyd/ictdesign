`pathways.underfloor` checks trays and conduits under a raised floor: `check_underfloor` finds runs
  that hit pedestals, reach into the stringers or the slab, or cross at one height, and
  `between_posts` moves them into the lanes between the pedestals. `check_stands` finds stands on a pedestal's
  base, `bracket_loads` shares a tray's rated load over brackets on the pedestals, `cutout` and `check_cutouts` place cable openings in panels,
  and a plan and a section draw it all, with a how-to guide (#1140).
