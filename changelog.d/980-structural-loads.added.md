`planning.structural_loads`: what a hall plan puts on its structure. `structural_loads` works out each
cabinet's load on its footprint, with half of its aisles and on one foot; the load on one wheel of what
rolls in, with its impact; and the weight of trays, cables, busways and pipes overhead, with every tray
tier filled to its limit. It checks them against the structural engineer's ratings for a slab on grade,
a suspended slab or a raised floor, and lists every rating you don't give as assumed. `add_loads` shows
it all on a floor plan, and `load_types` lists the other loads on a building by their ASCE 7 chapter. A
`[structure]` table in a hall's file has `ictutils hall-plan` check them (`planning.floor.structure`). New
data: `structural_loads.toml`. The how-to guide
[Check a hall's structural loads](https://docs.ictdesign.dev/howto/structural-loads/) uses it (#980).
